"""Estimate what a first draft costs, from the plan items and review text each section's call sends.
The console shows this estimate before a draft runs.
"""
import config
from backends.anthropic_client import thinks
from cli import ui
from corpus.parse_review import full_prose
from draft import prompt as P
from draft.sections import items_for_section
from draft.template import SECTIONS, targets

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
# The most of the review, of each retrieved passage and of each style example one call sends.
REVIEW_CHARS = 2000
PASSAGE_CHARS = 400
STYLE_CHARS = 1500
# Thinking is billed as output; a model that thinks is allowed this much per call at the usual setting.
THINKING_TOKENS_PER_CALL = 4000
LOCAL_ADDRESSES = [
    "localhost",
    "127.0.0.1",
]


def price_of(model):
    """The model's (input, output) price per million tokens, or None when it is not known here.
    The longest matching name wins, so a mini model never takes its larger sibling's price."""
    best = ""
    for name in PRICES_PER_MILLION:
        if model.startswith(name) and len(name) > len(best):
            best = name
    return PRICES_PER_MILLION.get(best)


def draft_estimate(plan_items, assignment, review_parsed, reading):
    """The estimated cost of drafting every section with plan items, at list price.

    Args:
        reading: "passages" and "style_samples", how many of each a section's call reads.

    Returns:
        dict with "sections", "input_tokens", "output_tokens", "model" and "dollars" (None when the
        price is not known here, 0 for a server on this computer).
    """
    word_targets = targets()
    review_chars = min(len(full_prose(review_parsed)), REVIEW_CHARS)
    context_chars = review_chars + reading["passages"] * PASSAGE_CHARS + reading["style_samples"] * STYLE_CHARS
    tokens_per_target_word = config.MAX_TOKENS_SECTION + config.MAX_TOKENS_LENGTHEN
    model = draft_model_name()
    thinking = 0
    if thinks(model):
        thinking = THINKING_TOKENS_PER_CALL * config.THINKING_ROOM[config.THINKING]
    input_chars = 0
    output_tokens = 0
    drafted = 0
    for section in SECTIONS:
        items = items_for_section(section["key"], assignment, plan_items)
        if not items:
            continue
        drafted += 1
        item_chars = sum(len(item["text"]) + len(item["move"]) for item in items)
        input_chars += 2 * (context_chars + item_chars + len(P.SYSTEM_DRAFT) + len(P.SECTION_PROMPT))
        output_tokens += word_targets[section["key"]] * tokens_per_target_word + 2 * thinking
    input_tokens = input_chars // CHARS_PER_TOKEN
    price = price_of(model)
    dollars = None
    if price is not None:
        dollars = (input_tokens * price[0] + output_tokens * price[1]) / 1_000_000
    if config.backend() == "openai-compatible":
        for address in LOCAL_ADDRESSES:
            if address in (config.get("llm_base_url") or ""):
                dollars = 0.0
    return {
        "sections": drafted,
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


def draft_model_name():
    """The model the configured backend drafts with."""
    if config.backend() == "openai-compatible":
        return config.get("llm_model") or ""
    return config.draft_model()
