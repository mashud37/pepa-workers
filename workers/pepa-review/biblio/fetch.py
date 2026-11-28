"""Look each prepared paper up through the sources the user lists, in their order, and store what it finds in biblio.db.
Reviews anchor debates on it; the console reads citations.json.
"""
import json
import os
from pathlib import Path

import config
from biblio.ingest import upsert_citations, upsert_works
from biblio.references import export_record, has_author, same_title
from biblio.schema import connect, ensure_schema
from biblio.sources import (
    crossref_dois,
    openalex_by_doi,
    openalex_by_title,
    opencitations_references,
    own_dois,
)
from cli import ui
from paper_names import paper_name

# OpenAlex list price for one title search; lookups by DOI and Crossref searches are free.
SEARCH_DOLLARS = 0.001
CITATIONS_FILE = config.DATA_DIR / "citations.json"
# pepa-prep's folder of whole documents, beside its chapter files, front matter included.
COMPLETE_FOLDER = "complete"
NOT_FOUND_FILE = config.DATA_DIR / "not_found.json"
SOURCES = [
    "zotero",
    "own_doi",
    "crossref",
    "openalex_doi",
    "opencitations",
    "paid_search",
]
USUAL_SOURCES = [
    "own_doi",
    "zotero",
    "crossref",
    "openalex_doi",
]
SOURCE_WORDS = {
    "zotero": "your Zotero references",
    "own_doi": "the DOI printed in the paper",
    "crossref": "a Crossref title search",
    "openalex_doi": "OpenAlex by DOI",
    "opencitations": "OpenCitations, for who cites whom",
    "paid_search": "a paid OpenAlex title search",
}
DETAILS_WORDS = {
    "zotero": "Zotero",
    "openalex": "OpenAlex",
    "zotero-openalex": "Zotero, else OpenAlex",
}
# How a work was found, as stored in biblio.db, and how the run log words it.
SOURCE_NAMES = {
    "own_doi": "the DOI on its own pages",
    "export": "your Zotero references",
    "crossref": "a Crossref title search",
    "paid_search": "a paid OpenAlex title search",
}
SERVICE_NAMES = {
    "crossref": "Crossref",
    "openalex": "OpenAlex",
    "opencitations": "OpenCitations",
}
# The listed sources that give who cites whom, and the service each takes the links from.
LINK_SERVICES = {
    "openalex_doi": "openalex",
    "paid_search": "openalex",
    "opencitations": "opencitations",
}
# The services each asking source calls; OpenAlex by DOI checks the DOIs the first three give.
SOURCE_SERVICES = {
    "zotero": ["openalex"],
    "own_doi": ["openalex"],
    "crossref": ["crossref", "openalex"],
    "paid_search": ["openalex"],
}


# ---- Which papers ----

def work_of(base):
    """The work a paper belongs to: a book for one of its chapters, which pepa-prep names `<book>_<number>`."""
    head, _, tail = base.rpartition("_")
    if tail.isdigit() and "_" in head:
        return head
    return base


def listed_works(variable):
    """The works named in the PDF list the console passes in this environment variable, or None when it passes none."""
    listed = os.environ.get(variable, "")
    if not listed or not Path(listed).exists():
        return None
    names = json.loads(Path(listed).read_text(encoding="utf-8"))
    return {Path(name).stem for name in names}


def prepared_bases():
    """The name of every paper pepa-prep has prepared, from its text files named `text_<name>.md`."""
    if not config.TEXT_DIR.exists():
        return []
    return sorted(path.stem.removeprefix("text_") for path in config.TEXT_DIR.glob("text_*.md"))


def works_to_fetch(force):
    """Each work still to look up, with the paper names it covers: a book once for all its chapters.

    The console's lists leave out the works set aside, and keep only the ticked ones when it names them.
    """
    skipped = listed_works("PEPA_EXCLUDE_FILE") or set()
    only = listed_works("PEPA_ONLY_FILE")
    known = set()
    if config.BIBLIO_DB.exists() and not force:
        con = connect()
        ensure_schema(con)
        known = {row["base"] for row in con.execute("SELECT base FROM works").fetchall()}
        con.close()
    works = {}
    for base in prepared_bases():
        work = work_of(base)
        if base in known or work in skipped:
            continue
        if only is not None and work not in only:
            continue
        works.setdefault(work, []).append(base)
    return works


def text_paths(work):
    """The prepared text a work's own DOI is read from: its complete file, which keeps the copyright page, then the paper or a book's first chapter."""
    paths = []
    whole = config.TEXT_DIR.parent / COMPLETE_FOLDER / f"text_{work}.md"
    if whole.exists():
        paths.append(whole)
    for name in [f"text_{work}.md", f"text_{work}_01.md"]:
        if (config.TEXT_DIR / name).exists():
            paths.append(config.TEXT_DIR / name)
    return paths


# ---- The plan ----

def plan_of(sources_text, details, links, paid_search):
    """The run's plan from its flags: the sources in the user's order, where details come from, and whether to fetch links.

    Args:
        sources_text: the comma list of --sources, or None for the usual sources.
        paid_search: True to add the paid title search to the usual sources.

    Raises:
        SystemExit: a source is not one of SOURCES.
    """
    if sources_text:
        sources = []
        for name in sources_text.split(","):
            name = name.strip()
            if name and name not in SOURCES:
                raise SystemExit(f"Unknown source '{name}'. Use any of: {', '.join(SOURCES)}.")
            if name and name not in sources:
                sources.append(name)
        if paid_search and "paid_search" not in sources:
            ui.warn("--paid-search is ignored with --sources; add paid_search to the list")
    else:
        sources = list(USUAL_SOURCES)
        if paid_search:
            sources.append("paid_search")
    services = []
    for name in sources:
        service = LINK_SERVICES.get(name)
        if links == "on" and service and service not in services:
            services.append(service)
    return {"sources": sources, "details": details, "links": services, "links_wanted": links == "on"}


def plan_warnings(plan):
    """What the listed sources cannot do without OpenAlex by DOI, in words."""
    sources = plan["sources"]
    notes = []
    if plan["links_wanted"] and not plan["links"]:
        notes.append("Who cites whom comes from OpenAlex or OpenCitations, neither of which is listed, so no links are fetched")
    if "openalex_doi" in sources:
        return notes
    for name in ["own_doi", "crossref"]:
        if name in sources:
            notes.append(f"Not used: {SOURCE_WORDS[name]}, since its DOIs are checked on OpenAlex by DOI, which is not listed")
    if "paid_search" not in sources and plan["details"] == "openalex":
        notes.append("Details come from OpenAlex, which is not listed, so no paper can be found")
    return notes


def show_plan(plan, zotero, count):
    """Print the run's opening lines: how many works, the sources in the user's order, where details come from, and Zotero's state."""
    ui.header("Look up citations")
    ui.info(f"{count} work(s) to look up")
    if not config.TEXT_DIR.exists():
        ui.info("No paper is prepared yet; citations are looked up for prepared papers.")
    asked = [SOURCE_WORDS[name] for name in plan["sources"]]
    ui.info(f"Asking, in this order: {', '.join(asked)}")
    links = "not fetched"
    if plan["links"]:
        links = "fetched from " + " and ".join(SERVICE_NAMES[service] for service in plan["links"])
    ui.info(f"Details from {DETAILS_WORDS[plan['details']]}; who cites whom: {links}")
    ui.info(zotero["words"])
    for note in plan_warnings(plan):
        ui.warn(note)


# ---- Asking one source ----

def author_names(found):
    """The author names of an OpenAlex work."""
    names = []
    for authorship in found.get("authorships", []):
        names.append(authorship.get("author", {}).get("display_name", ""))
    return names


def failed_step(service, problem):
    """A source's answer when a service could not answer: a usage limit, or another failure named in words."""
    if problem == "limit":
        return {"match": None, "limit": service, "problems": []}
    return {"match": None, "limit": "", "problems": [f"{SERVICE_NAMES[service]} {problem}"]}


def first_confirmed(work, dois, need_author):
    """The first DOI whose OpenAlex work has the paper's title, and its author when asked, as a source's answer.

    Args:
        need_author: True for DOIs found by a search, where only the author tells a namesake apart.

    Returns:
        dict with "match" ({"work", "confidence"} or None), "limit" ("openalex" or "") and "problems".
    """
    title = work.partition("_")[2]
    problems = []
    for doi in dois:
        answer = openalex_by_doi(doi)
        if answer["problem"] == "limit":
            return {"match": None, "limit": "openalex", "problems": problems}
        if answer["problem"]:
            problems.append(f"OpenAlex {answer['problem']} for DOI {doi}")
            continue
        found = answer["reply"]
        if found is None:
            continue
        share = same_title(title, found.get("title") or "")
        if share < config.TITLE_SHARE:
            continue
        if need_author and not has_author(work, author_names(found)):
            continue
        return {"match": {"work": found, "confidence": round(share, 2)}, "limit": "", "problems": problems}
    return {"match": None, "limit": "", "problems": problems}


def paid_match(work):
    """A paid OpenAlex title search as a source's answer; no match when the best result has another title or author."""
    title = work.partition("_")[2]
    answer = openalex_by_title(title)
    if answer["problem"]:
        return failed_step("openalex", answer["problem"])
    found = answer["reply"]
    if found is None:
        return {"match": None, "limit": "", "problems": []}
    share = same_title(title, found.get("title") or "")
    if share < config.TITLE_SHARE or not has_author(work, author_names(found)):
        return {"match": None, "limit": "", "problems": []}
    return {"match": {"work": found, "confidence": round(share, 2)}, "limit": "", "problems": []}


def ask_source(source, work, record):
    """One source's answer for a work, shaped as `first_confirmed` returns it."""
    if source == "paid_search":
        return paid_match(work)
    if source == "own_doi":
        return first_confirmed(work, own_dois(text_paths(work)), False)
    if source == "zotero":
        dois = []
        if record and record["doi"]:
            dois = [record["doi"]]
        return first_confirmed(work, dois, False)
    answer = crossref_dois(work)
    if answer["problem"]:
        return failed_step("crossref", answer["problem"])
    return first_confirmed(work, answer["reply"], True)


# ---- Looking one work up ----

def wants_openalex(plan, record):
    """True when OpenAlex has something to add: the links, or the details Zotero cannot give."""
    zotero_only = plan["details"] == "zotero"
    if record is None:
        return not zotero_only
    needs_a_doi = "opencitations" in plan["links"] and not record["doi"]
    return "openalex" in plan["links"] or needs_a_doi or plan["details"] == "openalex"


def can_ask(source, plan):
    """True when a source asks a service in this plan: Zotero, the paper's own DOI and Crossref only give DOIs, which OpenAlex by DOI checks."""
    if source not in SOURCE_SERVICES:
        return False
    searches_by_itself = source == "paid_search"
    dois_are_checked = "openalex_doi" in plan["sources"]
    return searches_by_itself or dois_are_checked


def stopped_services(source, limited):
    """The services a source needs that have reached their limit in this run."""
    stopped = []
    for service in SOURCE_SERVICES[source]:
        if service in limited:
            stopped.append(service)
    return stopped


def look_up(work, plan, records, limited):
    """Ask the listed sources about one work in the user's order, passing over any service that has reached its limit.

    Returns:
        dict with "record" (its Zotero record or None), "match" (its OpenAlex work or None), "found_through",
        "limits" (services that reached their limit on this work), "unasked" (services that could not
        be asked about it), "asked" (the sources that were asked, a Zotero library read counting as one)
        and "problems" (other failures, in words).
    """
    record = None
    asked = []
    if "zotero" in plan["sources"]:
        record = export_record(work, records)
        if records:
            asked.append("zotero")
    found = {"record": record, "match": None, "found_through": "", "limits": [], "unasked": [], "asked": asked, "problems": []}
    if not wants_openalex(plan, record):
        return found
    for source in plan["sources"]:
        if not can_ask(source, plan):
            continue
        stopped = stopped_services(source, limited + found["limits"])
        if stopped:
            found["unasked"].extend(stopped)
            continue
        step = ask_source(source, work, record)
        found["asked"].append(source)
        found["problems"].extend(step["problems"])
        if step["limit"]:
            found["limits"].append(step["limit"])
            found["unasked"].append(step["limit"])
        elif step["match"]:
            found["match"] = step["match"]
            found["found_through"] = "export" if source == "zotero" else source
            break
    found["unasked"] = sorted(set(found["unasked"]))
    return found


def work_row(found, plan):
    """One works-table row from what the sources found, details taken as the plan says, or None when nothing gives them."""
    record = found["record"]
    match = found["match"]
    use_record = record is not None and plan["details"] != "openalex"
    if match is None and not use_record:
        return None
    row = {"doi": "", "ext_id": None, "cited_by_count": None, "concepts": "", "found_through": found["found_through"] or "export"}
    if match:
        openalex = match["work"]
        source = (openalex.get("primary_location") or {}).get("source") or {}
        row["doi"] = (openalex.get("doi") or "").replace("https://doi.org/", "")
        row["ext_id"] = openalex.get("id")
        row["title"] = openalex.get("title") or ""
        row["authors"] = "; ".join(author_names(openalex))
        row["venue"] = source.get("display_name", "")
        row["year"] = openalex.get("publication_year")
        row["type"] = openalex.get("type", "")
        row["cited_by_count"] = openalex.get("cited_by_count", 0)
        row["match_confidence"] = match["confidence"]
    if use_record:
        row["title"] = record["title"]
        row["authors"] = "; ".join(record["names"])
        row["venue"] = record["venue"]
        row["year"] = record["year"]
        row["type"] = record["type"]
        row["doi"] = row["doi"] or record["doi"]
    if not match:
        row["match_confidence"] = record["share"]
    return row


# ---- The run ----

def fetch_estimate(plan, records, force):
    """How many works a listed free source holds a DOI for, the estimated cost of a paid title search for the rest,
    and in "paid_upto" what a paid title search for every work would cost."""
    works = works_to_fetch(force)
    by_doi = 0
    for work in works:
        dois = []
        if "own_doi" in plan["sources"]:
            dois = own_dois(text_paths(work))
        record = None
        if "zotero" in plan["sources"]:
            record = export_record(work, records)
        if dois or (record and record["doi"]):
            by_doi += 1
    paid = "paid_search" in plan["sources"]
    dollars = 0.0
    if paid:
        dollars = (len(works) - by_doi) * SEARCH_DOLLARS
    return {
        "papers": sum(len(bases) for bases in works.values()),
        "works": len(works),
        "by_doi": by_doi,
        "by_search": len(works) - by_doi,
        "dollars": dollars,
        "paid_upto": len(works) * SEARCH_DOLLARS if paid else 0.0,
        "model": "OpenAlex",
        "sources": plan["sources"],
    }


def store(con, bases, row, cited):
    """Store one found work for every paper it covers, and the works it cites when they were fetched.

    Args:
        cited: a list of {"cited_ext_id", "cited_doi"}, or None when who cites whom was not fetched.
    """
    for base in bases:
        upsert_works(con, [dict(row, base=base)], None)
        if cited is None:
            continue
        con.execute("DELETE FROM citations WHERE citing_base = ?", (base,))
        upsert_citations(con, [dict(link, citing_base=base) for link in cited])


def cited_works(found, row, plan):
    """The works a found work cites, from every service the plan takes links from, as {"cited", "problem"}.

    Returns:
        dict with "cited" (a list for `store`, or None when nothing is fetched) and "problem" (words, or "").
    """
    cited = None
    if "openalex" in plan["links"] and found["match"]:
        cited = []
        for reference in found["match"]["work"].get("referenced_works", []):
            cited.append({"cited_ext_id": reference, "cited_doi": ""})
    if "opencitations" in plan["links"] and row["doi"]:
        answer = opencitations_references(row["doi"])
        if answer["problem"] == "limit":
            return {"cited": None, "problem": "OpenCitations has reached its limit for now (too many requests)"}
        if answer["problem"]:
            return {"cited": None, "problem": f"OpenCitations {answer['problem']}"}
        cited = (cited or []) + answer["reply"]
    return {"cited": cited, "problem": ""}


def forget(con, bases):
    """Drop what an earlier lookup stored for these papers, so a match no longer found does not linger."""
    for base in bases:
        con.execute("DELETE FROM works WHERE base = ?", (base,))
        con.execute("DELETE FROM citations WHERE citing_base = ?", (base,))
    con.commit()


def settle(con, bases, found, plan):
    """Store a found work, or forget an earlier match when every source asked answered and none found it.

    Returns:
        dict with "state" ("found", "unsettled" or "not found") and "result", its words for the closing line.
    """
    row = work_row(found, plan)
    service_failed = found["unasked"] or found["problems"]
    if plan["links"] and found["match"] is None and service_failed:
        ui.warn("  not found yet: a service could not answer, so a later run asks again")
        return {"state": "unsettled", "result": "left for a later run"}
    if row is not None:
        links = cited_works(found, row, plan)
        if links["problem"]:
            ui.warn(f"  {links['problem']}, so who cites whom is not known yet; a later run asks again")
            return {"state": "unsettled", "result": "left for a later run"}
        store(con, bases, row, links["cited"])
        source = SOURCE_NAMES[row["found_through"]]
        ui.info(f"  found through {source}")
        return {"state": "found", "result": f"by {source}"}
    if service_failed:
        ui.warn("  not found yet: a service could not answer, so a later run asks again")
        return {"state": "unsettled", "result": "left for a later run"}
    if not found["asked"]:
        ui.warn("  no source in this lookup could be asked about it, so what was stored for it stays")
        return {"state": "unsettled", "result": "nothing could be asked"}
    ui.warn("  not found")
    forget(con, bases)
    return {"state": "not found", "result": "not found"}


def fetch(plan, zotero, force):
    """Look every work still missing up through the plan's sources, then rewrite citations.json.

    Args:
        plan: from `plan_of`.
        zotero: dict with "records" (the Zotero records) and "words" (whether Zotero was read, or why not).
    """
    works = works_to_fetch(force)
    show_plan(plan, zotero, len(works))
    con = connect()
    ensure_schema(con)
    counts = {}
    limited = []
    unasked = {}
    not_found = set()
    if NOT_FOUND_FILE.exists():
        not_found = set(json.loads(NOT_FOUND_FILE.read_text(encoding="utf-8")))
    for number, work in enumerate(works, start=1):
        ui.info(f"[{number}/{len(works)}] {paper_name(work)}")
        found = look_up(work, plan, zotero["records"], limited)
        for service in found["limits"]:
            limited.append(service)
            ui.warn(f"  {SERVICE_NAMES[service]} has reached its limit for now (too many requests), so it is not asked again in this run; the other sources carry on")
        for service in found["unasked"]:
            unasked[service] = unasked.get(service, 0) + 1
        for problem in found["problems"]:
            ui.warn(f"  {problem}")
        outcome = settle(con, works[work], found, plan)
        counts[outcome["result"]] = counts.get(outcome["result"], 0) + 1
        if outcome["state"] == "found":
            not_found.discard(work)
        elif outcome["state"] == "not found":
            not_found.add(work)
    con.close()
    NOT_FOUND_FILE.write_text(json.dumps(sorted(not_found), indent=2, ensure_ascii=False), encoding="utf-8")
    write_citations_file()
    parts = [f"{count} {result}" for result, count in counts.items()]
    if not counts:
        parts = ["Nothing new to look up"]
    parts.append("citations.json written")
    for service, count in unasked.items():
        parts.append(f"{SERVICE_NAMES[service]} reached its limit and left {count} paper(s) unasked")
    ui.ok("; ".join(parts))


def write_citations_file():
    """Write each stored paper's facts and its citations within the library to data/citations.json.

    A paper whose facts came from Zotero alone has no known citation count, written as null.
    """
    con = connect()
    ensure_schema(con)
    papers = {}
    lowest = min(config.BIBLIO_MIN_CONFIDENCE, config.TITLE_SHARE)
    for row in con.execute("SELECT * FROM works WHERE match_confidence >= ?", (lowest,)).fetchall():
        authors = row["authors"].split("; ") if row["authors"] else []
        papers[row["base"]] = {
            "title": row["title"] or "",
            "authors": authors,
            "type": row["type"] or "",
            "found_through": row["found_through"] or "",
            "year": row["year"],
            "venue": row["venue"] or "",
            "doi": row["doi"] or "",
            "cited_by_count": row["cited_by_count"],
            "cites": [],
            "cited_by": [],
        }
    for edge in con.execute("SELECT citing_base, cited_base FROM citations WHERE cited_base IS NOT NULL").fetchall():
        if edge["citing_base"] in papers and edge["cited_base"] in papers:
            papers[edge["citing_base"]]["cites"].append(edge["cited_base"])
            papers[edge["cited_base"]]["cited_by"].append(edge["citing_base"])
    con.close()
    CITATIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
    CITATIONS_FILE.write_text(json.dumps(papers, indent=2, ensure_ascii=False), encoding="utf-8")
