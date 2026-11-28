"""Call Claude as the default generation backend, capping in-flight
requests with a global semaphore, retrying transient errors with backoff,
and tallying token usage per model for cost estimates.
"""
import random
import sys
import threading
import time

import config

_RETRYABLE = (429, 500, 502, 503, 529)
_REFUSED_KEY = (401, 403)
REFUSED_KEY_MESSAGE = "Anthropic refused the API key: it may have expired or been revoked. Add a new key and run again."
_MAX_ATTEMPTS = 5
_DEFAULT_MAX_TOKENS = 4000

# Older models do not think unless asked. Newer ones think before
# they answer, spending the same output limit, so they get room for thinking and a set effort.
OLDER_MODELS = (
    "claude-haiku-4-5",
    "claude-sonnet-4-5",
    "claude-sonnet-4-6",
    "claude-opus-4-5",
    "claude-opus-4-6",
)
THINKING_TOKENS = 16000
# The effort each thinking setting asks of a model that thinks.
EFFORT = {
    "off": "low",
    "usual": "medium",
    "more": "high",
}
# How each model that accepts it is told not to think. Claude Opus 5.5 and Fable refuse both
# ways, so "off" gives them the lowest effort instead, with their usual room to think.
STOP_THINKING = {
    "claude-sonnet-5-5": {"type": "between_tools"},
    "claude-sonnet-5": {"type": "disabled"},
    "claude-opus-5": {"type": "disabled"},
    "claude-haiku-5-5": {"type": "disabled"},
    "claude-opus-4-8": {"type": "disabled"},
    "claude-opus-4-7": {"type": "disabled"},
}

# A reply that still reaches its limit is continued in a follow-up turn, at most this many times.
CONTINUATIONS = 2
CONTINUE_PROMPT = "You reached the length limit. Continue from where the text above ends, starting a new paragraph, without repeating anything and without any preamble."

_lock = threading.Lock()
_cached = {"key": None, "client": None}

_gate_lock = threading.Lock()
_gate = {"limit": None, "sem": None}

# Token usage keyed by model, so a run that mixes the fast labelling model and the
# quality synthesis model is costed against each model's own price. `batch_*` are
# Message Batches tokens, billed at 50% (the cost estimate halves them).
_usage_lock = threading.Lock()
_usage = {}

# Message Batches API: same model, max_tokens, effort, system, and single
# user message as complete() below, so a paper labelled via a batch is drawn from
# the identical model and configuration as the live path, only the transport
# differs. 50% cheaper, asynchronous.
_BATCH_MAX_REQUESTS = 90000
_BATCH_MAX_BYTES = 180_000_000


def whole_paragraphs(text):
    """The text up to its last finished paragraph, so a continuation starts cleanly on a new one."""
    end = text.rstrip().rfind("\n\n")
    if end == -1:
        return text.strip()
    return text[:end].strip()


def thinks(model):
    """Whether this model thinks before it answers, spending output tokens on it."""
    return not model.startswith(OLDER_MODELS)


def stops_thinking(model):
    """Whether thinking is set off and this model accepts being told not to think."""
    return config.THINKING == "off" and model in STOP_THINKING


def _sampling(model):
    """The extra request fields for this model: thinking off when it accepts that, else the setting's effort; none for an older model."""
    if not thinks(model):
        return {}
    if stops_thinking(model):
        return {"thinking": STOP_THINKING[model]}
    return {"output_config": {"effort": EFFORT[config.THINKING]}}


def output_limit(model, answer_tokens):
    """The output limit for this model: the answer's own room, plus room for thinking when it thinks."""
    if not thinks(model) or stops_thinking(model):
        return answer_tokens
    return answer_tokens + THINKING_TOKENS * config.THINKING_ROOM[config.THINKING]


def usage_snapshot():
    """Per-model cumulative token usage tallied from API responses since the last
    reset: the basis for the run's cost estimate. Safe to read from any thread."""
    with _usage_lock:
        return {m: dict(u) for m, u in _usage.items()}


def reset_usage():
    with _usage_lock:
        _usage.clear()


def _tally(model, msg, batch=False):
    u = getattr(msg, "usage", None)
    if u is None:
        return
    inp = getattr(u, "input_tokens", 0) or 0
    out = getattr(u, "output_tokens", 0) or 0
    with _usage_lock:
        rec = _usage.setdefault(
            model, {"input": 0, "output": 0, "batch_input": 0, "batch_output": 0, "calls": 0}
        )
        if batch:
            rec["batch_input"] += inp
            rec["batch_output"] += out
        else:
            rec["input"] += inp
            rec["output"] += out
        rec["calls"] += 1


def _governor():
    """One BoundedSemaphore sized to config.load()['concurrency'], shared by every
    thread, so total simultaneous API calls stay within the configured cap."""
    limit = config.load()["concurrency"]
    with _gate_lock:
        if _gate["sem"] is None or _gate["limit"] != limit:
            _gate["limit"] = limit
            _gate["sem"] = threading.BoundedSemaphore(limit)
        return _gate["sem"]


def _client():
    """One thread-safe client, reused across calls (and threads) so the concurrent
    labelling pool shares its connection pool instead of each opening a new one."""
    try:
        import anthropic
    except ImportError:
        raise SystemExit("anthropic package missing. Run: pip install -r requirements.txt")

    key = config.load()["anthropic_api_key"]
    if not key:
        raise SystemExit(
            "No ANTHROPIC_API_KEY. Set it in secrets.yaml or the ANTHROPIC_API_KEY env "
            f"var. Run: {config.COMMAND} install"
        )

    with _lock:
        if _cached["client"] is None or _cached["key"] != key:
            _cached["key"] = key
            _cached["client"] = anthropic.Anthropic(api_key=key)
        return _cached["client"]


def _backoff(attempt, error=None):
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


def complete(system, prompt, max_tokens=_DEFAULT_MAX_TOKENS, model=None):
    """Send one prompt and return the whole answer, continuing it when it reaches the output limit."""
    model = model or config.load()["anthropic_model"]
    messages = [{"role": "user", "content": prompt}]
    parts = []
    for round_number in range(1 + CONTINUATIONS):
        reply = _send(model, system, messages, max_tokens)
        kept = whole_paragraphs(reply["text"])
        last_round = round_number == CONTINUATIONS
        if not reply["truncated"] or last_round or not kept:
            parts.append(reply["text"].strip())
            break
        parts.append(kept)
        messages.append({"role": "assistant", "content": kept})
        messages.append({"role": "user", "content": CONTINUE_PROMPT})
    if reply["truncated"]:
        print("The model stopped at its length limit; the text ends where it stopped.", file=sys.stderr)
    return "\n\n".join(parts)


def _send(model, system, messages, max_tokens):
    """One streamed request, retried with backoff on a busy or unreachable server.

    Returns:
        dict with "text", the answer, and "truncated", True when it stopped at the output limit.
    """
    client = _client()
    import anthropic

    last = None
    for attempt in range(_MAX_ATTEMPTS):
        try:
            with _governor():
                with client.messages.stream(
                    model=model,
                    max_tokens=output_limit(model, max_tokens),
                    system=system,
                    messages=messages,
                    extra_body=_sampling(model),
                ) as stream:
                    msg = stream.get_final_message()
            _tally(model, msg)
            if msg.stop_reason == "refusal":
                raise RuntimeError("the model declined to answer")
            text = "".join(b.text for b in msg.content if b.type == "text")
            return {"text": text, "truncated": msg.stop_reason == "max_tokens"}
        except anthropic.APIStatusError as e:
            status = getattr(e, "status_code", None)
            if status in _REFUSED_KEY:
                raise SystemExit(REFUSED_KEY_MESSAGE)
            if status not in _RETRYABLE:
                raise SystemExit(f"Anthropic API error {status}: {getattr(e, 'message', e)}")
            last = e
            if attempt < _MAX_ATTEMPTS - 1:
                time.sleep(_backoff(attempt, e))
        except anthropic.APIConnectionError as e:
            last = e
            if attempt < _MAX_ATTEMPTS - 1:
                time.sleep(_backoff(attempt))

    # Transient errors exhausted retries: recoverable per paper, not fatal to the
    # whole run, the caller logs it and moves on (a re-run picks the paper up).
    raise RuntimeError(f"Anthropic API unavailable after {_MAX_ATTEMPTS} attempts: {last}")


def run_batch(requests, on_progress=None, on_created=None):
    """Run many LLM calls through the Messages Batches API.

    `requests` is a list of {custom_id, system, prompt, max_tokens, model}.
    Returns {custom_id: text} for every request that succeeded; failed/expired ones
    are simply absent (the caller treats a missing id as a per-paper failure, to be
    retried on the next run). Polls until the batch ends; on Ctrl-C the in-flight
    batch is cancelled to stop spend, then the interrupt propagates.

    `on_created(batch_id)` fires as soon as each sub-batch is submitted, so the
    caller can record the id: a completed batch's results stay retrievable from the
    API for 29 days, so the id is the key to recovering paid work after any crash."""
    client = _client()
    settings = config.load()
    default_model = settings["anthropic_model"]
    poll = settings["batch_poll_seconds"]
    results = {}
    for sub in _sub_batches(requests, _BATCH_MAX_REQUESTS, _BATCH_MAX_BYTES):
        batch = _submit_sub_batch(client, sub, default_model)
        if on_created:
            on_created(batch.id)
        _poll_until_ended(client, batch.id, poll, on_progress)
        results.update(_collect_results(client, batch.id, sub, default_model))
    return results


def _submit_sub_batch(client, sub, default_model):
    return client.messages.batches.create(requests=[
        {
            "custom_id": r["custom_id"],
            "params": {
                "model": r.get("model", default_model),
                "max_tokens": output_limit(r.get("model", default_model), r["max_tokens"]),
                "system": r["system"],
                "messages": [{"role": "user", "content": r["prompt"]}],
            } | _sampling(r.get("model", default_model)),
        }
        for r in sub
    ])


def _poll_until_ended(client, batch_id, poll, on_progress):
    """Block until the batch ends, reporting progress each poll. On Ctrl-C the
    in-flight batch is cancelled to stop spend, then the interrupt propagates."""
    try:
        while True:
            status = client.messages.batches.retrieve(batch_id)
            counts = status.request_counts
            if on_progress:
                on_progress({"state": status.processing_status, "succeeded": counts.succeeded, "errored": counts.errored, "processing": counts.processing})
            if status.processing_status == "ended":
                return
            time.sleep(poll)
    except KeyboardInterrupt:
        try:
            client.messages.batches.cancel(batch_id)
        except Exception:
            pass
        raise


def _collect_results(client, batch_id, sub, default_model):
    """Fetch this sub-batch's succeeded results and tally usage.

    Returns:
        dict mapping custom_id to result text, for succeeded requests only.
    """
    models = {r["custom_id"]: r.get("model", default_model) for r in sub}
    collected = {}
    for res in client.messages.batches.results(batch_id):
        if res.result.type != "succeeded":
            continue
        msg = res.result.message
        _tally(models.get(res.custom_id, default_model), msg, batch=True)
        if getattr(msg, "stop_reason", None) == "refusal":
            continue
        collected[res.custom_id] = "".join(
            b.text for b in msg.content if getattr(b, "type", None) == "text"
        ).strip()
    return collected


def _sub_batches(seq, max_count, max_bytes):
    """Split requests into batches under BOTH the count and total-size ceiling. A
    single request larger than max_bytes still goes out on its own; the size guard
    only prevents many requests from summing past it."""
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
