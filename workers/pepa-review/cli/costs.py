"""Estimate what a paid command costs before it runs, from the size of the briefs it will send.
The console shows these estimates before every paid step.
"""
import config
from backends.anthropic_client import thinks

# List prices in US dollars per million tokens at the standard rate, input then output, from Anthropic's and
# OpenAI's price pages; a model missing here has no known price.
PRICES_PER_MILLION = {
    "claude-haiku-4-5": (1.0, 5.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-opus-4-8": (5.0, 25.0),
    "gpt-6.2-astra": (8.0, 40.0),
    "gpt-6.2-sol": (2.0, 10.0),
    "gpt-6.1-sol": (2.0, 10.0),
    "gpt-6.1-terra": (1.0, 5.0),
    "gpt-6-astra": (10.0, 50.0),
    "gpt-6-sol": (2.0, 10.0),
    "gpt-6-luna": (0.1, 0.5),
    "gpt-5.6-sol": (4.0, 20.0),
    "gpt-5.6-terra": (2.0, 12.0),
    "gpt-5.6-luna": (0.2, 1.2),
    "gpt-5.5-pro": (30.0, 180.0),
    "gpt-5.5": (5.0, 30.0),
    "gpt-5.4-pro": (30.0, 180.0),
    "gpt-5.4-mini": (0.75, 4.5),
    "gpt-5.4-nano": (0.2, 1.25),
    "gpt-5.4": (2.5, 15.0),
    "gpt-5.2-pro": (21.0, 168.0),
    "gpt-5.2": (1.75, 14.0),
    "gpt-5.1": (1.25, 10.0),
    "gpt-5-pro": (15.0, 120.0),
    "gpt-5-mini": (0.25, 2.0),
    "gpt-5-nano": (0.05, 0.4),
    "gpt-5": (1.25, 10.0),
    "gpt-4.1-mini": (0.4, 1.6),
    "gpt-4.1": (2.0, 8.0),
    "gpt-4o-mini": (0.15, 0.6),
    "gpt-4o": (2.5, 10.0),
    "o3-pro": (20.0, 80.0),
    "o3": (2.0, 8.0),
}
# A conservative count: the newer tokenizers split English into about three characters a token.
CHARS_PER_TOKEN = 3
# The instructions every call sends besides the briefs.
PROMPT_CHARS = 3000
# Thinking is billed as output; a model that thinks is allowed this much per call at medium effort.
THINKING_TOKENS_PER_CALL = 4000


def brief_chars(record):
    """How many characters one paper's brief adds to a prompt."""
    total = 0
    for field in ["authors", "title", "question", "arguments_text", "conclusions", "literature"]:
        total += len(record.get(field, "") or "")
    return total


def brief_chars_mean(records):
    """The mean brief size over the given papers, or 0 when there are none."""
    if not records:
        return 0
    total = 0
    for record in records:
        total += brief_chars(record)
    return total // len(records)


def price_of(model):
    """The model's (input, output) price per million tokens, or None when it is not known here.
    The longest matching name wins, so a mini model never takes its larger sibling's price."""
    best = ""
    for name in PRICES_PER_MILLION:
        if model.startswith(name) and len(name) > len(best):
            best = name
    return PRICES_PER_MILLION.get(best)


def estimate(calls, quality):
    """The cost of a list of calls, each {"input_chars", "output_tokens"}, on the fast or quality model.

    Returns:
        dict with "calls", "input_tokens", "output_tokens", "model", and "dollars", None when the
        model's price is not known here; a model on this computer is priced at nothing.
    """
    models = config.model_names()
    model = models["quality"] if quality else models["fast"]
    input_tokens = 0
    output_tokens = 0
    for call in calls:
        input_tokens += (call["input_chars"] + PROMPT_CHARS) // CHARS_PER_TOKEN
        output_tokens += call["output_tokens"]
        if thinks(model):
            output_tokens += THINKING_TOKENS_PER_CALL
    price = price_of(model)
    dollars = None
    if price is not None:
        dollars = (input_tokens * price[0] + output_tokens * price[1]) / 1_000_000
    base_url = config.setting("llm_base_url") or ""
    if config.backend() == "openai-compatible" and ("localhost" in base_url or "127.0.0.1" in base_url):
        dollars = 0.0
    return {
        "calls": len(calls),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "model": model,
        "dollars": dollars,
    }
