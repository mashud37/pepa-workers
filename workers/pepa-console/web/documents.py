"""Show any file an app reads or writes inside the console: markdown rendered, text as text, a PDF in place.
The viewer, file browser and guide pages use it.
"""
import json
import math
import os
from datetime import datetime
from pathlib import Path

import markdown

from web import paths

GUIDES_FOLDER = Path(__file__).resolve().parent.parent / "guides"
GUIDE_ORDER = [
    "index",
    "models",
    "pepa-prep",
    "pepa-sum",
    "pepa-read",
    "pepa-review",
    "pepa-plan",
]

MARKDOWN_EXTENSIONS = [
    "tables",
    "fenced_code",
    "sane_lists",
]

KIND_BY_SUFFIX = {
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "text",
    ".log": "text",
    ".yaml": "text",
    ".yml": "text",
    ".csv": "text",
    ".tsv": "text",
    ".json": "json",
    ".jsonl": "text",
    ".pdf": "pdf",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".gif": "image",
    ".html": "page",
    ".docx": "docx",
}

# Every document one paper can have, where it sits, and the file name built from the paper's stem.
PAPER_DOCUMENTS = [
    {"label": "Summary", "app": "pepa-sum", "slot": "results", "pattern": "sum_{stem}.md"},
    {"label": "Paragraph by paragraph", "app": "pepa-sum", "slot": "results", "pattern": "para_{stem}.md"},
    {"label": "Quotes", "app": "pepa-sum", "slot": "results", "pattern": "quote_{stem}.md"},
    {"label": "Full text", "app": "pepa-prep", "slot": "results", "pattern": "text/text_{stem}.md"},
    {"label": "PDF", "app": "pepa-prep", "slot": "sources", "pattern": "{stem}.pdf"},
]

PAPER_PREFIXES = [
    "text_",
    "sum_",
    "para_",
    "quote_",
]

TEXT_LIMIT = 2_000_000
PAGE_SIZE = 100
TIME_FORMAT = "%d %b %Y, %H:%M"


# ---- Rendering ----

def render_markdown(text):
    """Markdown as HTML. Every `<` is escaped first, so a file can never put its own HTML or script on the page.

    The workers indent nested lists by two spaces, so two spaces mark one level here too.
    """
    safe = space_lists(text.replace("<", "&lt;"))
    return markdown.markdown(safe, extensions=MARKDOWN_EXTENSIONS, tab_length=2)


def inline_markdown(text):
    """One short Markdown passage as HTML without its wrapping paragraph, for a sentence shown inside the page's own markup."""
    html = render_markdown(text)
    if html.startswith("<p>") and html.endswith("</p>") and html.count("<p>") == 1:
        html = html[len("<p>"):-len("</p>")]
    return html


def starts_list(line):
    """Whether a line opens a list item at the left margin: a dash, a star, or a number and a full stop."""
    if line.startswith("- ") or line.startswith("* "):
        return True
    number, dot, _ = line.partition(". ")
    return dot != "" and number.isdigit()


def space_lists(text):
    """Text with a blank line before each list that follows a line of plain text, since Markdown needs one there."""
    lines = []
    in_code = False
    previous = ""
    for line in text.splitlines():
        if line.startswith("```"):
            in_code = not in_code
        plain_before = previous.strip() != "" and not previous.startswith(" ") and not starts_list(previous)
        if not in_code and starts_list(line) and plain_before:
            lines.append("")
        lines.append(line)
        previous = line
    return "\n".join(lines)


def docx_text(path):
    """The paragraphs of a Word file as plain text, one per line."""
    import docx
    document = docx.Document(str(path))
    return "\n\n".join(paragraph.text for paragraph in document.paragraphs)


def size_text(size):
    """A file size as people read it: bytes, KB or MB."""
    if size < 1024:
        return f"{size} bytes"
    if size < 1024 * 1024:
        return f"{math.ceil(size / 1024)} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def document_view(path):
    """Everything the viewer shows for one file: its kind, and its content when it is shown as text.

    Returns:
        dict with "kind", "name", "size", "modified", and "html" or "text" for the kinds shown inline.
    """
    stat = path.stat()
    kind = KIND_BY_SUFFIX.get(path.suffix.lower(), "other")
    view = {
        "kind": kind,
        "name": path.name,
        "title": paper_stem(path.name).replace("_", " "),
        "size": size_text(stat.st_size),
        "modified": datetime.fromtimestamp(stat.st_mtime).strftime(TIME_FORMAT),
        "html": "",
        "text": "",
        "cut": False,
    }
    if kind in ["markdown", "text", "json"] and stat.st_size > TEXT_LIMIT:
        view["cut"] = True
    if kind == "markdown":
        text = path.read_text(encoding="utf-8", errors="replace")[:TEXT_LIMIT]
        first_line, _, rest = text.partition("\n")
        if first_line.startswith("text_") and first_line.endswith(".md"):
            text = rest
        view["html"] = render_markdown(text)
    elif kind == "text":
        view["text"] = path.read_text(encoding="utf-8", errors="replace")[:TEXT_LIMIT]
    elif kind == "json":
        view["text"] = json_text(path)
    elif kind == "docx":
        view["text"] = docx_text(path)
    return view


def json_text(path):
    """A JSON file laid out with indents, or as it is when it does not parse."""
    raw = path.read_text(encoding="utf-8", errors="replace")[:TEXT_LIMIT]
    try:
        return json.dumps(json.loads(raw), indent=2, ensure_ascii=False)
    except ValueError:
        return raw


# ---- One paper's documents ----

def paper_stem(file_name):
    """The paper a file belongs to, from its name: `sum_Smith_2020.md` belongs to `Smith_2020`."""
    stem = Path(file_name).stem
    for prefix in PAPER_PREFIXES:
        if stem.startswith(prefix):
            return stem[len(prefix):]
    return stem


def related_documents(file_name):
    """Every document of the same paper that exists, in reading order, as links the viewer shows as tabs."""
    stem = paper_stem(file_name)
    found = []
    for document in PAPER_DOCUMENTS:
        folder = paths.chosen(document["app"], document["slot"])
        relative = document["pattern"].format(stem=stem)
        if (folder / relative).is_file():
            found.append({
                "label": document["label"],
                "app": document["app"],
                "slot": document["slot"],
                "relative": relative,
            })
    return found


def paper_view(stem, wanted):
    """Everything the paper page shows: the paper's documents as tabs, the chosen one, and a book's chapters.

    Args:
        wanted: the label of the tab asked for; the first tab when it is empty or missing.

    Returns:
        dict with "stem", "tabs", "chosen", "document", "chapters" and "book", the stem of the book a
        chapter belongs to; None when the paper has no documents and no chapters.
    """
    tabs = related_documents(f"{stem}.md")
    chapters = []
    for name in paths.prepared_names(stem):
        chapter = paper_stem(name)
        if chapter != stem:
            chapters.append(chapter)
    if not tabs and not chapters:
        return None
    chosen = tabs[0] if tabs else None
    for tab in tabs:
        if tab["label"] == wanted:
            chosen = tab
    document = None
    if chosen:
        document = document_view(paths.chosen(chosen["app"], chosen["slot"]) / chosen["relative"])
    return {"stem": stem, "tabs": tabs, "chosen": chosen, "document": document, "chapters": chapters, "book": book_of(stem)}


def book_of(stem):
    """The book a chapter belongs to, or an empty string when the stem is not a book's chapter."""
    book, _, number = stem.rpartition("_")
    if not book or not number.isdigit():
        return ""
    chapters = [paper_stem(name) for name in paths.prepared_names(book)]
    if stem not in chapters:
        return ""
    return book


# ---- Browsing a folder ----

def visible_entries(here, wanted):
    """The files and folders directly in a folder whose names contain the wanted text, hidden ones left out."""
    if not here.is_dir():
        return []
    found = []
    with os.scandir(here) as entries:
        for entry in entries:
            if not entry.name.startswith(".") and wanted.lower() in entry.name.lower():
                found.append(entry)
    return found


def folder_listing(folder, inside, wanted, page):
    """One page of a folder's files and sub-folders, newest first, filtered by a piece of the name.

    Args:
        inside: the sub-folder being shown, relative to the folder; empty for the folder itself.
        wanted: only names containing this text, ignoring case; empty shows everything.
        page: which page of PAGE_SIZE entries, counting from 1.

    Returns:
        dict with "rows", "total", "page", "pages", and "parent", the sub-folder one level up.
    """
    rows = []
    for entry in visible_entries(folder / inside, wanted):
        stat = entry.stat()
        rows.append({
            "name": entry.name,
            "relative": str(Path(inside) / entry.name) if inside else entry.name,
            "is_folder": entry.is_dir(),
            "modified": stat.st_mtime,
            "when": datetime.fromtimestamp(stat.st_mtime).strftime(TIME_FORMAT),
            "size": "" if entry.is_dir() else size_text(stat.st_size),
        })
    rows.sort(key=lambda row: row["modified"], reverse=True)
    rows.sort(key=lambda row: not row["is_folder"])
    pages = max(1, math.ceil(len(rows) / PAGE_SIZE))
    page = min(max(page, 1), pages)
    start = (page - 1) * PAGE_SIZE
    parent = str(Path(inside).parent) if inside else None
    if parent == ".":
        parent = ""
    return {
        "rows": rows[start:start + PAGE_SIZE],
        "total": len(rows),
        "page": page,
        "pages": pages,
        "parent": parent,
    }


# ---- Guides ----

def guide_names():
    """The guide pages that exist, by file name without its ending, in the order the work flows."""
    names = sorted(path.stem for path in GUIDES_FOLDER.glob("*.md"))
    names.sort(key=guide_position)
    return names


def guide_position(name):
    """Where a guide sits in the side list: its place in GUIDE_ORDER, or after all of those."""
    if name in GUIDE_ORDER:
        return GUIDE_ORDER.index(name)
    return len(GUIDE_ORDER)


def guide_list():
    """Every guide page as its name and its own first heading, in the order the side list shows them."""
    entries = []
    for name in guide_names():
        entries.append({"name": name, "title": guide_page(name)["title"]})
    return entries


def guide_page(name):
    """One guide rendered as HTML with its first heading as the title, or None when there is no such guide."""
    path = GUIDES_FOLDER / f"{name}.md"
    if name not in guide_names():
        return None
    text = path.read_text(encoding="utf-8")
    title = name
    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
            break
    return {"name": name, "title": title, "html": render_markdown(text)}
