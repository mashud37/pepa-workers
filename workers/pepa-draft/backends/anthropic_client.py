"""Call Claude as the primary generation backend.
"""
import sys
import threading
import time

import config

_RETRYABLE = (429, 500, 502, 503, 529)
_REFUSED_KEY = (401, 403)
REFUSED_KEY_MESSAGE = "Anthropic refused the API key: it may have expired or been revoked. Add a new key and run again."
DEFAULT_MAX_TOKENS = 4000

# Older models do not think unless asked. Newer ones think before they answer, spending the same
# output limit, so they get room for thinking and a set effort.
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

# Token usage keyed by model, so the sketch is costed against each model's own price.
_usage_lock = threading.Lock()
_usage = {}


def usage_snapshot():
    """Tokens used per model since the last reset, the basis for the sketch's cost estimate."""
    with _usage_lock:
        return {model: dict(totals) for model, totals in _usage.items()}


def reset_usage():
    with _usage_lock:
        _usage.clear()


def _tally(model, msg):
    """Add one answer's token counts to this model's totals."""
    usage = msg.usage
    if usage is None:
        return
    with _usage_lock:
        totals = _usage.setdefault(model, {"input": 0, "output": 0, "calls": 0})
        totals["input"] += usage.input_tokens or 0
        totals["output"] += usage.output_tokens or 0
        totals["calls"] += 1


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


def _send(client, model, system, messages, max_tokens):
    """One streamed request.

    Returns:
        dict with "text", the answer, and "truncated", True when it stopped at the output limit.
    """
    limit = max_tokens
    extra = {}
    if stops_thinking(model):
        extra = {"thinking": STOP_THINKING[model]}
    elif thinks(model):
        limit = max_tokens + THINKING_TOKENS * config.THINKING_ROOM[config.THINKING]
        extra = {"output_config": {"effort": EFFORT[config.THINKING]}}
    with client.messages.stream(
        model=model,
        max_tokens=limit,
        system=system,
        messages=messages,
        extra_body=extra,
    ) as stream:
        msg = stream.get_final_message()
    _tally(model, msg)
    if msg.stop_reason == "refusal":
        raise SystemExit("The model declined to write this section.")
    text = "".join(b.text for b in msg.content if b.type == "text")
    return {"text": text, "truncated": msg.stop_reason == "max_tokens"}


def _send_with_retries(client, model, system, messages, max_tokens):
    """_send, tried again twice on a busy or unreachable server."""
    import anthropic
    for attempt in range(3):
        try:
            return _send(client, model, system, messages, max_tokens)
        except anthropic.APIStatusError as e:
            status = getattr(e, "status_code", None)
            if status in _RETRYABLE and attempt < 2:
                time.sleep(2 ** attempt)
                continue
            if status in _REFUSED_KEY:
                raise SystemExit(REFUSED_KEY_MESSAGE)
            raise SystemExit(f"Anthropic API error {status}: {getattr(e, 'message', e)}")
        except anthropic.APIConnectionError as e:
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise SystemExit(f"Could not reach the Anthropic API: {e}")


def complete(system: str, prompt: str, max_tokens: int = DEFAULT_MAX_TOKENS, model: str = None) -> str:
    """Send a completion request to the Anthropic API, continuing the answer when it reaches the output limit.

    Args:
        system: System prompt.
        prompt: User prompt.
        max_tokens: Room for the answer; a model that thinks gets more for its thinking.
        model: Model ID override (default: config.draft_model()).

    Returns:
        Response text string.
    """
    try:
        import anthropic
    except ImportError:
        raise SystemExit("anthropic package missing. Run: pip install -r requirements.txt")

    key = config.get("anthropic_api_key")
    if not key:
        raise SystemExit("No ANTHROPIC_API_KEY. Set it in secrets.yaml or env var.")

    model = model or config.draft_model()
    client = anthropic.Anthropic(api_key=key)
    messages = [{"role": "user", "content": prompt}]
    parts = []
    for round_number in range(1 + CONTINUATIONS):
        reply = _send_with_retries(client, model, system, messages, max_tokens)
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
