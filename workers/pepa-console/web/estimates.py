"""Word what a paid step costs from a worker's --estimate, and turn an approved cost into the worker's flag.
Every run form shows these words before its Run button.
"""
import math

from web import jobs

# What a run form posts as its approved cost when the model has no list price.
NO_PRICE = "unknown"


def dollars_words(dollars):
    """An amount at list price in words, such as "under $0.01" or "about $0.42"."""
    if dollars < 0.01:
        return "under $0.01"
    return f"about ${dollars:.2f}"


def cost_words(estimate):
    """One sentence on what a step costs: tokens and model for a model call, lookups for OpenAlex."""
    if estimate.get("model") == "OpenAlex":
        if not estimate["works"]:
            return "Every paper is already looked up."
        return f"{estimate['works']:,} works to look up, covering {estimate['papers']:,} papers, since a book's chapters share one lookup: {estimate['by_doi']:,} by a DOI printed in the paper or held in your export, and {estimate['by_search']:,} by a title search on Crossref. Both are free."
    tokens = estimate.get("tokens", 0) + estimate.get("input_tokens", 0) + estimate.get("output_tokens", 0)
    if estimate["dollars"] == 0:
        return "Runs on your computer, at no cost."
    if estimate["dollars"] is None:
        return f"About {tokens:,} tokens; the price of this model is not known here."
    return f"About {tokens:,} tokens: {dollars_words(estimate['dollars'])} at list price."


def estimate(app_name, command_name, flags, environment=None):
    """What a paid step will cost, as the worker's estimate plus "words", or {"no_reply": why} when the worker could not say.

    Args:
        environment: variables for this one estimate, such as the model a run form asked for.
    """
    reply = jobs.json_reply(app_name, command_name, flags + ["--estimate"], environment)
    if "no_reply" in reply:
        return reply
    reply["words"] = cost_words(reply)
    if "paid_upto" in reply:
        reply["paid_words"] = dollars_words(reply["paid_upto"]).replace("about", "at most")
    return reply


def index_words(reply):
    """The Library's cost line, its part of the question before Run, and its dollars, from pepa-review's index estimate."""
    if not reply["papers"]:
        return {"words": "Nothing to add: every summarised paper is in the review index.", "ask": "", "dollars": 0, "limit": 0}
    papers = f"{reply['papers']:,} papers"
    if reply["papers"] == 1:
        papers = "1 paper"
    return {"words": f"{papers} to add to the review index. {cost_words(reply)}", "ask": f"add {papers} to the review index", "dollars": reply["dollars"], "limit": reply["dollars"]}


def citation_words(reply):
    """The Library's cost line, its part of the question before Run, and its dollars, from pepa-review's citation lookup estimate.

    Only the paid title search costs money, so a lookup without it is free and asks nothing. Its limit is the
    search's true ceiling, every work searched, so a run is never stopped for a low estimate.
    """
    if not reply["works"]:
        return {"words": "Every paper is already looked up.", "ask": "", "dollars": 0, "limit": 0}
    works = f"{reply['works']:,} works"
    if reply["works"] == 1:
        works = "1 work"
    if "paid_search" not in reply["sources"]:
        return {"words": f"{works} to look up. The lookup is free.", "ask": "", "dollars": 0, "limit": 0}
    dollars = reply.get("dollars", reply["paid_upto"])
    words = f"{works} to look up; the paid title search costs {dollars_words(dollars)} at list price, and at most ${approve_value(reply['paid_upto'])} if every work needs it, billed to your OpenAlex key."
    return {"words": words, "ask": f"look up {works} with the paid title search", "dollars": dollars, "limit": reply["paid_upto"]}


def approve_value(dollars):
    """What a form posts as the cost it approves: the dollars rounded up to the cent, or "unknown" when there is no price."""
    if dollars is None:
        return NO_PRICE
    return f"{math.ceil(dollars * 100) / 100:.2f}"


def approve_flag(posted):
    """The value of --approve-cost for an approved cost a form posted: the amount, "inf" for "unknown", or "" for no flag.

    Raises:
        ValueError: the posted value is neither blank, "unknown" nor an amount in dollars.
    """
    text = posted.strip()
    if text == NO_PRICE:
        return "inf"
    if text and not text.replace(".", "", 1).isdigit():
        raise ValueError("The approved cost must be an amount in dollars, like 2.50. Reload the page and try again.")
    return text


def approved_values(values, form):
    """A run's values with the cost its form approved added as --approve-cost, when the form approved one.

    Raises:
        ValueError: the form's approved cost is not an amount in dollars.
    """
    amount = approve_flag(form.get("approve", ""))
    if not amount:
        return values
    return {**values, "--approve-cost": amount}
