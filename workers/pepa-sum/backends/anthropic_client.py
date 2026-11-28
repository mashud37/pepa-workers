"""Call Claude for the comprehension layer, the default backend, capping
in-flight requests with a global semaphore and retrying transient errors
with backoff.
"""
import random
import threading
import time

import config

_RETRYABLE = (429, 500, 502, 503, 529)
_REFUSED_KEY = (401, 403)
REFUSED_KEY_MESSAGE = "Anthropic refused the API key: it may have expired or been revoked. Add a new key and run again."
_MAX_ATTEMPTS = 5
DEFAULT_MAX_TOKENS = 2000

# Older models do not think unless asked. Newer ones think before they answer, spending the
# same output limit, so they get room for thinking and the effort the thinking setting asks for.
OLDER_MODELS = (
    "claude-haiku-4-5",
    "claude-sonnet-4-5",
    "claude-sonnet-4-6",
    "claude-opus-4-5",
    "claude-opus-4-6",
)

# How each model that accepts it is told not to think when thinking is off. Claude Opus 5.5 and
# Fable refuse both ways, so they get the lowest effort instead, with their usual room to think.
STOP_THINKING = {
    "claude-sonnet-5-5": {"type": "between_tools"},
    "claude-sonnet-5": {"type": "disabled"},
    "claude-opus-5": {"type": "disabled"},
    "claude-haiku-5-5": {"type": "disabled"},
    "claude-opus-4-8": {"type": "disabled"},
    "claude-opus-4-7": {"type": "disabled"},
}

# Why a batch request that was not answered went unanswered, by its result type.
BATCH_PROBLEMS = {
    "canceled": "the batch was cancelled",
    "expired": "the batch expired before Anthropic answered",
}

# API ceiling is 100k requests per batch; stay under it.
_BATCH_MAX_REQUESTS = 90000
# API caps total request size at 256 MB. sum_ prompts embed the full paper text,
# so a large run hits the size ceiling long before the count one: split on both.
# Conservative byte budget (margin under 256 MB, and chars under-count UTF-8).
_BATCH_MAX_BYTES = 180_000_000

# Haiku 4.5 has a 200k-token context window (the 5.x models 1M; the guard keeps the
# smaller one, which the text budget never approaches for them). A prompt that, with its
# reserved output, would exceed it returns a fatal 400 mid-run, and a single
# oversized paper would otherwise abort the whole batch (serial re-raises the
# SystemExit; a batch request just fails silently and re-fails on every re-run).
# A cheap characters-based estimate (dense academic text runs ~3.5 chars/token)
# trips before the call so the paper is skipped cleanly; the API's own 400 is the
# authoritative backstop for anything the estimate under-counts.
CONTEXT_LIMIT_TOKENS = 200_000
_CHARS_PER_TOKEN = 3.5
_CONTEXT_MARGIN_TOKENS = 1_000


class PromptTooLong(Exception):
    """A request would exceed the model's context window. Recoverable per paper:
    the caller logs it and moves on, the paper is simply not produced."""


class Truncated(Exception):
    """The model stopped at max_tokens with the output unfinished. Carries the
    partial text (`.text`) so the caller can save it for eval before treating the
    paper as a per-paper failure and letting a re-run regenerate it."""

    def __init__(self, text):
        super().__init__("output stopped at the max_tokens limit")
        self.text = text


def thinks(model):
    """Whether this model thinks before it answers, spending output tokens on it."""
    return not model.startswith(OLDER_MODELS)


def stops_thinking(model):
    """Whether thinking is set off and this model accepts being told not to think."""
    return config.TUNING["PEPA_THINKING"] == "off" and model in STOP_THINKING


def _sampling(model):
    """The extra request fields for this model: thinking off when it accepts that, else the setting's effort; none for an older model."""
    if not thinks(model):
        return {}
    if stops_thinking(model):
        return {"thinking": STOP_THINKING[model]}
    return {"output_config": {"effort": config.thinking_level()["claude_effort"]}}


def output_limit(model, answer_tokens):
    """The output limit for this model: the answer's own room, plus room for thinking when it thinks."""
    if not thinks(model) or stops_thinking(model):
        return answer_tokens
    return answer_tokens + config.thinking_room()


def _estimate_tokens(text):
    return int(len(text) / _CHARS_PER_TOKEN)


def request_token_estimate(system, prompt, max_tokens):
    """Conservative tokens this request occupies: input text plus reserved output."""
    return _estimate_tokens(system) + _estimate_tokens(prompt) + max_tokens


def would_overflow(system, prompt, max_tokens):
    """Whether the request is too large for the context window (estimate only)."""
    est = request_token_estimate(system, prompt, max_tokens)
    return est + _CONTEXT_MARGIN_TOKENS > CONTEXT_LIMIT_TOKENS

_lock = threading.Lock()
_cached = {"key": None, "client": None}

_gate_lock = threading.Lock()
_gate = {"limit": None, "sem": None}

_usage_lock = threading.Lock()
# `input`/`output` are live (full-price) tokens; `batch_input`/`batch_output`
# are Message Batches tokens, billed at 50% (the cost estimate halves them).
_usage = {"input": 0, "output": 0, "calls": 0, "batch_input": 0, "batch_output": 0}


def usage_snapshot():
    """Cumulative token usage tallied from API responses since the last reset:
    the basis for the run's cost estimate. Safe to read from any thread."""
    with _usage_lock:
        return dict(_usage)


def reset_usage():
    with _usage_lock:
        _usage.update(input=0, output=0, calls=0, batch_input=0, batch_output=0)


def _tally_live(msg):
    """Add one live reply's tokens to the run's usage, at full price."""
    usage = getattr(msg, "usage", None)
    if usage is None:
        return
    with _usage_lock:
        _usage["input"] += getattr(usage, "input_tokens", 0) or 0
        _usage["output"] += getattr(usage, "output_tokens", 0) or 0
        _usage["calls"] += 1


def _governor():
    """One BoundedSemaphore sized to config.throughput('MAX_CONCURRENCY'), shared by every
    thread, so total simultaneous API calls stay within the configured cap."""
    limit = config.throughput('MAX_CONCURRENCY')
    with _gate_lock:
        if _gate["sem"] is None or _gate["limit"] != limit:
            _gate["limit"] = limit
            _gate["sem"] = threading.BoundedSemaphore(limit)
        return _gate["sem"]


def _client():
    """One thread-safe client, reused across calls (and threads) so concurrent
    rundown batches share its connection pool instead of each opening a new one."""
    try:
        import anthropic
    except ImportError:
        raise SystemExit("anthropic package missing. Run: pip install -r requirements.txt")

    key = config.load('ANTHROPIC_API_KEY')
    if not key:
        raise SystemExit(
            "No ANTHROPIC_API_KEY. Set it in env.yaml or the ANTHROPIC_API_KEY env "
            f"var (run: {config.COMMAND} install)."
        )

    with _lock:
        if _cached["client"] is None or _cached["key"] != key:
            _cached["key"] = key
            _cached["client"] = anthropic.Anthropic(api_key=key)
        return _cached["client"]


def _backoff(attempt, error=None):
    """Seconds to wait before the next attempt: honor a Retry-After header when
    the API sends one, else exponential backoff with jitter."""
    after = _retry_after(error)
    if after is not None:
        return after
    return min(2 ** attempt + random.uniform(0, 1), 30)


def _retry_after(error):
    resp = getattr(error, "response", None)
    headers = getattr(resp, "headers", None)
    if not headers:
        return None
    try:
        return float(headers.get("retry-after"))
    except (TypeError, ValueError):
        return None


def complete(system, prompt, max_tokens=DEFAULT_MAX_TOKENS, flag_truncation=False):
    """One live completion. With flag_truncation, a response that stops at the
    max_tokens limit raises Truncated (carrying the partial text) instead of
    returning a silently cut-off body; used by the sum_ brief, whose trailing
    fields (conclusion, future research) are the first thing a short cap drops."""
    if would_overflow(system, prompt, max_tokens):
        est = request_token_estimate(system, prompt, max_tokens)
        raise PromptTooLong(
            f"prompt ~{est:,} tokens exceeds the {CONTEXT_LIMIT_TOKENS:,}-token "
            "context window: paper skipped (lower the text budget to shorten it)"
        )
    client = _client()
    import anthropic

    model = config.load('ANTHROPIC_MODEL')
    last = None
    for attempt in range(_MAX_ATTEMPTS):
        try:
            with _governor():
                with client.messages.stream(
                    model=model,
                    max_tokens=output_limit(model, max_tokens),
                    system=system,
                    messages=[{"role": "user", "content": prompt}],
                    extra_body=_sampling(model),
                ) as stream:
                    msg = stream.get_final_message()
            _tally_live(msg)
            text = "".join(
                b.text for b in msg.content if getattr(b, "type", None) == "text"
            ).strip()
            if getattr(msg, "stop_reason", None) == "refusal":
                raise RuntimeError("the model declined to answer for this paper")
            if flag_truncation and getattr(msg, "stop_reason", None) == "max_tokens":
                raise Truncated(text)
            return text
        except anthropic.APIStatusError as e:
            status = getattr(e, "status_code", None)
            detail = str(getattr(e, "message", e))
            if status == 400 and "too long" in detail.lower():
                # Estimate missed it: skip this paper rather than abort the run.
                raise PromptTooLong(f"prompt rejected as too long: paper skipped ({detail})")
            if status in _REFUSED_KEY:
                raise SystemExit(REFUSED_KEY_MESSAGE)
            if status not in _RETRYABLE:
                # A non-transient API error (bad request, auth, model): fatal.
                raise SystemExit(f"Anthropic API error {status}: {detail}")
            last = e
            if attempt < _MAX_ATTEMPTS - 1:
                time.sleep(_backoff(attempt, e))
        except anthropic.APIConnectionError as e:
            last = e
            if attempt < _MAX_ATTEMPTS - 1:
                time.sleep(_backoff(attempt))

    # Transient errors exhausted retries: recoverable per paper, not fatal to the
    # whole batch: the caller logs it and moves on (re-run picks the paper up).
    raise RuntimeError(f"Anthropic API unavailable after {_MAX_ATTEMPTS} attempts: {last}")


# Message Batches API: same model and request shape as complete() above
# (model, max_tokens, the model's effort, system, single user message), so a paper
# summarised via a batch is drawn from the identical model and configuration as
# the live path, only the transport differs. 50% cheaper, asynchronous.


def submit_batch(requests):
    """Send many LLM calls to the Messages Batches API and return at once, without waiting.

    Args:
        requests: list of {custom_id, system, prompt, max_tokens}.

    Returns:
        The ids of the batches sent; a very large set is split into several.
    """
    client = _client()
    model = config.load('ANTHROPIC_MODEL')
    batch_ids = []
    for sub in _sub_batches(requests, _BATCH_MAX_REQUESTS, _BATCH_MAX_BYTES):
        batch = client.messages.batches.create(requests=[
            {
                "custom_id": r["custom_id"],
                "params": {
                    "model": model,
                    "max_tokens": output_limit(model, r["max_tokens"]),
                    "system": r["system"],
                    "messages": [{"role": "user", "content": r["prompt"]}],
                } | _sampling(model),
            }
            for r in sub
        ])
        batch_ids.append(batch.id)
    return batch_ids


def batch_status(batch_id):
    """Where one batch stands: its `state` (in_progress, canceling or ended) and its request `counts`."""
    status = _client().messages.batches.retrieve(batch_id)
    counts = status.request_counts
    return {
        "state": status.processing_status,
        "counts": {
            "processing": counts.processing,
            "succeeded": counts.succeeded,
            "errored": counts.errored,
            "canceled": counts.canceled,
            "expired": counts.expired,
        },
    }


def cancel_batch(batch_id):
    """Ask Anthropic to stop a batch; requests already answered stay collectable."""
    _client().messages.batches.cancel(batch_id)


def _record_usage(msg):
    """Add one finished message's token counts to the run's usage totals."""
    u = getattr(msg, "usage", None)
    if u is None:
        return
    with _usage_lock:
        _usage["batch_input"] += getattr(u, "input_tokens", 0) or 0
        _usage["batch_output"] += getattr(u, "output_tokens", 0) or 0
        _usage["calls"] += 1


def collect_batch(batch_id):
    """The ended batch's succeeded `results`, the `truncated` ids cut off at max_tokens, and the `problems`, one reason per request not answered."""
    client = _client()
    results = {}
    truncated = set()
    problems = []
    for res in client.messages.batches.results(batch_id):
        if res.result.type == "errored":
            problems.append(f"Anthropic refused the request: {res.result.error.error.message}")
            continue
        if res.result.type != "succeeded":
            problems.append(BATCH_PROBLEMS[res.result.type])
            continue
        msg = res.result.message
        _record_usage(msg)
        if getattr(msg, "stop_reason", None) == "refusal":
            problems.append("the model declined to answer")
            continue
        results[res.custom_id] = "".join(
            b.text for b in msg.content if getattr(b, "type", None) == "text"
        ).strip()
        if getattr(msg, "stop_reason", None) == "max_tokens":
            truncated.add(res.custom_id)
    return {"results": results, "truncated": truncated, "problems": problems}


def _sub_batches(seq, max_count, max_bytes):
    """Split requests into batches under BOTH the count and the total-size ceiling.
    A single request larger than max_bytes still goes out on its own (one paper's
    text is well under the limit); the size guard only prevents many papers from
    summing past it. Size is estimated from prompt+system chars plus per-request
    overhead: cheap, and the budget keeps margin for the under-count vs UTF-8."""
    batches = []
    batch, size = [], 0
    for r in seq:
        r_bytes = len(r["system"]) + len(r["prompt"]) + 256
        if batch and (len(batch) >= max_count or size + r_bytes > max_bytes):
            batches.append(batch)
            batch, size = [], 0
        batch.append(r)
        size += r_bytes
    if batch:
        batches.append(batch)
    return batches
