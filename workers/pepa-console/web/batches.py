"""Read which papers wait in a batch at Anthropic or OpenAI from pepa-sum's tickets.
The Library marks those papers and resumes the wait for them when it opens."""
import json
from pathlib import Path

from web import paths

TICKETS_FOLDER = ["pepa-sum", "data", "batches"]


def waiting_stems():
    """Who each paper waiting in a batch not yet collected waits on, by the name its prepared text was written under.
    Tickets that name no provider were sent to Anthropic."""
    folder = paths.project_folder().joinpath(*TICKETS_FOLDER)
    waiting = {}
    if not folder.is_dir():
        return waiting
    for path in folder.glob("*.json"):
        ticket = json.loads(path.read_text(encoding="utf-8"))
        if ticket["state"] != "open":
            continue
        for plan in ticket["plans"]:
            waiting[Path(plan["pdf"]).stem.removeprefix("text_")] = ticket.get("provider", "Anthropic")
    return waiting


def provider_for(stem, waiting):
    """Who a paper waits on, counting a book waiting chapter by chapter, or empty when it waits on no one."""
    for other, provider in waiting.items():
        if other == stem or other.startswith(stem + "_"):
            return provider
    return ""
