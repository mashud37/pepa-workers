"""Read the field maps pepa-review writes as theme cards and theme pages.
The Map page shows them and starts new maps.
"""
from pathlib import Path

from web import connections, names, options, paths

MAP_KINDS = [
    {"prefix": "corpus_map_", "label": "Everything"},
    {"prefix": "list_map_", "label": "A list"},
    {"prefix": "thread_map_", "label": "A theme in detail"},
]
GIST_LENGTH = 260
# pepa-review maps a theme in detail only from this many papers (its MAP_SMALLEST).
DETAIL_SMALLEST = 6
# The drawing has this many colours a reader can tell apart; themes are numbered largest first, so the largest get them.
COLOURED_THEMES = 8
GROUP_CHOICES = {
    "themes": "Themes",
    "citations": "Citations (who cites whom)",
    "both": "Both",
}
GROUPING_WORDS = {
    "themes": "grouped by themes",
    "citations": "grouped by who cites whom",
    "both": "grouped by themes and citations",
}
DEFAULT_STORE_KEY = "default_map"


def results_folder():
    """Where pepa-review writes its maps, reviews and conversations."""
    return paths.chosen("pepa-review", "results")


def kind_of(file_name):
    """What a map covers, from its file name, or None for a file that is no map."""
    for kind in MAP_KINDS:
        if file_name.startswith(kind["prefix"]) and file_name.endswith(".json"):
            return kind
    return None


def all_maps():
    """Every map pepa-review has written, the default map first and then newest first, with what it covers and how many themes it found."""
    folder = results_folder()
    if not folder.is_dir():
        return []
    pinned = options.load_store().get(DEFAULT_STORE_KEY, "")
    found = []
    for path in sorted(folder.glob("*_map_*.json"), key=lambda path: path.stat().st_mtime, reverse=True):
        kind = kind_of(path.name)
        if kind is None:
            continue
        try:
            field_map = connections.load_json(path)
        except ValueError:
            continue
        found.append({
            "file": path.name,
            "title": names.name_of("map:" + path.name, field_map["title"]),
            "kind": kind["label"],
            "generated": field_map["generated"],
            "themes": len(field_map["threads"]),
            "papers": field_map["total_works"],
            "default": path.name == pinned,
        })
    found.sort(key=lambda each: not each["default"])
    return found


def load_map(name):
    """One map by its file name, with "file" added, or None when there is no such map."""
    path = results_folder() / Path(name).name
    if kind_of(path.name) is None or not path.is_file():
        return None
    field_map = dict(connections.load_json(path))
    field_map["file"] = path.name
    field_map["title"] = names.name_of("map:" + path.name, field_map["title"])
    return field_map


def gist(text):
    """The start of a theme's discussion, cut at a word near GIST_LENGTH characters."""
    if len(text) <= GIST_LENGTH:
        return text
    return text[:GIST_LENGTH].rsplit(" ", 1)[0] + "…"


def theme_cards(field_map):
    """Each theme of a map as a card: its name, the start of its discussion, and its paper counts."""
    cards = []
    for thread in field_map["threads"]:
        cards.append({
            "id": thread["id"],
            "name": thread["name"],
            "gist": gist(thread.get("discussion", "")),
            "papers": len(thread["bases"]),
            "shared": len(thread["also_bases"]),
            "colour": theme_colour(thread["id"]),
        })
    return cards


def theme_colour(theme_id):
    """Which of the drawing's colours a theme gets: its own number for the largest themes, 0 (grey) for the rest."""
    if theme_id <= COLOURED_THEMES:
        return theme_id
    return 0


def drawing(field_map):
    """A map's papers as dots for the drawing, or None for a map saved without places.

    Returns:
        dict with "points", each a paper's "stem", "name", "x", "y", "size" (0 at the edge of its
        theme to 1 at the middle) and "theme" (0 for a paper in no theme), and "themes", each a
        theme's "id", "name" and "colour".
    """
    places = field_map.get("places")
    if not places:
        return None
    theme_of = {}
    themes = []
    for thread in field_map["threads"]:
        themes.append({"id": thread["id"], "name": thread["name"], "colour": theme_colour(thread["id"])})
        for base in thread["bases"]:
            theme_of[base] = thread["id"]
    points = []
    for stem, place in places.items():
        points.append({
            "stem": stem,
            "name": connections.named(stem)["name"],
            "x": place[0],
            "y": place[1],
            "size": place[2],
            "theme": theme_of.get(stem, 0),
        })
    return {"points": points, "themes": themes}


def named_papers(bases):
    """Papers by their names, sorted by authors."""
    papers = [connections.named(base) for base in bases]
    return sorted(papers, key=lambda paper: paper["authors"].lower())


def neighbours(field_map, thread):
    """The other themes this one shares papers with, most shared first."""
    own = set(thread["bases"] + thread["also_bases"])
    found = []
    for other in field_map["threads"]:
        if other["id"] == thread["id"]:
            continue
        shared = len(own & set(other["bases"] + other["also_bases"]))
        if shared:
            found.append({"id": other["id"], "name": other["name"], "shared": shared})
    return sorted(found, key=lambda other: -other["shared"])


def detail_maps(field_map, thread):
    """The maps that mapped this theme in detail, newest first."""
    wanted_titles = ["Detail map: " + thread["name"], "Thread map: " + thread["name"]]
    found = []
    for each in all_maps():
        if each["title"] not in wanted_titles:
            continue
        detail = load_map(each["file"])
        if detail.get("source") == field_map["map_file"]:
            found.append(each)
    return found


def theme_view(field_map, theme_id):
    """Everything a theme page shows, or None when the map has no theme with this number."""
    for thread in field_map["threads"]:
        if thread["id"] != theme_id:
            continue
        return {
            "id": thread["id"],
            "name": thread["name"],
            "discussion": thread.get("discussion", ""),
            "arguments": thread.get("arguments", []),
            "concepts": thread.get("concepts", []),
            "methods": thread.get("methods", ""),
            "empirical": thread.get("empirical", ""),
            "papers": named_papers(thread["bases"]),
            "shared": named_papers(thread["also_bases"]),
            "neighbours": neighbours(field_map, thread),
            "detail_maps": detail_maps(field_map, thread),
            "can_detail": len(thread["bases"]) + len(thread["also_bases"]) >= DETAIL_SMALLEST,
            "detail_smallest": DETAIL_SMALLEST,
        }
    return None


def parent_map(field_map):
    """The map a detail map was drawn from, as its JSON file name, or "" for a map of its own."""
    source = field_map.get("source") or ""
    if not source:
        return ""
    return Path(source).with_suffix(".json").name


def has_citation_links():
    """True when the citation lookup found at least one paper that cites another, which grouping by citations needs."""
    for facts in connections.citation_facts().values():
        if facts.get("cites"):
            return True
    return False


def default_map():
    """The file name of the map that opens first: the one set as default, else the newest map of everything, else the newest map, else ""."""
    every_map = all_maps()
    for each in every_map:
        if each["default"] or each["kind"] == MAP_KINDS[0]["label"]:
            return each["file"]
    if every_map:
        return every_map[0]["file"]
    return ""


def set_default_map(name, wanted):
    """Make a map the one that opens first, or, when wanted is False, go back to the newest map of everything.

    Raises:
        ValueError: there is no such map.
    """
    if wanted and load_map(name) is None:
        raise ValueError("There is no such map.")
    with paths.WRITE_LOCK:
        store = options.load_store()
        store[DEFAULT_STORE_KEY] = Path(name).name if wanted else ""
        options.save_store(store)
