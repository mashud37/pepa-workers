"""List the library's PDFs with page counts and progress, keep the chapter starts a user marks, and draw pages as images.
The Library and Chapters pages show these.
"""
import io
import json
import math
import os
import threading
from pathlib import Path

import pypdfium2 as pdfium

from web import batches, citations, connections, folders, lists, options, paths
from web.settings import SETTINGS

PAGE_COUNTS_FILE_NAME = "page-counts.json"
# Page image widths in pixels: the Chapters page's tiles, its bigger tiles, and the enlarged page.
PAGE_WIDTHS = {
    "": 200,
    "medium": 500,
    "large": 1000,
}
JPEG_QUALITY = 75
PAGE_SIZE = 100
SAVE_COUNTS_EVERY = 200

# Choices for the Length filter. A book has more pages than pepa-prep's book setting.
LENGTHS = {
    "": "Any length",
    "books": "Books",
    "shorter": "Shorter than books",
}
STATUSES = {
    "": "Any status",
    "unprepared": "Not prepared",
    "prepared": "Prepared",
    "unsummarised": "Prepared, not summarised",
    "summarised": "Summarised",
    "skipped": "Skipped in a stage",
    "no-citation": "Citation not found",
}
FILTER_NAMES = [
    "q",
    "status",
    "length",
    "list",
    "venue",
    "from",
    "to",
]
VENUES_SHOWN = 40
YEAR_BARS = 40
AUTHORS_NAMED = 3
BOOK_PAGES = 100

# What a left-out page is, as the Chapters page offers it; every kind is left out alike, and
# pepa-prep reads pages marked "contents" as the book's printed table of contents.
LEAVE_OUT_KINDS = {
    "": "Not needed",
    "front": "Front matter",
    "acknowledgements": "Acknowledgements",
    "contents": "Contents",
    "notes": "Notes",
    "bibliography": "Bibliography",
    "index": "Index",
}

# The columns the Library sorts by; a leading "-" in the request turns the order round.
SORT_COLUMNS = [
    "title",
    "authors",
    "year",
    "cited_by",
    "pages",
    "prepared",
    "summarised",
]

# PDFium allows one call at a time in a process, and the console answers requests on several threads.
LOCK = threading.Lock()

# Whether page counting is running in the background, so a second visit does not start another.
COUNTING = {"running": False}


# ---- Page counts ----

def count_pages(path):
    """How many pages a PDF has, or 0 when it cannot be opened."""
    with LOCK:
        try:
            document = pdfium.PdfDocument(str(path))
        except pdfium.PdfiumError:
            return 0
        count = len(document)
        document.close()
    return count


def counts_file():
    return SETTINGS["keys_file"].parent / PAGE_COUNTS_FILE_NAME


def load_counts():
    """Every page count kept so far, as {relative name: {"stamp", "pages"}}."""
    if not counts_file().exists():
        return {}
    return json.loads(counts_file().read_text(encoding="utf-8"))


def count_in_background(folder, names):
    """Start counting the pages of PDFs that are new or changed, unless a count is already running."""
    with LOCK:
        if COUNTING["running"]:
            return
        COUNTING["running"] = True
    threading.Thread(target=count_missing, args=(folder, names), daemon=True).start()


def count_missing(folder, names):
    """Count the pages of every PDF not counted since it last changed, saving as it goes."""
    known = load_counts()
    counted = 0
    try:
        for name in names:
            path = folder / name
            if not path.is_file():
                continue
            details = path.stat()
            stamp = f"{details.st_size}:{details.st_mtime}"
            if known.get(name, {}).get("stamp") == stamp:
                continue
            known[name] = {"stamp": stamp, "pages": count_pages(path)}
            counted += 1
            if counted % SAVE_COUNTS_EVERY == 0:
                paths.write_json(counts_file(), known)
        if counted:
            paths.write_json(counts_file(), known)
    finally:
        COUNTING["running"] = False


# ---- The library ----

def progress_by_stem(stems):
    """How many text files pepa-prep wrote for each PDF and how many of those pepa-sum summarised,
    from one look at each output folder."""
    progress = {}
    for stem in stems:
        progress[stem] = {"prepared": 0, "summarised": 0}
    text_folder = paths.chosen("pepa-prep", "results") / "text"
    summary_folder = paths.chosen("pepa-sum", "results")
    summaries = set()
    if summary_folder.is_dir():
        summaries = set(os.listdir(summary_folder))
    if not text_folder.is_dir():
        return progress
    for name in os.listdir(text_folder):
        if not (name.startswith("text_") and name.endswith(".md")):
            continue
        core = name[len("text_"):-len(".md")]
        head, _, tail = core.rpartition("_")
        stem = core
        if core not in progress and head in progress and tail.isdigit():
            stem = head
        if stem not in progress:
            continue
        progress[stem]["prepared"] += 1
        if f"sum_{core}.md" in summaries:
            progress[stem]["summarised"] += 1
    return progress


def book_pages():
    """The page count above which pepa-prep treats a PDF as a book: its setting here, else its default."""
    chosen = os.environ.get("PEPAPREP_BOOK_PAGES") or options.load_store().get("pepa-prep", {}).get("PEPAPREP_BOOK_PAGES")
    if chosen and chosen.isdigit():
        return int(chosen)
    return BOOK_PAGES


def fits_length(pages, length, threshold):
    """Whether a PDF passes the length filter; one whose pages are not counted yet passes only "Any length"."""
    if not length:
        return True
    if pages is None:
        return False
    if length == "books":
        return pages > threshold
    return pages <= threshold


def read_filters(args):
    """The Library's filters from a request's query, each checked, with an empty string for one not set."""
    filters = {}
    for name in FILTER_NAMES:
        filters[name] = args.get(name, "").strip()
    if filters["status"] not in STATUSES:
        filters["status"] = ""
    if filters["length"] not in LENGTHS:
        filters["length"] = ""
    for name in ("from", "to"):
        if not filters[name].isdigit():
            filters[name] = ""
    return filters


def filter_words(filters):
    """The filters that are set, in words, for the line that says why nothing matches."""
    words = []
    if filters["q"]:
        words.append(f"“{filters['q']}”")
    if filters["status"]:
        words.append(STATUSES[filters["status"]])
    if filters["length"]:
        words.append(LENGTHS[filters["length"]])
    if filters["list"]:
        words.append(f"in the list {filters['list']}")
    if filters["venue"]:
        words.append(filters["venue"])
    if filters["from"] or filters["to"]:
        words.append(f"years {filters['from'] or 'any'} to {filters['to'] or 'any'}")
    return words


def author_line(authors):
    """Looked-up authors as one line: up to three by name, more as the first and "et al."."""
    if len(authors) > AUTHORS_NAMED:
        return f"{authors[0]} et al."
    if len(authors) > 1:
        return ", ".join(authors[:-1]) + " and " + authors[-1]
    return "".join(authors)


def library_context():
    """What every item's row is built from, each read once: progress, skips, batches, lists and citations."""
    library = folders.library_names()
    present = library["present"]
    removed = paths.load_removed()
    names = library["names"]
    count_in_background(paths.chosen("pepa-prep", "sources"), present)
    return {
        "names": names,
        "present": set(present),
        "removed": removed,
        "counts": load_counts(),
        "progress": progress_by_stem([Path(name).stem for name in names]),
        "excluded": paths.load_excluded(),
        "waiting": batches.waiting_stems(),
        "facts": citations.facts_by_work(),
        "not_found": citations.looked_up_works()["missing"],
        "lists": lists.lists_by_work(),
        "threshold": book_pages(),
    }


def library_item(name, context):
    """One PDF's row: its pages, progress and skips, the lists it is in, and its title, authors, year and venue.

    Title and authors come from the citation lookup, else from a file name like `Smith_A study of things`.
    """
    leaf = Path(name).name
    stem = Path(name).stem
    pages = context["counts"].get(name, {}).get("pages")
    if name not in context["present"]:
        pages = context["removed"].get(name, {}).get("pages")
    facts = context["facts"].get(stem, {})
    named = connections.named(stem)
    cite = ""
    if facts:
        cite = "found"
    elif stem in context["not_found"]:
        cite = "missing"
    waiting = context["waiting"]
    return {
        "name": leaf,
        "stem": stem,
        "relative": name,
        "pages": pages,
        "book": pages is not None and pages > context["threshold"],
        "prepared": context["progress"][stem]["prepared"],
        "summarised": context["progress"][stem]["summarised"],
        "skip_prep": leaf in context["excluded"]["pepa-prep"],
        "skip_sum": leaf in context["excluded"]["pepa-sum"],
        "skip_cite": leaf in context["excluded"]["pepa-review"],
        "in_batch": batches.provider_for(stem, waiting),
        "removed": name not in context["present"],
        "title": facts.get("title") or named["title"],
        "authors": author_line(facts.get("authors") or []) or named["authors"],
        "year": facts.get("year"),
        "cited_by": facts.get("cited_by_count"),
        "venue": facts.get("venue") or "",
        "cite": cite,
        "lists": context["lists"].get(stem, []),
    }


def library_items():
    """Every PDF in the Library, prepared or waiting, as its row.

    Returns:
        dict with "items"; "threshold", the pages above which an item is a book; and "uncounted",
        how many PDFs have no page count yet.
    """
    context = library_context()
    items = [library_item(name, context) for name in context["names"]]
    uncounted = [name for name in context["present"] if name not in context["counts"]]
    return {"items": items, "threshold": context["threshold"], "uncounted": len(uncounted)}


def has_status(item, status):
    """Whether an item is where a Status choice names; the empty choice takes every item."""
    if status == "unprepared":
        return item["prepared"] == 0
    if status == "prepared":
        return item["prepared"] > 0
    if status == "unsummarised":
        return item["prepared"] > 0 and item["summarised"] < item["prepared"]
    if status == "summarised":
        return item["prepared"] > 0 and item["summarised"] == item["prepared"]
    if status == "skipped":
        return item["skip_prep"] or item["skip_sum"] or item["skip_cite"]
    if status == "no-citation":
        return item["cite"] == "missing"
    return True


def in_years(year, filters):
    """Whether a year falls within the From and To filters; an item without a year passes only when neither is set."""
    if not filters["from"] and not filters["to"]:
        return True
    if year is None:
        return False
    if filters["from"] and year < int(filters["from"]):
        return False
    if filters["to"] and year > int(filters["to"]):
        return False
    return True


def fits_filters(item, filters, threshold):
    """Whether one item passes every filter set on the Library."""
    searched = f"{item['name']} {item['title']} {item['authors']}".lower()
    if filters["q"].lower() not in searched:
        return False
    if not has_status(item, filters["status"]):
        return False
    if not fits_length(item["pages"], filters["length"], threshold):
        return False
    if filters["list"] and filters["list"] not in item["lists"]:
        return False
    if filters["venue"] and item["venue"] != filters["venue"]:
        return False
    return in_years(item["year"], filters)


def matching_items(filters):
    """The Library's items that pass the filters, in name order."""
    found = library_items()
    return [item for item in found["items"] if fits_filters(item, filters, found["threshold"])]


def facet_counts(items, threshold):
    """How many items each filter choice would show across the whole Library, for the menus' counts."""
    counts = {"status": {}, "length": {}, "list": {}, "venue": {}, "year": {}}
    for item in items:
        for status in STATUSES:
            if status and has_status(item, status):
                counts["status"][status] = counts["status"].get(status, 0) + 1
        for length in LENGTHS:
            if length and fits_length(item["pages"], length, threshold):
                counts["length"][length] = counts["length"].get(length, 0) + 1
        for name in item["lists"]:
            counts["list"][name] = counts["list"].get(name, 0) + 1
        if item["venue"]:
            counts["venue"][item["venue"]] = counts["venue"].get(item["venue"], 0) + 1
        if item["year"]:
            counts["year"][item["year"]] = counts["year"].get(item["year"], 0) + 1
    return counts


def year_bars(years):
    """The Year histogram's bars: one per year, or per span of years when the Library covers more than YEAR_BARS."""
    if not years:
        return []
    first = min(years)
    last = max(years)
    width = math.ceil((last - first + 1) / YEAR_BARS)
    bars = []
    for start in range(first, last + 1, width):
        end = min(start + width - 1, last)
        count = 0
        for year in range(start, end + 1):
            count += years.get(year, 0)
        bars.append({"from": start, "to": end, "count": count})
    tallest = max([bar["count"] for bar in bars])
    for bar in bars:
        bar["height"] = round(100 * bar["count"] / tallest)
    return bars


def menu_choices(words_by_value, counts):
    """One filter menu's choices, leaving out the empty "any" choice, each with how many items it would show."""
    choices = []
    for value, words in words_by_value.items():
        if value:
            choices.append({"value": value, "words": words, "count": counts.get(value, 0)})
    return choices


def filter_menus(items, threshold):
    """The choices each filter menu offers, each with how many items it would show, and the year bars."""
    counts = facet_counts(items, threshold)
    list_names = {}
    for entry in lists.all_lists():
        list_names[entry["name"]] = entry["name"]
    venues = {}
    for venue, _ in sorted(counts["venue"].items(), key=lambda pair: -pair[1])[:VENUES_SHOWN]:
        venues[venue] = venue
    return {
        "status": menu_choices(STATUSES, counts["status"]),
        "length": menu_choices(LENGTHS, counts["length"]),
        "list": menu_choices(list_names, counts["list"]),
        "venue": menu_choices(venues, counts["venue"]),
        "years": year_bars(counts["year"]),
    }


def sort_key(column, item):
    """What one item sorts by for a column; an item with no pages or year yet counts as -1, so it sorts first."""
    if column in ("pages", "year", "cited_by"):
        return -1 if item[column] is None else item[column]
    if column in ("prepared", "summarised"):
        return item[column]
    return item[column].lower()


def paper_rows(filters, page, sort="title"):
    """One page of the Library's items that pass the filters, with every filter menu's choices.

    Returns:
        dict with "rows"; "total", the items before filtering; "shown", after it; "page" and "pages";
        "counting", the PDFs whose pages are not counted yet; and "menus", from filter_menus.
    """
    found = library_items()
    matching = [item for item in found["items"] if fits_filters(item, filters, found["threshold"])]
    column = sort.lstrip("-")
    matching.sort(key=lambda item: sort_key(column, item), reverse=sort.startswith("-"))
    page_count = max(1, math.ceil(len(matching) / PAGE_SIZE))
    page = min(max(1, page), page_count)
    rows = matching[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]
    for row in rows:
        row["marked"] = marks_file(row["stem"]).exists()
    return {
        "rows": rows,
        "total": len(found["items"]),
        "shown": len(matching),
        "page": page,
        "pages": page_count,
        "counting": found["uncounted"],
        "menus": filter_menus(found["items"], found["threshold"]),
    }


def remove_copies(names):
    """Delete the PDF copies of papers already prepared, remembering their page counts so the Library keeps them.

    Returns:
        dict with "removed", how many copies went, and "kept", the names not prepared yet.

    Raises:
        ValueError: the PDFs are in a folder the user linked rather than pepa-prep's own.
    """
    if not paths.own_pdf_folder():
        raise ValueError("These PDFs sit in a folder you linked; the console never deletes from it.")
    folder = paths.chosen("pepa-prep", "sources")
    removed = paths.load_removed()
    kept = []
    removed_count = 0
    for name in names:
        path = folder / name
        if not path.is_file() or Path(name).name != name:
            continue
        if not paths.prepared_names(path.stem):
            kept.append(name)
            continue
        removed[name] = {"pages": count_pages(path)}
        path.unlink()
        removed_count += 1
    paths.write_json(paths.removed_file(), removed)
    return {"removed": removed_count, "kept": kept}


# ---- Chapter starts ----

def marks_file(stem):
    return paths.project_folder() / "pepa-prep" / "data" / "marks" / f"{stem}.json"


def source_path(relative):
    """The PDF a relative name points at inside the PDF folder, or None when it points anywhere else."""
    folder = paths.chosen("pepa-prep", "sources").resolve()
    path = (folder / relative).resolve()
    if folder not in path.parents or path.suffix.lower() != ".pdf" or not path.is_file():
        return None
    return path


def chapter_view(relative):
    """What the Chapters page shows for one PDF: its pages and the starts already marked or found.

    Returns:
        dict with "name", "relative", "pages", "starts" and "skips" (PDF pages from 1), "kinds"
        (what each left-out page is, by page), and "source",
        which says whether the starts were marked by hand, found by pepa-prep, or are not there yet.
    """
    path = source_path(relative)
    stem = path.stem
    found_file = paths.project_folder() / "pepa-prep" / "data" / "found" / f"{stem}.json"
    starts = []
    skips = []
    kinds = {}
    source = "none"
    if marks_file(stem).exists():
        marked = json.loads(marks_file(stem).read_text(encoding="utf-8"))
        starts = marked.get("starts", [])
        skips = marked.get("skip", [])
        for page, kind in marked.get("kinds", {}).items():
            kinds[int(page)] = kind
        source = "marked"
    elif found_file.exists():
        starts = json.loads(found_file.read_text(encoding="utf-8"))["starts"]
        source = "found"
    return {
        "name": path.name,
        "relative": relative,
        "pages": count_pages(path),
        "starts": starts,
        "skips": skips,
        "kinds": kinds,
        "source": source,
    }


def page_numbers(values, pages):
    """The page numbers given as form values, sorted and checked against the PDF's length.

    Raises:
        ValueError: a number is not a page of this PDF.
    """
    numbers = sorted({int(value) for value in values if value.isdigit()})
    for number in numbers:
        if number < 1 or number > pages:
            raise ValueError(f"Page {number} is not in this PDF.")
    return numbers


def save_marks(relative, starts, skips, kinds):
    """Keep the chapter starts and left-out pages the user marked, as PDF pages from 1; none removes the marks.

    Args:
        kinds: what each left-out page is, as {page text: kind}; a blank kind is left out of the file.

    Raises:
        ValueError: a page is not in this PDF, or a kind is not one of LEAVE_OUT_KINDS.
    """
    path = source_path(relative)
    pages = count_pages(path)
    marked = {"starts": page_numbers(starts, pages), "skip": page_numbers(skips, pages), "kinds": {}}
    for page in marked["skip"]:
        kind = kinds.get(str(page), "")
        if kind not in LEAVE_OUT_KINDS:
            raise ValueError(f"Page {page}: {kind} is not a kind of page that can be left out.")
        if kind:
            marked["kinds"][str(page)] = kind
    target = marks_file(path.stem)
    if not marked["starts"] and not marked["skip"]:
        target.unlink(missing_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(marked), encoding="utf-8")
    os.replace(temporary, target)


def page_image(relative, number, width):
    """One page of a PDF drawn as a JPEG this many pixels wide, or None when there is no such page."""
    path = source_path(relative)
    with LOCK:
        document = pdfium.PdfDocument(str(path))
        if number < 1 or number > len(document):
            document.close()
            return None
        page = document[number - 1]
        scale = width / page.get_size()[0]
        bitmap = page.render(scale=scale, grayscale=True)
        image = bitmap.to_pil().convert("L")
        bitmap.close()
        page.close()
        document.close()
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=JPEG_QUALITY)
    return buffer.getvalue()
