"""Route text generation to Claude or to any server that accepts OpenAI's chat format, including
the self-hosted Cloud Run service. Callers call complete() without knowing which is live.
"""
import config

DEFAULT_MAX_TOKENS = 2000


def on_openai_format():
    return config.load('BACKEND') == "openai-compatible"


def complete(system, prompt, max_tokens=DEFAULT_MAX_TOKENS, flag_truncation=False):
    if on_openai_format():
        from backends import openai_client
        from backends.anthropic_client import Truncated
        reply = openai_client.complete(system, prompt, max_tokens)
        if flag_truncation and reply["truncated"]:
            raise Truncated(reply["text"])
        return reply["text"]
    from backends.anthropic_client import complete as _complete
    return _complete(system, prompt, max_tokens, flag_truncation=flag_truncation)


def thinks(model):
    """Whether this model thinks before it answers, spending output tokens on it."""
    if on_openai_format():
        from backends import openai_client
        return openai_client.reasons(model)
    from backends import anthropic_client
    return anthropic_client.thinks(model)


def batch_provider():
    """Who answers a batch sent now: "Anthropic", "OpenAI", or empty when the server in use takes no batches."""
    if not on_openai_format():
        return "Anthropic"
    from backends import openai_client
    if openai_client.batch_available(config.load('LLM_BASE_URL') or ""):
        return "OpenAI"
    return ""


def submit_batch(requests):
    """Send many requests as a batch to the provider in use and return the batch ids at once."""
    if on_openai_format():
        from backends import openai_client
        return openai_client.submit_batch(requests)
    from backends import anthropic_client
    return anthropic_client.submit_batch(requests)


def usage_snapshot():
    """The tokens this run has used so far, live and in batches, as the provider reported them."""
    if on_openai_format():
        from backends import openai_client
        return openai_client.usage_snapshot()
    from backends import anthropic_client
    return anthropic_client.usage_snapshot()


def reset_usage():
    if on_openai_format():
        from backends import openai_client
        openai_client.reset_usage()
        return
    from backends import anthropic_client
    anthropic_client.reset_usage()
