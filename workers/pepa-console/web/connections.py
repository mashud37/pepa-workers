"""Find what a paper connects to: the papers most like it, its theme on the field map, and its name in parts.
The paper, search and map pages show these.
"""
import json
from pathlib import Path

from web import paths

RELATED_FILE = Path("pepa-review") / "data" / "related.json"
CITATIONS_FILE = Path("pepa-review") / "data" / "citations.json"
MAP_PATTERN = "corpus_map_*.json"
SHOWN_RELATED = 8
# The prefixes the workers put before a paper's name in the files they report.
FILE_PREFIXES = [
    "text_",
    "sum_",
    "para_",
    "quote_",
]

# Files read again only when they change, keyed by path: {"stamp", "data"}.
LOADED = {}


def load_json(path):
    """A JSON file's content, read again only when the file has changed since the last read."""
    stamp = path.stat().st_mtime
    known = LOADED.get(str(path))
    if known is None or known["stamp"] != stamp:
        known = {"stamp": stamp, "data": json.loads(path.read_text(encoding="utf-8"))}
        LOADED[str(path)] = known
    return known["data"]


def citation_facts():
    """Every looked-up paper's facts by stem, or {} before the first citation lookup."""
    path = paths.project_folder() / CITATIONS_FILE
    if not path.exists():
        return {}
    return load_json(path)


def paper_count(number):
    """A number of papers in words: "1 paper", "37 papers"."""
    if number == 1:
        return "1 paper"
    return f"{number:,} papers"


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


def named(stem):
    """A paper's name, the one way every page, log and answer names it, such as "Alaimo & Kallinikos 2017, Objects,
    metrics and practices", with its "authors", "title" and "year" apart.

    The names come from the citation lookup, else from a file name like `Smith et al_A study of things`; a book's chapter,
    named like `Smith_A book_02`, adds ", chapter 2". The workers' paper_names.py follows the same rule.
    """
    book, _, number = stem.rpartition("_")
    chapter = ""
    if number.isdigit() and "_" in book:
        chapter = f", chapter {int(number)}"
    facts = citation_facts()
    found = facts.get(stem)
    if not found and chapter:
        found = facts.get(book)
    if found and found.get("authors") and found.get("title"):
        authors = author_words(found["authors"])
        year = found.get("year")
        short_title = found["title"].partition(":")[0].strip()
        lead = f"{authors} {year}" if year else authors
        return {"stem": stem, "authors": authors, "title": found["title"] + chapter, "year": year, "name": f"{lead}, {short_title}{chapter}"}
    authors, _, title = stem.partition("_")
    if not title:
        return {"stem": stem, "authors": "", "title": stem, "year": None, "name": stem}
    if chapter:
        title = title.rpartition("_")[0]
    return {"stem": stem, "authors": authors, "title": title + chapter, "year": None, "name": f"{authors}, {title}{chapter}"}


def name_of_file(file_name):
    """The paper name behind a file a worker reports, such as `text_Smith_A study.md` or `Smith_A study.pdf`."""
    stem = file_name.removesuffix(".md").removesuffix(".pdf")
    for prefix in FILE_PREFIXES:
        if stem.startswith(prefix):
            stem = stem[len(prefix):]
            break
    return named(stem)["name"]


def related_papers(stem):
    """The papers most like this one, closest first, or None when the review index has not been built."""
    path = paths.project_folder() / RELATED_FILE
    if not path.exists():
        return None
    papers = []
    for other, score in load_json(path).get(stem, [])[:SHOWN_RELATED]:
        paper = named(other)
        paper["score"] = score
        papers.append(paper)
    return papers


def latest_map():
    """The newest field map pepa-review wrote, or None when there is none yet."""
    folder = paths.chosen("pepa-review", "results")
    maps = sorted(folder.glob(MAP_PATTERN)) if folder.is_dir() else []
    if not maps:
        return None
    return load_json(maps[-1])


def themes_of(stem):
    """The map's themes this paper belongs to: its own theme first, then those it is also close to."""
    field_map = latest_map()
    if field_map is None:
        return []
    found = []
    for thread in field_map["threads"]:
        if stem in thread["bases"]:
            found.insert(0, {"id": thread["id"], "name": thread["name"], "main": True})
        elif stem in thread["also_bases"]:
            found.append({"id": thread["id"], "name": thread["name"], "main": False})
    return found
