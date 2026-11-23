"""Route generation calls to the configured backend: Claude, or any server that accepts OpenAI's chat format."""
import config

DEFAULT_MAX_TOKENS = 4000


def complete(system, prompt, max_tokens=DEFAULT_MAX_TOKENS, quality=False):
    """Send a completion. quality=True uses the quality model for outline,
    refine, and review; the default fast model labels moves."""
    settings = config.load()
    if settings["backend"] == "openai-compatible":
        from backends import openai_client
        return openai_client.complete(system, prompt, max_tokens, quality)
    from backends import anthropic_client
    model = settings["review_model"] if quality else settings["anthropic_model"]
    return anthropic_client.complete(system, prompt, max_tokens=max_tokens, model=model)


def on_openai_format():
    return config.load()["backend"] == "openai-compatible"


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
    if openai_client.batch_available():
        return "OpenAI"
    return ""


def run_batch(requests, on_progress=None, on_created=None):
    """Run many calls as a batch at the provider in use and return the answers by custom id."""
    if on_openai_format():
        from backends import openai_client
        return openai_client.run_batch(requests, on_progress=on_progress, on_created=on_created)
    from backends import anthropic_client
    return anthropic_client.run_batch(requests, on_progress=on_progress, on_created=on_created)


def usage_snapshot():
    """Tokens used per model since the last reset, as the provider reported them."""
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
