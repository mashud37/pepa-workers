"""Rename and delete what the user keeps: chats, notes, maps, outlines, checks and Library items.
A delete moves files to the project's deleted folder, so Undo puts them back.
"""
import shutil
from datetime import datetime
from pathlib import Path

from web import asking, drafting, explore, lists, maps, names, paths, reviews

DELETED_FOLDER = Path("pepa-console") / "deleted"
DELETED_TIME = "%Y%m%d_%H%M%S_%f"
SUMMARY_PREFIXES = [
    "sum_",
    "para_",
    "quote_",
]
# What each kind is called in a message, and the page its list is on after a delete.
KINDS = {
    "chat": {"words": "the chat", "after": ("explore.ask_page", {"mode": "chat"})},
    "notes": {"words": "the notes", "after": ("explore.ask_page", {"mode": "template", "kind": "notes"})},
    "map": {"words": "the map", "after": ("explore.map_page", {})},
    "outline": {"words": "the outline", "after": ("explore.ask_page", {"mode": "template", "kind": "outline"})},
    "check": {"words": "the check", "after": ("explore.ask_page", {"mode": "template", "kind": "check"})},
    "find": {"words": "the search", "after": ("explore.explore_page", {"by": "document"})},
    "item": {"words": "the item", "after": ("console.library", {})},
}


# ---- Names the user gave ----

def rename(key, name):
    """Give a kept thing a name of the user's own; an empty name brings back its usual one.

    Raises:
        ValueError: a key that names nothing kept, or a name that is too long.
    """
    if not files_of(key) or key.startswith("item:"):
        raise ValueError("That is no longer kept.")
    names.set_name(key, name)


# ---- The files each kept thing is made of ----

def same_stem_files(folder, file_name):
    """Every file in a folder that shares this file's name before its suffix, such as a map's .json and .md."""
    stem = Path(file_name).stem
    found = []
    for path in folder.glob(stem + ".*"):
        if path.stem == stem and path.is_file():
            found.append(path)
    return found


def check_files(name):
    """The files of one check report: each part that was written."""
    record = drafting.load_made_from().get(name)
    if record is None or record.get("kind") != "check":
        return []
    found = []
    for check, file_name in record["parts"].items():
        path = drafting.source_path(f"{drafting.CHECKS[check]['kind']}:{file_name}")
        if path is not None:
            found.append(path)
    return found


def item_files(name):
    """Everything the Library keeps for one item: its prepared text, its summaries, and its PDF copy when the console made it."""
    stem = Path(name).stem
    prepared_folder = paths.chosen("pepa-prep", "results")
    found = []
    complete = prepared_folder / "complete" / f"text_{stem}.md"
    if complete.is_file():
        found.append(complete)
    summaries = paths.chosen("pepa-sum", "results")
    for text_name in paths.prepared_names(stem):
        found.append(prepared_folder / "text" / text_name)
        core = text_name[len("text_"):-len(".md")]
        for prefix in SUMMARY_PREFIXES:
            summary = summaries / f"{prefix}{core}.md"
            if summary.is_file():
                found.append(summary)
    pdf = paths.chosen("pepa-prep", "sources") / name
    if paths.own_pdf_folder() and pdf.is_file():
        found.append(pdf)
    return found


def is_library_item(name):
    """True when a name can be an item in the Library: a PDF's name inside its folder, not taken out already.
    A full path or one climbing out with ".." is never an item, so a delete stays inside the project."""
    path = Path(name)
    if not name or path.anchor or ".." in path.parts:
        return False
    return name not in paths.load_dropped()


def files_of(key):
    """The files a key names, which a delete moves; [] when nothing by that key is kept."""
    kind, _, name = key.partition(":")
    name = name if kind == "item" else Path(name).name
    if not name:
        return []
    if kind == "chat":
        path = maps.results_folder() / name
        if not path.match(asking.CONVERSATION_PATTERN) or not path.is_file():
            return []
        return [path] + same_stem_files(asking.papers_folder(), name)
    if kind == "notes":
        path = maps.results_folder() / name
        if not path.match(reviews.REVIEW_PATTERN) or not path.is_file():
            return []
        return same_stem_files(maps.results_folder(), name)
    if kind == "map":
        if maps.load_map(name) is None:
            return []
        return same_stem_files(maps.results_folder(), name)
    if kind == "outline":
        path = drafting.source_path(key)
        return [path] if path is not None else []
    if kind == "check":
        return check_files(name)
    if kind == "find":
        path = explore.finds_folder() / name
        return [path] if path.match(explore.FIND_PATTERN) and path.is_file() else []
    if kind == "item" and is_library_item(name):
        return item_files(name)
    return []


# ---- Items taken out of the Library ----

def bring_back_copied(names):
    """Bring back into the Library any removed item whose PDF the user just copied in again."""
    for name in names:
        if name in paths.load_dropped():
            paths.set_dropped(name, False)
            for app_name in paths.EXCLUDING_APPS:
                paths.set_excluded([Path(name).name], app_name, False)


def item_lists(name):
    """The lists that hold one of the item's papers, as {list name: [paper names]}."""
    stem = Path(name).stem
    cores = [text_name[len("text_"):-len(".md")] for text_name in paths.prepared_names(stem)] + [stem]
    held = {}
    for entry in lists.all_lists():
        inside = [paper for paper in lists.read_list(entry["name"]) if paper in cores]
        if inside:
            held[entry["name"]] = inside
    return held


# ---- Delete and undo ----

def deleted_folder():
    """A fresh folder for one delete, inside the project's deleted folder."""
    folder = paths.project_folder() / DELETED_FOLDER / datetime.now().strftime(DELETED_TIME)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def delete(key):
    """Move a kept thing's files to the deleted folder.

    Returns:
        dict with "words", the message the page shows, and "change", what Undo needs to put it back.

    Raises:
        ValueError: a key that names nothing kept.
    """
    kind, _, name = key.partition(":")
    files = files_of(key)
    kept_now = bool(files)
    if kind == "item":
        kept_now = is_library_item(name)
    if kind not in KINDS or not kept_now:
        raise ValueError("That is no longer kept.")
    folder = deleted_folder()
    moves = []
    for number, path in enumerate(files):
        if not path.is_file():
            continue
        target = folder / f"{number}_{path.name}"
        shutil.move(str(path), str(target))
        moves.append([str(target), str(path)])
    change = {"kind": "deleted", "key": key, "moves": moves, "made_from": {}, "lists": {}, "skipped": {}}
    if kind == "check":
        records = drafting.load_made_from()
        change["made_from"][name] = records.pop(name)
        paths.write_json(paths.project_folder() / drafting.MADE_FROM_FILE, records)
    if kind == "item":
        change["lists"] = item_lists(name)
        for list_name, inside in change["lists"].items():
            for paper in inside:
                lists.remove_from_list(list_name, paper)
        excluded = paths.load_excluded()
        for app_name in paths.EXCLUDING_APPS:
            change["skipped"][app_name] = Path(name).name in excluded[app_name]
            paths.set_excluded([Path(name).name], app_name, True)
        paths.set_dropped(name, True)
    words = f"Deleted {KINDS[kind]['words']}."
    if kind == "item":
        words = "Removed the item from the Library."
    return {"words": words, "change": change}


def remove_items(names):
    """Take these items out of the Library with everything kept for them.

    Returns:
        dict with "words" and "change", as delete gives.

    Raises:
        ValueError: none of the names is an item still in the Library.
    """
    parts = []
    for name in names:
        if is_library_item(name):
            parts.append(delete("item:" + name)["change"])
    if not parts:
        raise ValueError("Tick at least one item still in the Library.")
    words = "Removed the item from the Library."
    if len(parts) > 1:
        words = f"Removed {len(parts):,} items from the Library."
    return {"words": words, "change": {"kind": "deleted", "key": "item:", "parts": parts}}


def restore(change):
    """Put back what one delete moved away, with its record, its places in lists and its skips."""
    if "parts" in change:
        for part in change["parts"]:
            restore(part)
        return "Undone: the items are back in the Library."
    for target, original in change["moves"]:
        Path(original).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(target, original)
    if change["made_from"]:
        records = drafting.load_made_from()
        records.update(change["made_from"])
        paths.write_json(paths.project_folder() / drafting.MADE_FROM_FILE, records)
    kind, _, name = change["key"].partition(":")
    if kind == "item":
        for list_name, inside in change["lists"].items():
            lists.add_to_list(list_name, inside)
        for app_name, was_skipped in change["skipped"].items():
            paths.set_excluded([Path(name).name], app_name, was_skipped)
        paths.set_dropped(name, False)
    return f"Undone: {KINDS[kind]['words']} is back."
