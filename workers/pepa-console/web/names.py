"""Keep the names the user gives to chats, notes, maps, outlines and checks, by keys like "map:corpus_map_1.json".
Every page and list shows these names instead of the usual ones.
"""
import json
from pathlib import Path

from web import paths

NAMES_FILE = Path("pepa-console") / "names.json"
NAME_LENGTH = 120


def names_path():
    return paths.project_folder() / NAMES_FILE


def load_names():
    """Every name the user gave, by its key."""
    if not names_path().exists():
        return {}
    return json.loads(names_path().read_text(encoding="utf-8"))


def name_of(key, usual):
    """The name the user gave to this kept thing, else its usual name."""
    return load_names().get(key) or usual


def set_name(key, name):
    """Keep a name of the user's own for this key; an empty name brings back the usual one.

    Raises:
        ValueError: a name that is too long.
    """
    name = " ".join(name.split())
    if len(name) > NAME_LENGTH:
        raise ValueError(f"A name has at most {NAME_LENGTH} characters.")
    with paths.WRITE_LOCK:
        names = load_names()
        names.pop(key, None)
        if name:
            names[key] = name
        paths.write_json(names_path(), names)
