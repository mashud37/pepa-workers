"""List and read the notes pepa-review writes on the user's points, one section per point.
The Ask tab lists them and the notes page shows each.
"""
import json
from datetime import datetime
from pathlib import Path

from web import documents, maps, names

REVIEW_PATTERN = "review_*.md"
NAME_TIME = "%Y%m%d_%H%M%S"
# Where pepa-review starts the list of works the notes drew on; the page shows them beside the notes instead.
WORKS_HEADING = "\n\n---\n\n## Works drawn on"


def points_name(path):
    """The first words of the points the notes were written on, from the notes' file name."""
    return path.stem.removeprefix("review_").rsplit("_", 2)[0]


def all_reviews():
    """Every set of notes pepa-review has written, newest first, named by the points they were written on."""
    folder = maps.results_folder()
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.glob(REVIEW_PATTERN), key=lambda path: path.stat().st_mtime, reverse=True):
        found.append({
            "file": path.name,
            "outline": names.name_of("notes:" + path.name, "Notes on " + points_name(path)),
            "when": datetime.fromtimestamp(path.stat().st_mtime).strftime(documents.TIME_FORMAT),
        })
    return found


def review_view(name):
    """One set of notes as HTML with the papers it drew on named, or None when there are no such notes yet."""
    path = maps.results_folder() / Path(name).name
    if not path.match(REVIEW_PATTERN) or not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    papers = []
    works_file = path.with_suffix(".json")
    if works_file.is_file():
        papers = maps.named_papers(json.loads(works_file.read_text(encoding="utf-8"))["works"])
        text = text.partition(WORKS_HEADING)[0]
    return {
        "file": path.name,
        "outline": names.name_of("notes:" + path.name, "Notes on " + points_name(path)),
        "html": documents.render_markdown(text),
        "papers": papers,
    }


def new_name(points_path):
    """A file name for new notes, from the points file's name and the time they start."""
    return f"review_{points_path.stem}_{datetime.now().strftime(NAME_TIME)}.md"
