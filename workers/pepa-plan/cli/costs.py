"""Estimate what the quality calls of an outline or a feedback run cost, from the size of the prompts they send.
The console shows these estimates before every paid step.
"""
import config
from backends import llm
from cli import ui

# A conservative count: the newer tokenizers split English into about three characters a token.
CHARS_PER_TOKEN = 3
# Thinking is billed as output; a model that thinks is allowed this much per call at the usual setting.
THINKING_TOKENS_PER_CALL = 4000
LOCAL_ADDRESSES = [
    "localhost",
    "127.0.0.1",
]


def thinking_tokens(model):
    """The output tokens one call to this model is expected to spend thinking."""
    if llm.thinks(model):
        return THINKING_TOKENS_PER_CALL * config.THINKING_ROOM[config.THINKING]
    return 0


def on_this_computer():
    """True when the openai-compatible backend points at a model server on this computer, which costs nothing."""
    if config.load()["backend"] != "openai-compatible":
        return False
    base_url = config.get("llm_base_url") or ""
    for address in LOCAL_ADDRESSES:
        if address in base_url:
            return True
    return False


def estimate(calls):
    """The estimated cost of a list of quality calls, each {"input_chars", "output_tokens"}.

    Returns:
        dict with "calls", "input_tokens", "output_tokens", "model" and "dollars" (None when the
        model's price is not known here, 0 for a server on this computer).
    """
    model = config.model_names()["quality"] or ""
    input_tokens = 0
    output_tokens = 0
    for call in calls:
        input_tokens += call["input_chars"] // CHARS_PER_TOKEN
        output_tokens += call["output_tokens"] + thinking_tokens(model)
    price = config.price_per_mtok(model)
    dollars = None
    if price is not None:
        dollars = (input_tokens * price[0] + output_tokens * price[1]) / 1_000_000
    if on_this_computer():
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
