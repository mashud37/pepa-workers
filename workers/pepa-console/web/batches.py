"""Read which papers wait in a batch at Anthropic from pepa-sum's tickets.
The Library marks those papers and resumes the wait for them when it opens."""
import json
from pathlib import Path

from web import paths

TICKETS_FOLDER = ["pepa-sum", "data", "batches"]


def waiting_stems():
    """The papers waiting in a batch not yet collected, by the name their prepared text was written under."""
    folder = paths.project_folder().joinpath(*TICKETS_FOLDER)
    stems = set()
    if not folder.is_dir():
        return stems
    for path in folder.glob("*.json"):
        ticket = json.loads(path.read_text(encoding="utf-8"))
        if ticket["state"] != "open":
            continue
        for plan in ticket["plans"]:
            stems.add(Path(plan["pdf"]).stem.removeprefix("text_"))
    return stems
