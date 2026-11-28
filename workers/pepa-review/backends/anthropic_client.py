"""Call Claude, Anthropic's API, as the default generation backend."""
import sys
import threading
import time

import config

_RETRYABLE = (429, 500, 502, 503, 529)
_REFUSED_KEY = (401, 403)
REFUSED_KEY_MESSAGE = "Anthropic refused the API key: it may have expired or been revoked. Add a new key and run again."
DEFAULT_MAX_TOKENS = 4000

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
# A dated model id ends in a dash and eight digits, such as -20251001.
DATE_SUFFIX_LENGTH = 9

# A reply that still reaches its limit is continued in a follow-up turn, at most this many times.
CONTINUATIONS = 2
CONTINUE_PROMPT = "You reached the length limit. Continue from where the text above ends, starting a new paragraph, without repeating anything and without any preamble."


_usage_lock = threading.Lock()
_usage = {}


def count_usage(model, usage):
    """Add one answer's token counts to this model's totals; a reply that reports none adds nothing."""
    if usage is None:
        return
    with _usage_lock:
        totals = _usage.setdefault(model, {"input": 0, "output": 0, "calls": 0})
        totals["input"] += usage.input_tokens or 0
        totals["output"] += usage.output_tokens or 0
        totals["calls"] += 1


def usage_snapshot():
    """Tokens used per model in this run, as Anthropic reported them."""
    with _usage_lock:
        return {model: dict(totals) for model, totals in _usage.items()}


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
    return config.THINKING == "off" and stop_thinking_field(model) is not None


def stop_thinking_field(model):
    """The field that tells this model not to think, or None when it accepts none.
    A model matches a name alone or with a date after it, so claude-opus-5-5 never takes claude-opus-5's field."""
    for name in STOP_THINKING:
        if not model.startswith(name):
            continue
        rest = model[len(name):]
        dated = rest.startswith("-") and len(rest) == DATE_SUFFIX_LENGTH and rest[1:].isdigit()
        if rest == "" or dated:
            return STOP_THINKING[name]
    return None


def thinking_room(model):
    """The output tokens set aside for thinking: none for an older model or one told not to think, twice the usual for more."""
    if not thinks(model) or stops_thinking(model):
        return 0
    if config.THINKING == "more":
        return 2 * THINKING_TOKENS
    return THINKING_TOKENS


def _sampling(model):
    """The extra request fields for this model and the thinking setting; none for an older model."""
    if not thinks(model):
        return {}
    if stops_thinking(model):
        return {"thinking": stop_thinking_field(model)}
    return {"output_config": {"effort": EFFORT[config.THINKING]}}


def _send(client, model, system, messages, max_tokens):
    """One streamed request, retried on a busy or unreachable server.

    Returns:
        dict with "text", the answer, and "truncated", True when it stopped at the output limit.
    """
    import anthropic
    for attempt in range(3):
        try:
            with client.messages.stream(
                model=model,
                max_tokens=max_tokens + thinking_room(model),
                system=system,
                messages=messages,
                extra_body=_sampling(model),
            ) as stream:
                msg = stream.get_final_message()
            count_usage(model, msg.usage)
            if msg.stop_reason == "refusal":
                raise SystemExit("The model declined to answer this request.")
            text = "".join(b.text for b in msg.content if b.type == "text")
            return {"text": text, "truncated": msg.stop_reason == "max_tokens"}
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


def complete(system, prompt, max_tokens=DEFAULT_MAX_TOKENS, model=None):
    """Send one prompt and return the whole answer, continuing it when it reaches the output limit."""
    try:
        import anthropic
    except ImportError:
        raise SystemExit("anthropic package missing. Run: pip install -r requirements.txt")

    key = config.setting("anthropic_api_key")
    if not key:
        raise SystemExit(
            "No ANTHROPIC_API_KEY. Set it in secrets.yaml or the ANTHROPIC_API_KEY env "
            f"var. Run: {config.COMMAND} install"
        )

    model = model or config.setting("anthropic_model")
    client = anthropic.Anthropic(api_key=key)
    messages = [{"role": "user", "content": prompt}]
    parts = []
    for round_number in range(1 + CONTINUATIONS):
        reply = _send(client, model, system, messages, max_tokens)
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
