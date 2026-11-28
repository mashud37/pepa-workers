"""Keep each batch sent to Anthropic or OpenAI as a ticket on disk, and write its papers once it ends.
The `batches` command and the console's Library check these tickets.
"""
import json
import os
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import config
from cli import ui

TICKETS_DIR = config.DATA_DIR / "batches"
CHECK_EVERY_SECONDS = int(os.environ.get("PEPASUM_BATCH_CHECK_SECONDS", "60"))
COUNT_NAMES = [
    "processing",
    "succeeded",
    "errored",
    "canceled",
    "expired",
]


# ---- Tickets on disk ----

def ticket_path(ticket_id):
    return TICKETS_DIR / f"{ticket_id}.json"


def save_ticket(ticket):
    """Write a ticket through a temporary file, so a crash never leaves half a ticket behind."""
    TICKETS_DIR.mkdir(parents=True, exist_ok=True)
    path = ticket_path(ticket["id"])
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(ticket, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def load_tickets():
    """Every ticket kept, oldest first."""
    if not TICKETS_DIR.is_dir():
        return []
    tickets = []
    for path in sorted(TICKETS_DIR.glob("*.json")):
        tickets.append(json.loads(path.read_text(encoding="utf-8")))
    tickets.sort(key=lambda ticket: ticket["created"])
    return tickets


def new_ticket(batch_ids, plans, out_dir, request_count, provider):
    """Record a batch just sent, who answers it, and the plan that turns its answers back into each paper's documents."""
    stored_plans = []
    for plan in plans:
        stored_plans.append(dict(plan, pdf=str(plan["pdf"])))
    ticket = {
        "id": batch_ids[0],
        "batches": batch_ids,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": config.model_name(),
        "provider": provider,
        "address": config.load('LLM_BASE_URL') if provider == "OpenAI" else "",
        "out_dir": str(out_dir),
        "papers": len(plans),
        "requests": request_count,
        "state": "open",
        "counts": {name: 0 for name in COUNT_NAMES} | {"processing": request_count},
        "result": None,
        "plans": stored_plans,
    }
    save_ticket(ticket)
    return ticket


def pending_names():
    """The source file names waiting in a batch that has not been collected, so a new run leaves them out."""
    names = set()
    for ticket in load_tickets():
        if ticket["state"] == "open":
            for plan in ticket["plans"]:
                names.add(Path(plan["pdf"]).name)
    return names


# ---- Asking the provider ----

def provider_of(ticket):
    """Who answers this ticket's batches; tickets written before OpenAI batches were all sent to Anthropic."""
    return ticket.get("provider", "Anthropic")


def batch_status(ticket, batch_id):
    if provider_of(ticket) == "OpenAI":
        from backends import openai_client
        return openai_client.batch_status(ticket["address"], batch_id)
    from backends import anthropic_client
    return anthropic_client.batch_status(batch_id)


def collect_batch(ticket, batch_id):
    if provider_of(ticket) == "OpenAI":
        from backends import openai_client
        return openai_client.collect_batch(ticket["address"], batch_id)
    from backends import anthropic_client
    return anthropic_client.collect_batch(batch_id)


def cancel_batch(ticket, batch_id):
    if provider_of(ticket) == "OpenAI":
        from backends import openai_client
        openai_client.cancel_batch(ticket["address"], batch_id)
        return
    from backends import anthropic_client
    anthropic_client.cancel_batch(batch_id)


def providers_waiting(tickets):
    """The providers these tickets wait on, in words, such as "Anthropic and OpenAI"."""
    names = sorted({provider_of(ticket) for ticket in tickets})
    return " and ".join(names)


# ---- Checking and collecting ----

def refresh(ticket):
    """The ticket with its batches' latest counts from its provider, and its papers written once every batch has ended."""
    counts = {name: 0 for name in COUNT_NAMES}
    ended = True
    for batch_id in ticket["batches"]:
        status = batch_status(ticket, batch_id)
        for name in COUNT_NAMES:
            counts[name] += status["counts"][name]
        if status["state"] != "ended":
            ended = False
    updated = dict(ticket, counts=counts)
    if ended:
        updated = updated | collect(ticket)
    save_ticket(updated)
    return updated


def collect(ticket):
    """Write every paper's documents from an ended ticket's answers.

    Returns:
        dict with the ticket's new "state", when it was "collected", and its "result", papers done and failed.
    """
    from cli import summarize

    answers = {"results": {}, "truncated": set()}
    problems = Counter()
    for batch_id in ticket["batches"]:
        collected = collect_batch(ticket, batch_id)
        answers["results"].update(collected["results"])
        answers["truncated"] |= collected["truncated"]
        problems.update(collected["problems"])
    plans = [dict(plan, pdf=Path(plan["pdf"])) for plan in ticket["plans"]]
    assembled = summarize.assemble_batch(plans, answers, Path(ticket["out_dir"]))
    return {
        "state": "collected",
        "collected": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "result": {"done": assembled["done"], "failed": assembled["errors"], "why": main_problem(problems)},
    }


def main_problem(problems):
    """The most frequent reason a request went unanswered, or empty when every request was answered."""
    if not problems:
        return ""
    return problems.most_common(1)[0][0]


def answered_count(ticket):
    """How many of a ticket's requests its provider has finished, counting only what it reports as finished,
    since OpenAI reports no requests at all while it still checks the file."""
    counts = ticket["counts"]
    return counts["succeeded"] + counts["errored"] + counts["canceled"] + counts["expired"]


def report_result(ticket):
    """Print what a collected ticket wrote and, when papers failed, why.

    Returns:
        0 when every paper was written, 1 when any failed.
    """
    result = ticket["result"]
    ui.ok(f"{result['done']} of {ticket['papers']} item(s) summarised")
    if not result["failed"]:
        return 0
    why = result.get("why") or "their answers were incomplete"
    ui.error(f"{result['failed']} item(s) not summarised: {why}. Summarise tries them again next time.")
    return 1


def wait():
    """Check every open batch each minute until all have ended and their papers are written.

    Returns:
        0 when every paper was written, 1 when any failed.
    """
    waiting = [ticket for ticket in load_tickets() if ticket["state"] == "open"]
    if not waiting:
        ui.info("No batch is waiting.")
        return 0
    papers = sum(ticket["papers"] for ticket in waiting)
    ui.step(f"Waiting for {providers_waiting(waiting)} to answer {papers} item(s)")
    ui.info("Most batches finish within an hour, every batch within 24 hours. Closing the console loses nothing: the Library picks up the wait when it opens.")
    code = 0
    while waiting:
        still_open = []
        for ticket in waiting:
            ticket = refresh(ticket)
            if ticket["state"] == "open":
                answered = answered_count(ticket)
                share = round(100 * answered / max(1, ticket["requests"]))
                ui.info(f"[{share}%] {answered} of {ticket['requests']} request(s) answered, for {ticket['papers']} item(s)")
                still_open.append(ticket)
            else:
                code = max(code, report_result(ticket))
        waiting = still_open
        if waiting:
            time.sleep(CHECK_EVERY_SECONDS)
    return code


# ---- The command ----

def shown(ticket):
    """What a list of batches shows for one ticket, without the plans."""
    return {key: value for key, value in ticket.items() if key != "plans"}


def run(cancel=None, forget=None, as_json=False, wait_for_all=False):
    """Check every open batch and collect those that ended; or cancel one, or forget a collected one; or wait for all."""
    if wait_for_all:
        return wait()
    if cancel:
        cancelled = json.loads(ticket_path(cancel).read_text(encoding="utf-8"))
        for batch_id in cancelled["batches"]:
            cancel_batch(cancelled, batch_id)
    if forget:
        ticket_path(forget).unlink(missing_ok=True)
    tickets = []
    for ticket in load_tickets():
        if ticket["state"] == "open":
            ticket = refresh(ticket)
        tickets.append(ticket)
    if as_json:
        print(json.dumps({"tickets": [shown(ticket) for ticket in tickets]}))
        return 0
    if not tickets:
        ui.info("No batches.")
        return 0
    rows = []
    for ticket in tickets:
        outcome = f"{answered_count(ticket)} of {ticket['requests']} request(s) answered"
        if ticket["state"] == "collected":
            outcome = f"{ticket['result']['done']} written, {ticket['result']['failed']} failed"
        rows.append({
            "Batch": ticket["id"],
            "Sent to": provider_of(ticket),
            "Sent": ticket["created"],
            "Papers": ticket["papers"],
            "State": ticket["state"],
            "Progress": outcome,
        })
    ui.table(rows, ["Batch", "Sent to", "Sent", "Papers", "State", "Progress"])
    return 0
