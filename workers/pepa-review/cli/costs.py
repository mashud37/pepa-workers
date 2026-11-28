"""Estimate what a paid command costs before it runs, from the size of the briefs it will send.
The console shows these estimates before every paid step.
"""
import config
from backends import llm
from backends.anthropic_client import THINKING_TOKENS, thinking_room
from backends.openai_client import ANSWERS_WITHOUT_THINKING
from cli import ui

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
# Thinking is billed as output; a model that thinks is allowed this much per call at the usual setting,
# none when told not to think, twice as much for more.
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


def is_dated_name(model, listed):
    """True when a model's name is a listed name with a release date after it, such as
    claude-haiku-4-5-20251001 or gpt-4o-2024-08-06."""
    if not model.startswith(listed + "-"):
        return False
    date = model[len(listed) + 1:].replace("-", "")
    return date.isdigit() and len(date) == 8


def price_of(model):
    """The model's (input, output) price per million tokens, or None when it is not known here.
    Only the listed name itself or that name with a release date counts, so a model never borrows
    the price of another whose name it starts with."""
    for name, price in PRICES_PER_MILLION.items():
        if model == name or is_dated_name(model, name):
            return price
    return None


def estimate(calls, quality):
    """The cost of a list of calls, each {"input_chars", "output_tokens"}, on the fast or quality model.

    Returns:
        dict with "calls", "input_tokens", "output_tokens", "model", and "dollars", None when the
        model's price is not known here; a model on this computer is priced at nothing.
    """
    models = config.model_names()
    model = models["quality"] if quality else models["fast"]
    thinking_share = thinking_room(model) / THINKING_TOKENS
    if model.startswith(ANSWERS_WITHOUT_THINKING):
        thinking_share = 0
    input_tokens = 0
    output_tokens = 0
    for call in calls:
        input_tokens += (call["input_chars"] + PROMPT_CHARS) // CHARS_PER_TOKEN
        output_tokens += call["output_tokens"] + int(THINKING_TOKENS_PER_CALL * thinking_share)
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


def approve_spending(estimate, approved):
    """Go on, ask, or stop before the first paid call, from the estimate's dollars and the amount approved.

    Args:
        estimate: dict with "dollars" (None when the model has no list price) and "model".
        approved: None without --approve-cost, else the amount it gave (infinity when it gave none).

    Raises:
        SystemExit: the run stops before spending.
    """
    dollars = estimate["dollars"]
    model = estimate["model"]
    if dollars == 0:
        return
    if dollars is None:
        ui.warn(f"No list price on file for {model}, so the cost cannot be estimated.")
        if approved is not None:
            return
        if not ui.confirm("Spend without an estimate?", default_yes=False):
            raise SystemExit("Stopped before spending: this model has no list price on file.")
        return
    if approved is not None and dollars > approved:
        raise SystemExit(f"Stopped before spending: this would cost about ${dollars:.2f}, more than the ${approved:.2f} approved.")
    if dollars <= config.ASK_ABOVE_DOLLARS:
        ui.info(f"Est. cost ~${dollars:.2f} ({model})")
        return
    ui.warn(f"Estimated cost: ~${dollars:.2f} ({model})")
    if approved is not None:
        return
    if not ui.confirm("Cost exceeds threshold, proceed?", default_yes=False):
        raise SystemExit("Stopped before spending. Run again with --approve-cost to go ahead.")


def report_usage():
    """Print the tokens this run used, as the provider reported them, with their cost when every model's price is known."""
    snapshot = llm.usage_snapshot()
    total_in = 0
    total_out = 0
    total_calls = 0
    dollars = 0.0
    priced = True
    for model, used in snapshot.items():
        total_in += used["input"]
        total_out += used["output"]
        total_calls += used["calls"]
        price = price_of(model)
        if price is None:
            priced = False
            continue
        dollars += (used["input"] * price[0] + used["output"] * price[1]) / 1_000_000
    if not total_calls:
        return
    tokens = f"{total_in:,} in + {total_out:,} out over {total_calls} calls"
    if priced:
        ui.info(f"est. cost ~${dollars:.2f}  ·  {tokens}  ·  estimate only, verify pricing")
    else:
        ui.info(f"LLM usage: {tokens} (price unknown for some models)")
