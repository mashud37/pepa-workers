"""Search the library by words through pepa-read, and by meaning through pepa-review's index.
The Search page shows the results.
"""
import json
import math
from datetime import datetime
from pathlib import Path

from werkzeug.utils import secure_filename

from web import connections, documents, estimates, jobs, lists, options, paths

SEARCH_PAGE_SIZE = 20
NOT_SUMMARISED_NOTE = "Not summarised yet: found in its full text"
# Advanced search: each box looks in one part of a brief, by the name pepa-read gives that part.
SEARCH_FIELDS = [
    {"name": "title", "label": "Title"},
    {"name": "context", "label": "Question and context"},
    {"name": "empirical", "label": "Empirical context"},
    {"name": "lit", "label": "Literature drawn on"},
    {"name": "methods", "label": "Methods"},
    {"name": "arguments", "label": "Arguments"},
    {"name": "conclusions", "label": "Key conclusions"},
    {"name": "discussion", "label": "Discussion items"},
]
# The user's own texts, kept in the project so every worker that takes a text can be handed one.
TEXTS_FOLDER = Path("pepa-console") / "texts"
TEXT_SUFFIXES = [
    ".md",
    ".txt",
    ".docx",
]
PASTED_NAME = "Pasted %Y-%m-%d %H%M%S"
PASTED_NAME_WORDS = 8
FIND_PATTERN = "similar_*.json"
# What a search by meaning compares, kept apart from the user's own texts so the Ask page's forms do not list it.
SEARCHES_FOLDER = Path("pepa-console") / "searches"
BRIEF_PATTERN = "sum_{stem}.md"
# A search runs straight away unless its price is unknown or above the "Ask before spending" setting, usually this.
ASK_ABOVE_DOLLARS = 10


def snippet_parts(snippet):
    """A search snippet as plain and matched pieces; pepa-read wraps each matched word in square brackets."""
    snippet = snippet.replace("**", "").replace("*", "")
    pieces = snippet.split("[")
    parts = [{"text": pieces[0], "matched": False}]
    for piece in pieces[1:]:
        matched, _, plain = piece.partition("]")
        parts.append({"text": matched, "matched": True})
        parts.append({"text": plain, "matched": False})
    return parts


def wanted_search(form):
    """What a search asks for, from the page's address: the plain words, the author, and each brief part's words."""
    wanted = {"q": form.get("q", "").strip(), "author": form.get("author", "").strip(), "within": form.get("within", "")}
    for field in SEARCH_FIELDS:
        wanted[field["name"]] = form.get(field["name"], "").strip()
    return wanted


def list_flags(name):
    """The flags that limit a search to the papers of one list; none for the whole library, which an empty name means."""
    if not name:
        return []
    return ["--papers", str(lists.list_path(name))]


def field_terms(name, text):
    """A box's words as pepa-read's `part:word` terms.

    Anything but a letter or digit splits words, as the index does; a lone letter left over, such as
    the s of "Hall's", is dropped, since it would ask for an s of its own.
    """
    spaced = ""
    for character in text:
        spaced += character if character.isalnum() else " "
    terms = []
    for word in spaced.split():
        if len(word) > 1:
            terms.append(f"{name}:{word}")
    return " ".join(terms)


def search(wanted, page):
    """One page of pepa-read's results for what `wanted_search` read.

    Returns:
        dict with "results", "total", "page" and "pages", and "failed", True when pepa-read gave no
        answer, as it does for a query it cannot read or when there is no search index yet, with
        "why" in plain words.
    """
    query = wanted["q"]
    for field in SEARCH_FIELDS:
        query = query + " " + field_terms(field["name"], wanted[field["name"]])
    offset = (page - 1) * SEARCH_PAGE_SIZE
    flags = ["--json", "--limit", str(SEARCH_PAGE_SIZE), "--offset", str(offset)]
    if wanted["author"]:
        flags = flags + ["--author", wanted["author"].replace('"', "")]
    flags = flags + list_flags(wanted["within"]) + ["--", query.strip()]
    reply = jobs.json_reply("pepa-read", "search", flags)
    if "no_reply" in reply:
        return {"results": [], "total": 0, "page": page, "pages": 0, "failed": True, "why": reply["no_reply"]}
    results = []
    for found in reply["results"]:
        stem = documents.paper_stem(found["text_path"] or found["sum_path"])
        note = ""
        if not found["has_sum"]:
            note = NOT_SUMMARISED_NOTE
        results.append({
            "stem": stem,
            "name": connections.named(stem)["name"],
            "note": note,
            "parts": snippet_parts(found["snippet"]),
        })
    return {
        "results": results,
        "total": reply["total"],
        "page": page,
        "pages": math.ceil(reply["total"] / SEARCH_PAGE_SIZE),
        "failed": False,
    }


# ---- The user's texts, and what a search by meaning compares ----

def texts_folder():
    """Where the user's own texts are kept, made on first use."""
    folder = paths.project_folder() / TEXTS_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def first_words(text):
    """The first words of a text, keeping only letters, digits, hyphens and apostrophes, for a file name; "" when it has none."""
    words = []
    for word in text.split():
        cleaned = "".join(letter for letter in word if letter.isalnum() or letter in "-'")
        if cleaned:
            words.append(cleaned)
        if len(words) == PASTED_NAME_WORDS:
            break
    return " ".join(words)


def pasted_name(text):
    """A new file name for pasted text, from its first words, or from the time when it has none."""
    stem = first_words(text)
    if not stem:
        return datetime.now().strftime(PASTED_NAME) + ".md"
    return free_name(stem, ".md")


def free_name(stem, suffix):
    """A file name no kept text has yet: the stem and suffix, numbered from 2 when that name is taken."""
    name = stem + suffix
    number = 2
    while (texts_folder() / name).exists():
        name = f"{stem} {number}{suffix}"
        number += 1
    return name


def kept_once(path):
    """The name a just-saved text is kept under: an earlier kept text with exactly the same content, the new copy
    then removed, else its own. The same text sent twice is one file, so its second run is seen as the same run."""
    content = path.read_bytes()
    for other in sorted(path.parent.iterdir()):
        if other != path and other.is_file() and other.read_bytes() == content:
            path.unlink()
            return other.name
    return path.name


def save_text(upload, pasted):
    """Keep an uploaded file or pasted text as markdown among the user's texts, and return its file name.

    Raises:
        ValueError: neither a file nor any text, or a file of a kind that holds no plain text.
    """
    folder = texts_folder()
    if upload is not None and upload.filename:
        name = secure_filename(upload.filename)
        suffix = Path(name).suffix.lower()
        if suffix not in TEXT_SUFFIXES:
            raise ValueError("Choose a .md, .txt or .docx file.")
        name = free_name(Path(name).stem, suffix)
        upload.save(folder / name)
        if suffix != ".docx":
            return kept_once(folder / name)
        text = documents.docx_text(folder / name)
        (folder / name).unlink()
        name = free_name(Path(name).stem, ".md")
    elif pasted.strip():
        text = pasted
        name = pasted_name(pasted)
    else:
        raise ValueError("Paste a text or choose a file first.")
    (folder / name).write_text(text, encoding="utf-8")
    return kept_once(folder / name)


def saved_text(name):
    """The path of one of the user's texts by its file name, or None when there is no such text."""
    path = texts_folder() / Path(name).name
    if not name or not path.is_file():
        return None
    return path


def search_file(title, text):
    """Write the text a search by meaning compares into the searches folder, named after `title`, and return its path."""
    folder = paths.project_folder() / SEARCHES_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ((first_words(title) or "search") + ".md")
    path.write_text(text, encoding="utf-8")
    return path


def briefs_text(stems):
    """The briefs of the papers named, joined into one text; a book's PDF name stands for its chapters.

    Returns:
        dict with "text", and "stems", the papers whose brief was found.
    """
    folder = paths.chosen("pepa-sum", "results")
    pdf_names = [f"{stem}.pdf" for stem in stems]
    found = []
    briefs = []
    for paper in lists.stems_of_pdfs(pdf_names):
        path = folder / BRIEF_PATTERN.format(stem=paper)
        if path.is_file():
            found.append(paper)
            briefs.append(path.read_text(encoding="utf-8", errors="replace"))
    return {"text": "\n\n".join(briefs), "stems": found}


# ---- Papers closest to a text ----

def document_estimate(path):
    """The embedding a text needs, worded, or {"no_reply": why} when pepa-review could not say."""
    reply = jobs.json_reply("pepa-review", "similar", ["--input", str(path), "--estimate"])
    if "no_reply" in reply:
        return reply
    words = estimates.cost_words(reply)
    total = reply.get("pieces_total", reply["pieces"])
    if total > reply["pieces"]:
        words += f" A long text: {reply['pieces']} of its {total} pieces, spread from start to end, are compared."
    return {"pieces": reply["pieces"], "words": words, "dollars": reply.get("dollars"), "approve": estimates.approve_value(reply.get("dollars"))}


def asks_first(estimate):
    """Whether a search shows its cost before it runs: when its price is not known or is above the "Ask before spending" setting."""
    if "no_reply" in estimate or estimate["dollars"] is None:
        return True
    chosen = options.load_store().get("pepa-review", {}).get("PEPAREVIEW_ASK_ABOVE_DOLLARS") or ASK_ABOVE_DOLLARS
    return estimate["dollars"] > float(chosen)


def named_with_closeness(found):
    """A paper pepa-review found close to a text, named, with how close it is as its note."""
    paper = connections.named(found["base"])
    paper["note"] = f"Closeness {found['score']:.2f}"
    return paper


def closest_papers(path, count, left_out, within="", approve=""):
    """Have pepa-review find the papers closest to a text, leaving out the papers in `left_out`, among one list's papers when `within` names one.

    With `approve`, the value of --approve-cost, the search spends up to that cost without asking.

    Returns:
        dict with "papers", closest first, and "saved", the file pepa-review kept the run in; or {"no_reply": why}
        when it gave no answer.
    """
    flags = ["--input", str(path), "--json", "--count", str(count + len(left_out))] + list_flags(within)
    if approve:
        flags = flags + ["--approve-cost", approve]
    reply = jobs.json_reply("pepa-review", "similar", flags)
    if "no_reply" in reply:
        why = reply["no_reply"].removeprefix("pepa-review: ")
        error_name, _, rest = why.partition(": ")
        if error_name.endswith("Error") and rest:
            why = rest
        return {"no_reply": why}
    papers = []
    for found in reply["results"]:
        if found["base"] not in left_out:
            papers.append(named_with_closeness(found))
    return {"papers": papers[:count], "saved": reply["saved"]}


def finds_folder():
    """Where pepa-review keeps every run that found the papers closest to a text."""
    return paths.chosen("pepa-review", "results")


def earlier_finds():
    """Every kept run that found the papers closest to one of the user's texts, newest first, with the text it was for and when it ran.

    Searches by meaning and Find similar compare texts kept elsewhere, so they are not listed.
    """
    kept = sorted(finds_folder().glob(FIND_PATTERN), key=lambda path: path.stat().st_mtime, reverse=True)
    finds = []
    for path in kept:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if not (texts_folder() / Path(record["input"]).name).is_file():
            continue
        finds.append({
            "file": path.name,
            "input": record["input"],
            "when": record["when"].replace("T", " ")[:16],
            "count": len(record["results"]),
        })
    return finds


def kept_find(name):
    """One kept run's papers, named, closest first, or None when there is no such run."""
    path = finds_folder() / Path(name).name
    if not path.match(FIND_PATTERN) or not path.is_file():
        return None
    record = json.loads(path.read_text(encoding="utf-8"))
    papers = []
    for found in record["results"]:
        papers.append(named_with_closeness(found))
    return {
        "file": path.name,
        "input": record["input"],
        "when": record["when"].replace("T", " ")[:16],
        "papers": papers,
    }

