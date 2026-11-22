"""Write each document whole as one markdown file, set-aside pages kept and marked by kind.
Later workers read only chapter files; this is the record once the PDF leaves.
"""
from pathlib import Path

from . import marks

FOLDER = "complete"
MARGINS_HEADING = "> Page margins: lines set small above or below the text of a page\n\n"
# The kinds a user can give a left-out page, in the words the complete file uses.
KIND_WORDS = {
    "front": "front matter",
    "acknowledgements": "acknowledgements",
    "contents": "contents",
    "notes": "notes",
    "bibliography": "bibliography",
    "index": "index",
}


def page_roles(stem: str, page_count: int, first_start: int) -> list:
    """What each page is, counted from 1: "" for text later workers read, else the kind it is set aside as.

    A page the user left out takes the kind they marked; any other page before the first chapter is front matter.
    """
    left_out = marks.left_out_pages(stem)
    kinds = marks.page_kinds(stem)
    roles = []
    for number in range(1, page_count + 1):
        if number in left_out:
            roles.append(KIND_WORDS.get(kinds.get(number, ""), "left out"))
        elif number < first_start:
            roles.append("front matter")
        else:
            roles.append("")
    return roles


def role_runs(roles: list) -> list:
    """Consecutive pages sharing one role, as {"role", "first", "last"} with pages counted from 1."""
    runs = []
    for number, role in enumerate(roles, start=1):
        if runs and runs[-1]["role"] == role:
            runs[-1]["last"] = number
        else:
            runs.append({"role": role, "first": number, "last": number})
    return runs


def run_heading(run: dict) -> str:
    """The line that opens a set-aside stretch in the complete file, or "" for text later workers read."""
    if not run["role"]:
        return ""
    where = f"pages {run['first']} to {run['last']}"
    if run["first"] == run["last"]:
        where = f"page {run['first']}"
    return f"> Set aside as {run['role']}: {where}\n\n"


def write_complete(stem: str, text_dir: Path, parts: list) -> Path:
    """Write the parts in order to complete/text_<stem>.md beside the chapter files' folder, and return its path."""
    folder = text_dir.parent / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    kept = [part.strip() for part in parts if part.strip()]
    path = folder / f"text_{stem}.md"
    path.write_text("\n\n".join(kept) + "\n", encoding="utf-8")
    return path
