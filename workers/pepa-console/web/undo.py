"""Remember the last reversible change to skips, lists or kept files, and put it back when the snackbar's Undo is pressed.
Skips, list changes and deletes all offer it.
"""
import json

from flask import session

from web import kept, lists, paths
from web.settings import SETTINGS

UNDO_KEY = "undo"
UNDO_FILE_NAME = "undo.json"


def undo_file():
    """Where the last change is kept: beside the key store, since a long list of names does not fit in a cookie."""
    return SETTINGS["keys_file"].parent / UNDO_FILE_NAME


def remember(change):
    """Keep one change on disk and mark in the session that it can be undone."""
    paths.write_json(undo_file(), change)
    session[UNDO_KEY] = True


def remember_skips(names, app_names):
    """Remember which of these items each stage skipped before a skip change, so Undo restores exactly that."""
    excluded = paths.load_excluded()
    before = {}
    for app_name in app_names:
        before[app_name] = [name for name in names if name in excluded[app_name]]
    remember({"kind": "skips", "names": names, "before": before})


def remember_list(list_name, stems, added):
    """Remember papers just added to a list (`added` True) or taken out of it, so Undo does the opposite."""
    remember({"kind": "list", "list": list_name, "stems": stems, "added": added})


def can_undo():
    """Whether the last change can still be undone."""
    return UNDO_KEY in session and undo_file().exists()


def undo():
    """Put the last remembered change back, forget it, and say what was put back.

    Raises:
        ValueError: there is nothing to undo.
    """
    flagged = session.pop(UNDO_KEY, None)
    if not flagged or not undo_file().exists():
        raise ValueError("There is nothing to undo.")
    change = json.loads(undo_file().read_text(encoding="utf-8"))
    undo_file().unlink()
    if change["kind"] == "deleted":
        return kept.restore(change)
    if change["kind"] == "skips":
        for app_name, skipped in change["before"].items():
            paths.set_excluded(change["names"], app_name, False)
            paths.set_excluded(skipped, app_name, True)
        return "Undone: the skips are as they were."
    if change["added"]:
        for stem in change["stems"]:
            lists.remove_from_list(change["list"], stem)
        if not lists.list_papers(change["list"]):
            lists.delete_list(change["list"])
            return f"Undone: the new list {change['list']} is gone again."
        return f"Undone: taken out of {change['list']} again."
    lists.add_to_list(change["list"], change["stems"])
    return f"Undone: back in {change['list']}."
