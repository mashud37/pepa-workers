"""Name a paper by authors, year and short title, as in "Alaimo & Kallinikos 2017, Objects, metrics and practices".
Log lines and answers name papers this way.
"""
import json

from extract import config

CITATIONS_FILE = config.DATA_ROOT.parent / "pepa-review" / "data" / "citations.json"
LOADED = {}


def citation_facts():
    """Every looked-up paper's facts by stem, read again only when the file has changed, or {} before the first lookup."""
    if not CITATIONS_FILE.exists():
        return {}
    stamp = CITATIONS_FILE.stat().st_mtime
    if LOADED.get("stamp") != stamp:
        try:
            LOADED["facts"] = json.loads(CITATIONS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return LOADED.get("facts", {})
        LOADED["stamp"] = stamp
    return LOADED["facts"]


def author_words(authors):
    """Authors by surname: "Smith", "Alaimo & Kallinikos", or "Smith et al." for three or more."""
    surnames = []
    for author in authors:
        surnames.append(author.split()[-1] if author.split() else author)
    if len(surnames) == 1:
        return surnames[0]
    if len(surnames) == 2:
        return f"{surnames[0]} & {surnames[1]}"
    return f"{surnames[0]} et al."


def paper_name(stem):
    """A paper's name from its looked-up facts, else from its file name split at the first underscore; never cut short."""
    book, _, number = stem.rpartition("_")
    chapter = ""
    if number.isdigit() and "_" in book:
        chapter = f", chapter {int(number)}"
    facts = citation_facts()
    found = facts.get(stem)
    if not found and chapter:
        found = facts.get(book)
    if found and found.get("authors") and found.get("title"):
        name = author_words(found["authors"])
        if found.get("year"):
            name += f" {found['year']}"
        short_title = found["title"].partition(":")[0].strip()
        return f"{name}, {short_title}{chapter}"
    authors, _, title = stem.partition("_")
    if not title:
        return stem
    if chapter:
        title = title.rpartition("_")[0]
    return f"{authors}, {title}{chapter}"
