"""Read the citation facts pepa-review stores, and turn the Look up citations step's form into a lookup.
The Library and each paper page show them.
"""
import os
import urllib.error
import urllib.request
from pathlib import Path

from web import connections, options, paths

CITATIONS_FILE = Path("pepa-review") / "data" / "citations.json"
# The places the lookup can ask, in the usual order, with what each sends and costs.
LOOKUP_SOURCES = {
    "zotero": {"label": "Zotero", "detail": "Your Zotero library, the running app or an export; nothing leaves this computer"},
    "own_doi": {"label": "The DOI printed in the paper", "detail": "Read from the paper's first pages; nothing leaves this computer"},
    "crossref": {"label": "Crossref title search", "detail": "Free; sends each paper's title and first author to Crossref"},
    "openalex_doi": {"label": "OpenAlex, by DOI", "detail": "Free; sends each DOI found to OpenAlex, for details and citation links"},
    "opencitations": {"label": "OpenCitations", "detail": "Free; sends each DOI found to OpenCitations, for citation links"},
    "paid_search": {"label": "OpenAlex title search", "detail": "Paid, about $0.001 a paper, billed to your OpenAlex key; sends each title"},
}
DETAIL_CHOICES = {
    "zotero-openalex": "Zotero, then OpenAlex for papers Zotero lacks",
    "zotero": "Zotero only",
    "openalex": "OpenAlex only",
}
LINK_CHOICES = {
    "on": "Yes, from OpenAlex and OpenCitations, where ticked above",
    "off": "No",
}
LOOKUP_STORE_KEY = "lookup"
NOT_FOUND_FILE = Path("pepa-review") / "data" / "not_found.json"
# The reference export the lookup takes DOIs from, kept in the project so the next lookup finds it again.
EXPORT_FILE = Path("pepa-console") / "references"
EXPORT_SUFFIXES = [
    ".json",
    ".bib",
    ".ris",
]
# Zotero's local API, which pepa-review reads the library through; the same variable moves both.
ZOTERO_URL = os.environ.get("PEPAREVIEW_ZOTERO_URL", "http://localhost:23119/api")
ZOTERO_TIMEOUT_SECONDS = 2
# How pepa-review found each paper, as it stores it, worded for the page.
FOUND_THROUGH = {
    "own_doi": "The DOI printed in the paper",
    "export": "Your Zotero references",
    "crossref": "A Crossref title search",
    "paid_search": "A paid OpenAlex title search",
}
# The RIS type of each OpenAlex work type; any other type is exported as generic.
RIS_TYPES = {
    "article": "JOUR",
    "book": "BOOK",
    "book-chapter": "CHAP",
}
BIBTEX_TYPES = {
    "article": ("article", "journal"),
    "book": ("book", "publisher"),
    "book-chapter": ("incollection", "booktitle"),
}
BIBTEX_ESCAPES = {
    "&": "\\&",
    "%": "\\%",
    "#": "\\#",
    "_": "\\_",
}
# The formats references can be exported in: what the Settings page calls each, its file suffix and its media type.
REFERENCE_FORMATS = {
    "bibtex": {"label": "BibTeX, for LaTeX and most reference managers", "suffix": ".bib", "type": "application/x-bibtex"},
    "ris": {"label": "RIS, for Zotero, EndNote and Mendeley", "suffix": ".ris", "type": "application/x-research-info-systems"},
    "apa": {"label": "A formatted list in APA style, to paste into a text", "suffix": ".txt", "type": "text/plain"},
}
FORMAT_STORE_KEY = "reference_format"
USUAL_FORMAT = "bibtex"


def citation_data():
    """Every looked-up paper's facts, keyed by paper name, or None before the first lookup."""
    if not (paths.project_folder() / CITATIONS_FILE).exists():
        return None
    return connections.citation_facts()


def paper_facts(stem):
    """One paper's year, venue, DOI, citation count and its citations within the library, or None."""
    data = citation_data()
    if data is None or stem not in data:
        return None
    facts = dict(data[stem])
    facts["found_through"] = FOUND_THROUGH.get(facts.get("found_through", ""), "")
    facts["cites"] = [connections.named(other) for other in facts["cites"]]
    facts["cited_by"] = [connections.named(other) for other in facts["cited_by"]]
    return facts


def export_file():
    """The kept reference export, or None when none has been added."""
    for suffix in EXPORT_SUFFIXES:
        path = paths.project_folder() / EXPORT_FILE.with_suffix(suffix)
        if path.is_file():
            return path
    return None


def save_export(upload):
    """Keep an uploaded reference export in the project, replacing the one before.

    Raises:
        ValueError: the file is not CSL JSON, BibTeX or RIS.
    """
    suffix = Path(upload.filename).suffix.lower()
    if suffix not in EXPORT_SUFFIXES:
        raise ValueError("Export from Zotero as CSL JSON, BibTeX or RIS.")
    kept = export_file()
    if kept is not None:
        kept.unlink()
    path = paths.project_folder() / EXPORT_FILE.with_suffix(suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    upload.save(path)


def zotero_status():
    """How Zotero answers: "connected" with its number of items, "off" when its local API is not enabled, or "closed"."""
    url = ZOTERO_URL.rstrip("/") + "/users/0/items/top?limit=1&format=keys"
    try:
        with urllib.request.urlopen(url, timeout=ZOTERO_TIMEOUT_SECONDS) as reply:
            return {"state": "connected", "count": int(reply.headers.get("Total-Results", "0"))}
    except urllib.error.HTTPError:
        return {"state": "off", "count": 0}
    except (urllib.error.URLError, TimeoutError):
        return {"state": "closed", "count": 0}


def reference_source():
    """Where the lookup reads reference records from: the running Zotero app when it can, else the kept export, else nowhere."""
    status = zotero_status()
    if status["state"] == "connected":
        noun = "item" if status["count"] == 1 else "items"
        return {"zotero": True, "export": None, "words": f"Using your Zotero library, {status['count']:,} {noun}."}
    kept = export_file()
    if kept is not None:
        return {"zotero": False, "export": kept, "words": f"Using your export {kept.name}."}
    return {"zotero": False, "export": None, "words": ""}


def lookup_choices():
    """The Look up citations step's choices from its last run, or the usual ones: no source ticked yet."""
    saved = options.load_store().get(LOOKUP_STORE_KEY, {})
    order = [value for value in saved.get("order", []) if value in LOOKUP_SOURCES]
    for value in LOOKUP_SOURCES:
        if value not in order:
            order.append(value)
    links = saved.get("links", "on")
    return {
        "sources": saved.get("sources", []),
        "order": order,
        "details": saved.get("details", "zotero-openalex"),
        "links": links if links in LINK_CHOICES else "on",
    }


def lookup_fields():
    """The Look up citations step's settings, each with its usual value, as the Library's run dialog shows them."""
    chosen = lookup_choices()
    return [
        {
            "variable": "source",
            "kind": "order",
            "label": "Where to look, in this order",
            "choices": {value: LOOKUP_SOURCES[value]["label"] for value in chosen["order"]},
            "details": {value: LOOKUP_SOURCES[value]["detail"] for value in chosen["order"]},
            "default": [],
            "value": chosen["sources"],
            "hint": "Usual: nothing ticked until you choose. Only the places ticked are asked.",
        },
        {
            "variable": "lookup_details",
            "label": "Take each paper's title, authors, year and journal from",
            "choices": DETAIL_CHOICES,
            "default": "zotero-openalex",
            "value": chosen["details"],
        },
        {
            "variable": "lookup_links",
            "label": "Fetch who cites whom",
            "choices": LINK_CHOICES,
            "default": "on",
            "value": chosen["links"],
        },
        {
            "variable": "key|OPENALEX_API_KEY",
            "kind": "password",
            "label": "OpenAlex key, for the paid title search",
            "default": "",
            "value": "",
            "hint": "Stored on this computer only. Leave it blank to keep the key you saved.",
        },
    ]


def lookup_values(form):
    """The job values of a lookup from the step's form, remembering the choices for the next run.

    Raises:
        ValueError: no place ticked, an unknown place, or Zotero ticked while it is closed and no export is kept.
    """
    order = [value for value in form.getlist("source_order") if value in LOOKUP_SOURCES]
    ticked = [value for value in form.getlist("source") if value in LOOKUP_SOURCES]
    if not ticked:
        raise ValueError("Look up citations: tick at least one place to look.")
    details = form.get("lookup_details", "zotero-openalex")
    links = form.get("lookup_links", "on")
    if details not in DETAIL_CHOICES or links not in LINK_CHOICES:
        raise ValueError("Look up citations: choose where the details come from and whether to fetch who cites whom.")
    store = options.load_store()
    store[LOOKUP_STORE_KEY] = {"sources": ticked, "order": order or list(LOOKUP_SOURCES), "details": details, "links": links}
    options.save_store(store)
    values = {"subcmd": "fetch", "--sources": ",".join(ticked), "--details": details, "--links": links}
    if "zotero" in ticked:
        source = reference_source()
        if source["zotero"]:
            values["--zotero-local"] = "on"
        elif source["export"]:
            values["--zotero"] = str(source["export"])
        else:
            raise ValueError("Look up citations: Zotero is ticked but it is closed, and no export is kept in Settings, under References. Open Zotero, or untick it.")
    return values


def lookup_status():
    """What the step says before Run: whether Zotero answers and with how many items, or which export is used instead."""
    status = zotero_status()
    if status["state"] == "connected":
        noun = "item" if status["count"] == 1 else "items"
        return f"Zotero: connected, {status['count']:,} {noun}."
    kept = export_file()
    if status["state"] == "off":
        words = "Zotero is running but does not let other programs read it (in Zotero: Settings, Advanced, allow other applications)."
    else:
        words = "Zotero is closed."
    if kept is not None:
        return f"{words} The export {kept.name} is used instead."
    return words


def work_of(stem):
    """The work a paper belongs to: a book for one of its chapters, named `<book>_<number>`, as pepa-review groups them."""
    head, _, tail = stem.rpartition("_")
    if tail.isdigit() and "_" in head:
        return head
    return stem


def facts_by_work():
    """Each looked-up work's facts by its PDF's name; a book takes its first chapter's."""
    found = {}
    data = citation_data() or {}
    for stem in sorted(data):
        work = work_of(stem)
        if work not in found:
            found[work] = data[stem]
    return found


def looked_up_works():
    """The works the lookup found, and those the free sources could not find, each by its PDF's name."""
    found = set()
    for stem in citation_data() or {}:
        found.add(work_of(stem))
    missing = []
    path = paths.project_folder() / NOT_FOUND_FILE
    if path.exists():
        missing = connections.load_json(path)
    return {"found": found, "missing": set(missing)}


def ris_record(stem, facts):
    """One paper as an RIS record, from what OpenAlex holds on it, or from its file name when it was not looked up."""
    name = connections.named(stem)
    authors = facts.get("authors") or [name["authors"]]
    lines = [f"TY  - {RIS_TYPES.get(facts.get('type', ''), 'GEN')}"]
    for author in authors:
        lines.append(f"AU  - {author}")
    lines.append(f"TI  - {facts.get('title') or name['title']}")
    if facts.get("year"):
        lines.append(f"PY  - {facts['year']}")
    if facts.get("venue"):
        lines.append(f"T2  - {facts['venue']}")
    if facts.get("doi"):
        lines.append(f"DO  - {facts['doi']}")
    lines.append("ER  - ")
    return "\n".join(lines)


def bibtex_value(text):
    """A value made safe inside BibTeX's braces."""
    for character, escaped in BIBTEX_ESCAPES.items():
        text = text.replace(character, escaped)
    return text


def surname(author):
    """The last word of an author's name, which reference styles sort and cite by."""
    words = author.replace(",", " ").split()
    return words[-1] if words else author


def bibtex_record(stem, facts):
    """One paper as a BibTeX entry, keyed by its first author's surname, its year and its title's first word."""
    name = connections.named(stem)
    authors = facts.get("authors") or [name["authors"]]
    title = facts.get("title") or name["title"]
    year = str(facts.get("year") or "")
    first_word = "".join(character for character in (title.split() or ["paper"])[0] if character.isalnum())
    key = f"{surname(authors[0])}{year}{first_word}".lower()
    entry, venue_field = BIBTEX_TYPES.get(facts.get("type", ""), ("misc", "howpublished"))
    lines = [f"@{entry}{{{key},", f"  author = {{{bibtex_value(' and '.join(authors))}}},", f"  title = {{{bibtex_value(title)}}},"]
    if year:
        lines.append(f"  year = {{{year}}},")
    if facts.get("venue"):
        lines.append(f"  {venue_field} = {{{bibtex_value(facts['venue'])}}},")
    if facts.get("doi"):
        lines.append(f"  doi = {{{facts['doi']}}},")
    lines.append("}")
    return "\n".join(lines)


def apa_authors(authors):
    """Authors as APA lists them: surname and initials, the last joined by an ampersand."""
    written = []
    for author in authors:
        words = author.replace(",", " ").split()
        initials = " ".join(word[0] + "." for word in words[:-1])
        written.append(f"{words[-1]}, {initials}".strip(", ") if words else author)
    if len(written) == 1:
        return written[0]
    return ", ".join(written[:-1]) + ", & " + written[-1]


def apa_record(stem, facts):
    """One paper as a reference in APA style: authors, year, title, venue and DOI."""
    name = connections.named(stem)
    authors = facts.get("authors") or [name["authors"]]
    year = facts.get("year") or "n.d."
    parts = [f"{apa_authors(authors)} ({year}).", f"{facts.get('title') or name['title']}."]
    if facts.get("venue"):
        parts.append(f"{facts['venue']}.")
    if facts.get("doi"):
        parts.append(f"https://doi.org/{facts['doi']}")
    return " ".join(parts)


def export_format():
    """The format references are exported in, as chosen in Settings, else BibTeX."""
    chosen = options.load_store().get(FORMAT_STORE_KEY, USUAL_FORMAT)
    return chosen if chosen in REFERENCE_FORMATS else USUAL_FORMAT


def set_export_format(chosen):
    """Keep the format references are exported in.

    Raises:
        ValueError: a format the console does not write.
    """
    if chosen not in REFERENCE_FORMATS:
        raise ValueError("Choose one of the formats offered.")
    with paths.WRITE_LOCK:
        store = options.load_store()
        store[FORMAT_STORE_KEY] = chosen
        options.save_store(store)


def references_text(stems):
    """The papers' references in the chosen format: {"text", "suffix", "type"}; APA lists them sorted by surname."""
    data = citation_data() or {}
    chosen = export_format()
    builders = {"bibtex": bibtex_record, "ris": ris_record, "apa": apa_record}
    records = [builders[chosen](stem, data.get(stem, {})) for stem in stems]
    if chosen == "apa":
        records.sort(key=str.lower)
    return {"text": "\n\n".join(records) + "\n", "suffix": REFERENCE_FORMATS[chosen]["suffix"], "type": REFERENCE_FORMATS[chosen]["type"]}
