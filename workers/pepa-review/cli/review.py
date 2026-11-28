"""Gather literature notes on a set of points from works chosen by map browsing, keyword search, or a
stem list, following the points or the threads the works share.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import partial
from itertools import count
from pathlib import Path

import numpy as np

import config
from backends import llm
from backends import prompt as prompts
from cli import costs, items, progress, ui
from corpus import read_parts
from corpus.metadata import list_bases, work_list
from paper_names import paper_name

# The run choices a caller may leave out, such as the interactive menu.
RUN_DEFAULTS = {
    "read": "brief",
    "candidates": config.REVIEW_CANDIDATE_K,
    "sections": None,
    "cite": "author-year",
    "approved": None,
}


def reading_how(read):
    """How each chosen paper is read for the notes: the parts named, whole."""
    return {"parts": read_parts.parse_parts(read), "question": "", "passages": 0, "brief_chars": None}


def review_estimate(options):
    """The estimated cost of a review: the outline and every chosen paper's reading go into each quality call."""
    how = reading_how(options["read"])
    if options["list_file"]:
        reading = read_parts.read_papers(list_bases(options["list_file"]), how)
        papers = len(reading["papers"])
        papers_chars = read_parts.reading_chars(reading)
    else:
        papers = options["candidates"]
        papers_chars = papers * read_parts.mean_reading_chars(how)
    outline_file = options["outline_file"]
    outline_chars = len(Path(outline_file).read_text(encoding="utf-8")) if outline_file else 0
    input_chars = outline_chars + papers_chars
    calls = [{"input_chars": input_chars, "output_tokens": config.MAX_TOKENS_NOTES}]
    if (options["structure"] or "synthesise") != "follow":
        calls = [{"input_chars": input_chars, "output_tokens": config.MAX_TOKENS_PLAN}]
        for _ in range(options["sections"] or config.REVIEW_SECTIONS_MAX):
            calls.append({"input_chars": input_chars, "output_tokens": config.MAX_TOKENS_SECTION})
    result = costs.estimate(calls, quality=True)
    result["papers"] = papers
    return result


def run(options):
    """Gather literature notes and write them to output/.

    Args:
        options: "outline_file", "auto", "list_file", "structure", "read", "candidates", "sections",
            "cite", "only_estimate", "output_name" and "approved", as manage.py parses them.
    """
    options = dict(RUN_DEFAULTS, **options)
    list_file = options["list_file"]
    auto = options["auto"]
    estimate = review_estimate(options)
    if options["only_estimate"]:
        print(json.dumps(estimate))
        return
    costs.approve_spending(estimate, options["approved"])
    how = reading_how(options["read"])
    ui.header("Literature notes")
    items.stage("Choosing the papers")

    sp = progress.StepSpinner("scanning corpus")
    sp.start()
    works = work_list()
    sp.done(f"{len(works)} works")
    if not works:
        raise SystemExit("No papers found in corpus. Check CORPUS_DIR configuration.")

    outline_result = _get_outline(options["outline_file"])
    outline = outline_result["text"]
    outline_stem = outline_result["stem"]
    if not outline:
        raise SystemExit("No outline provided.")
    ui.ok(f"outline: {len(outline)} chars")

    if list_file:
        selected = _list_select(works, list_file)
    else:
        selected = _select(outline, auto, works, options["candidates"])
    if not selected:
        raise SystemExit("No works selected.")
    ui.ok(f"selected: {len(selected)} works")

    mode = options["structure"] or ("synthesise" if auto else _ask_mode())
    items.stage(f"Reading {len(selected)} papers")
    selected = _read_selected(selected, how)
    debates = _biblio_debates(selected) if config.use_biblio() else None
    job = {"outline": outline, "cite": options["cite"], "sections": options["sections"], "debates": debates}

    if mode == "follow":
        review_text = _draft_follow(job, selected)
    else:
        review_text = _draft_synthesise(job, selected)

    output_name = options["output_name"]
    if output_name is None:
        output_name = f"review_{outline_stem}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    out_path = _write_review(review_text, selected, job, Path(output_name).name)
    ui.ok(f"saved to {out_path}")
    ui.rule()
    print(review_text, file=sys.stderr)
    print(out_path)
    costs.report_usage()


# ---- Selection (map-driven, interactive) ----

def _select(outline, auto, works, candidate_count):
    from index.store import retrieve

    if not auto:
        menu = ui.menu("Work selection", [
            ("Map-guided",        "group relevant works into themes, refine by feedback"),
            ("Search by keyword", "filter by author surname or title keyword, then pick"),
            ("Import list",       "load stems exported from pepa-read or the console"),
        ])
        if menu == 1:
            return _keyword_select(works)
        if menu == 2:
            path = ui.ask("Path to literature list file")
            if not path:
                raise SystemExit("No list file given.")
            return _list_select(works, path)

    query = outline
    sp = progress.StepSpinner("retrieving candidates")
    sp.start()
    try:
        candidates = retrieve(query, k=candidate_count)
        sp.done(f"{len(candidates)} candidates")
    except SystemExit:
        sp.done("error")
        raise
    sp = progress.StepSpinner("grouping")
    sp.start()
    groups = _group_candidates(candidates)
    sp.done(f"{len(groups)} themes")

    if auto:
        return _dedupe(_flatten_groups(groups))

    while True:
        _show_groups(groups)
        fb = ui.ask("Refine selection (free text to steer, blank to accept)")
        if not fb:
            break
        query = f"{query}\n{fb}"
        sp = progress.StepSpinner("re-querying")
        sp.start()
        candidates = retrieve(query, k=candidate_count)
        sp.done(f"{len(candidates)} candidates")
        sp = progress.StepSpinner("grouping")
        sp.start()
        groups = _group_candidates(candidates)
        sp.done(f"{len(groups)} themes")

    return _dedupe(_flatten_groups(groups))


def _flatten_groups(groups):
    records = []
    for g in groups:
        for r in g["records"]:
            records.append(r)
    return records


def _group_candidates(candidates):
    """Group candidates into themes: reuse the latest corpus map, else cluster live."""
    groups = _groups_from_map(candidates)
    if groups:
        return groups
    return _groups_targeted(candidates)


def _groups_from_map(candidates):
    maps = sorted(config.OUTPUT_DIR.glob("corpus_map_*.md"))
    if not maps:
        return None
    threads = _parse_map_threads(maps[-1])
    if not threads:
        return None
    by_key = {_work_key(r["authors"], r["title"]): r for r in candidates}
    score = {r["base"]: r.get("score", 0.0) for r in candidates}

    groups = []
    claimed = set()
    for name, keys in threads:
        recs = [by_key[k] for k in keys if k in by_key and by_key[k]["base"] not in claimed]
        if recs:
            claimed.update(r["base"] for r in recs)
            groups.append({"name": name, "records": recs})
    if not groups:
        return None
    groups.sort(key=lambda g: -sum(score.get(r["base"], 0.0) for r in g["records"]))
    return groups


def _groups_targeted(candidates):
    if len(candidates) < 8:
        return [{"name": "Relevant works", "records": list(candidates)}]
    try:
        from index import cluster
        base_to_vec = _base_vectors()
        recs = [c for c in candidates if c["base"] in base_to_vec]
        vecs = [base_to_vec[c["base"]] for c in recs]
        res = cluster.cluster_records(recs, vecs)
        primary, terms = res["primary"], res["terms"]
        members = {}
        for i, t in primary.items():
            members.setdefault(t, []).append(recs[i])
        groups = [{"name": ", ".join(terms.get(t, [])[:3]) or "Theme", "records": m}
                  for t, m in members.items()]
        if groups:
            groups.sort(key=lambda g: -len(g["records"]))
            return groups
    except Exception:
        pass
    return [{"name": "Relevant works", "records": list(candidates)}]


def _show_groups(groups):
    ui.step("Proposed selection (themes):")
    for g in groups:
        ui.info(f"▸ {g['name']}  ({len(g['records'])})")
        for r in g["records"]:
            print(f"      - {paper_name(r['base'])}", file=sys.stderr)


def _keyword_select(works):
    selected, selected_bases = [], set()
    while True:
        term = ui.ask("Search (author surname or title keyword, blank to finish)")
        if not term:
            break
        term_low = term.lower()
        matches = [w for w in works
                   if term_low in w["authors"].lower() or term_low in w["title"].lower()]
        if not matches:
            ui.warn(f"No works match '{term}'")
            continue
        print(file=sys.stderr)
        for i, w in enumerate(matches, 1):
            mark = "✓" if w["base"] in selected_bases else " "
            print(f"  [{i}] {mark} {paper_name(w['base'])}", file=sys.stderr)
        raw = ui.ask("Add numbers (comma-separated, blank to skip)")
        if not raw:
            continue
        _add_matches_by_number(raw, matches, selected, selected_bases)
    if not selected:
        ui.warn("No works selected: falling back to map-guided")
        from index.store import retrieve
        fallback_groups = _group_candidates(retrieve("academic research", k=15))
        return _dedupe(_flatten_groups(fallback_groups))
    return _attach_briefs(selected)


def _add_matches_by_number(raw, matches, selected, selected_bases):
    for part in raw.split(","):
        p = part.strip()
        if not p.isdigit():
            continue
        idx = int(p) - 1
        if not (0 <= idx < len(matches)):
            continue
        if matches[idx]["base"] in selected_bases:
            continue
        selected.append(matches[idx])
        selected_bases.add(matches[idx]["base"])
        ui.ok(f"Added: {paper_name(matches[idx]['base'])}")


def _list_select(works, list_file):
    """Every paper in a literature list, none dropped: one without a summary is still read from the parts it has."""
    stems = list_bases(list_file)
    by_base = {w["base"]: w for w in works}
    selected = []
    for stem in stems:
        work = by_base.get(stem)
        if work is None:
            authors, _, title = stem.partition("_")
            work = {"base": stem, "authors": authors, "title": title or stem}
            ui.warn(f"{paper_name(stem)}: no summary in pepa-sum's output")
        selected.append(work)
    ui.ok(f"{len(selected)} papers listed in {Path(list_file).name}")
    return _attach_briefs(selected)


def _read_selected(selected, how):
    """The chosen works with what is read of each added: its "name", "number", "text" and "missing" parts."""
    bases = []
    for work in selected:
        bases.append(work["base"])
    reading = read_parts.read_papers(bases, how)
    read_parts.report_reading(reading)
    merged = []
    for work, paper in zip(selected, reading["papers"]):
        record = dict(work)
        record.update(paper)
        merged.append(record)
    return merged


# ---- Structure mode ----

def _ask_mode():
    choice = ui.menu("Review structure", [
        ("Follow my outline",   "draft section-by-section along the outline's points"),
        ("Synthesise structure", "build 3–4 sections from key terms and tensions"),
    ])
    return "follow" if choice == 0 else "synthesise"


def _draft_follow(job, selected):
    briefs = prompts.papers_block(selected, job["cite"])
    if job["debates"] and job["debates"]["anchor_recs"]:
        briefs = _wrap_debate(_debate_lines(job["debates"], only=None)) + briefs
    items.stage("Writing the notes")
    sp = progress.StepSpinner("writing notes (following your points)")
    sp.start()
    try:
        text = llm.complete(prompts.review_system(job["cite"]),
                            prompts.review_prompt(job["outline"], briefs),
                            max_tokens=config.MAX_TOKENS_NOTES, quality=True)
        sp.done("done")
        return text
    except Exception as e:
        sp.done("error")
        raise SystemExit(str(e))


def _draft_synthesise(job, selected):
    ui.step("Gathering notes by thread")
    ui.info("  · 1/2  Plan the threads")
    ui.info("  · 2/2  Write each thread in parallel")

    terms = _candidate_terms(selected)
    fewest = job["sections"] or config.REVIEW_SECTIONS_MIN
    most = job["sections"] or config.REVIEW_SECTIONS_MAX
    items.stage("Planning the sections")
    sp = progress.StepSpinner("planning structure")
    sp.start()
    try:
        plan = llm.complete(
            prompts.review_plan_system(),
            prompts.review_plan_prompt(job["outline"], prompts.papers_block(selected, job["cite"]), terms, fewest, most),
            max_tokens=config.MAX_TOKENS_PLAN, quality=True)
        sp.done("planned")
    except Exception as e:
        sp.done("error")
        raise SystemExit(str(e))

    sections = _parse_plan(plan)
    if not sections:
        ui.warn("could not parse a structure: drafting in one pass")
        return _draft_follow(job, selected)

    for s in sections:
        s["records"] = _works_for_section(s, selected)
    sections = _place_unplaced(sections, selected)

    total = len(sections)
    counter = count(1)
    items.stage("Writing the sections")
    items.announce("total", total)

    sp = progress.StepSpinner(f"drafting [0/{total}]")
    sp.start()
    try:
        draft_one = partial(_draft_section_with_progress, job=job,
                            sp=sp, counter=counter, total=total)
        with ThreadPoolExecutor(max_workers=min(config.LLM_MAX_WORKERS, total)) as pool:
            drafts = list(pool.map(draft_one, sections))
        sp.done(f"{total} sections")
    except Exception as e:
        sp.done("error")
        raise SystemExit(str(e))
    return "\n\n".join(drafts)


def _draft_section_with_progress(section, job, sp, counter, total):
    items.announce("start", section["title"])
    result = _draft_one_section(section, job)
    items.announce("ok", section["title"], f"{len(result.split())} words")
    done = next(counter)
    sp._label = f"drafting [{done}/{total}]"
    return result


def _draft_one_section(section, job):
    return llm.complete(
        prompts.review_section_system(job["cite"]),
        prompts.review_section_prompt(section["title"], section.get("covers", ""),
                                      prompts.papers_block(section["records"], job["cite"]),
                                      _debate_block(section["records"], job["debates"])),
        max_tokens=config.MAX_TOKENS_SECTION, quality=True)


def _parse_plan(text):
    sections = []
    for block in re.split(r"\*\*Section:\*\*", text)[1:]:
        first = block.strip().splitlines()[0] if block.strip() else ""
        title = first.strip().lstrip(":").strip().strip("*").strip()
        if not title:
            continue
        sections.append({"title": title,
                         "covers": _field(block, "Covers"),
                         "works": _field(block, "Works")})
    return sections


def _field(block, name):
    m = re.search(rf"{name}:\s*(.+)", block)
    return m.group(1).strip() if m else ""


def _named_in(record, works_line):
    """Whether the plan's works line names this work: by its number in brackets, or by an author surname of four letters or more."""
    if f"[{record['number']}]" in works_line:
        return True
    surnames = record.get("authors", "") + " " + record["name"].partition(", ")[0]
    for surname in surnames.split():
        if surname.isalpha() and len(surname) > 3 and surname.lower() in works_line:
            return True
    return False


def _works_for_section(section, selected):
    works_line = section.get("works", "").lower()
    matched = []
    for record in selected:
        if _named_in(record, works_line):
            matched.append(record)
    return matched if len(matched) >= 2 else list(selected)


def _place_unplaced(sections, selected):
    """Give every work the plan placed in no section to each section, so every chosen work is used."""
    placed = set()
    for section in sections:
        for record in section["records"]:
            placed.add(record["base"])
    unplaced = []
    for record in selected:
        if record["base"] not in placed:
            unplaced.append(record)
            ui.info(f"placed in no section by the plan, so given to every section: {record['name']}")
    widened = []
    for section in sections:
        widened.append(dict(section, records=section["records"] + unplaced))
    return widened


# ---- Biblio anchoring ----

def _biblio_debates(selected):
    from biblio import store
    sig = store.work_signals()
    rows = []
    for record in selected:
        signal = sig.get(record["base"])
        if signal is None or not signal.get("year"):
            continue
        if signal["cited_by_count"] is None:
            continue
        rows.append((record, signal))
    if len(rows) < 4:
        return {"sig": sig, "anchor_recs": [], "pairs": {}}

    cites = [s["cited_by_count"] for _, s in rows]
    years = [s["year"] for _, s in rows]
    cite_thresh = _pctl(cites, config.BIBLIO_ANCHOR_CITE_PCTL)
    year_split = _pctl(years, 0.5)

    anchors = [r for r, s in rows if s["cited_by_count"] >= cite_thresh and s["year"] <= year_split]
    newer = [r for r, s in rows if s["year"] > year_split]
    base_to_vec = _base_vectors()

    pairs = {}
    for a in anchors:
        av = base_to_vec.get(a["base"])
        if av is None or not newer:
            continue
        ranked = sorted(newer, key=lambda r: -_cos(av, base_to_vec.get(r["base"])))
        pairs[a["base"]] = ranked[:config.BIBLIO_INTERLOCUTOR_TOPN]
    return {"sig": sig, "anchor_recs": anchors, "pairs": pairs}


def _debate_block(section_records, debates):
    if not debates or not debates["anchor_recs"]:
        return ""
    bases = {r["base"] for r in section_records}
    lines = _debate_lines(debates, only=bases)
    return _wrap_debate(lines)


def _debate_lines(debates, only):
    lines = []
    for a in debates["anchor_recs"]:
        if only is not None and a["base"] not in only:
            continue
        inter = debates["pairs"].get(a["base"], [])
        if not inter:
            continue
        names = "; ".join(r["name"] for r in inter)
        lines.append(f"- {a['name']} (foundational, highly cited) ↔ {names} (more recent): "
                     f"stage how the recent work extends or contests it.")
    return lines


def _wrap_debate(lines):
    if not lines:
        return ""
    return "CITATION SIGNALS: work these debates into the writing:\n" + "\n".join(lines) + "\n\n"


def _pctl(values, p):
    return float(np.percentile(np.array(values, dtype=float), p * 100))


def _cos(a, b):
    if a is None or b is None:
        return -1.0
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


# ---- Briefs and terms ----

def _candidate_terms(selected):
    try:
        from index import cluster
        texts = [cluster.pool_text(r) for r in selected]
        return cluster.ctfidf({0: list(range(len(texts)))}, texts, top_n=12).get(0, [])
    except Exception:
        return []


# ---- Outline input ----

def _get_outline(outline_file):
    """Read the outline text to draft the review from.

    Returns:
        dict with keys "text" (the outline text, or None if the user
        cancelled) and "stem" (a filename stem to base the output on).
    """
    if outline_file:
        p = Path(outline_file)
        if not p.exists():
            raise SystemExit(f"File not found: {outline_file}")
        return {"text": p.read_text(encoding="utf-8").strip(), "stem": p.stem}

    input_files = sorted(config.INPUT_DIR.glob("*.md")) + sorted(config.INPUT_DIR.glob("*.txt"))
    options = [("Open in editor", "write outline in $EDITOR / notepad")]
    options += [(f.name, str(f)) for f in input_files]

    choice = ui.menu("Outline source", options)
    if choice is None:
        raise SystemExit("No outline chosen: pass --input FILE.")
    if choice == 0:
        return {"text": _editor_input(), "stem": "draft"}
    f = input_files[choice - 1]
    return {"text": f.read_text(encoding="utf-8").strip(), "stem": f.stem}


def _editor_input():
    placeholder = "# Outline\n\nEnter your outline and arguments here.\n"
    editor = os.environ.get("EDITOR", "notepad" if os.name == "nt" else "nano")
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False,
                                     encoding="utf-8") as f:
        f.write(placeholder)
        tmp = f.name
    ui.info("Save and close the editor window to continue…")
    subprocess.call(_editor_cmd(editor, tmp))
    text = Path(tmp).read_text(encoding="utf-8").strip()
    Path(tmp).unlink(missing_ok=True)
    return text if text != placeholder.strip() else ""


def _editor_cmd(editor, path):
    base = os.path.basename(editor).lower().replace(".cmd", "").replace(".exe", "")
    if base == "code":
        return [editor, "--wait", path]
    return [editor, path]


# ---- Index helpers ----

_INDEX_CACHE = None


def _load_index():
    global _INDEX_CACHE
    if _INDEX_CACHE is None:
        from index.store import load_index
        _INDEX_CACHE = load_index()
        if _INDEX_CACHE is None:
            raise SystemExit(f"No index found. Run: {config.COMMAND} index")
    return _INDEX_CACHE


def _base_vectors():
    idx = _load_index()
    return {r["base"]: v for r, v in zip(idx["records"], idx["vectors"])}


def _attach_briefs(selected):
    by_base = {r["base"]: r for r in _load_index()["records"]}
    return [dict(by_base.get(w["base"], {}), **w) for w in selected]


def _dedupe(records):
    seen, out = set(), []
    for r in records:
        if r["base"] not in seen:
            seen.add(r["base"])
            out.append(r)
    return out


def _work_key(authors, title):
    return f"{(authors or '').strip().lower()} - {(title or '').strip().lower()}"


def _parse_map_threads(path):
    """Parse (thread_name, [work_key,...]) tuples from a corpus_map_*.md file."""
    text = path.read_text(encoding="utf-8", errors="replace")
    threads = []
    cur_name, cur_keys, in_works = None, [], False
    for line in text.splitlines():
        h = re.match(r"^##\s+\d+\.\s+(.*)", line)
        if h:
            if cur_name:
                threads.append((cur_name, cur_keys))
            cur_name, cur_keys, in_works = h.group(1).strip(), [], False
            continue
        if line.startswith("## "):     # outliers / non-numbered section ends threads
            if cur_name:
                threads.append((cur_name, cur_keys))
            cur_name, cur_keys, in_works = None, [], False
            continue
        if cur_name and line.startswith("**Works"):
            in_works = True
            continue
        if cur_name and line.startswith("**"):
            in_works = False
        if cur_name and in_works:
            m = re.match(r"^-\s+(.*?)\s+[-\u2014]\s+(.*)$", line)
            if m:
                cur_keys.append(_work_key(m.group(1), m.group(2)))
    if cur_name:
        threads.append((cur_name, cur_keys))
    return [(n, k) for n, k in threads if k]


# ---- Output ----

def _write_review(text, selected, job, file_name):
    """Write the review with the works it drew on, numbered when cited by number, and their stems in a .json of the same name."""
    out = config.OUTPUT_DIR / file_name
    sig = job["debates"]["sig"] if job["debates"] else {}
    rows = []
    for w in selected:
        line = f"- {w['name']}"
        if job["cite"] == "numbered":
            line = f"- [{w['number']}] {w['name']}"
        if w["base"] in sig and sig[w["base"]]["cited_by_count"] is not None:
            line += f" ({sig[w['base']]['cited_by_count']} cites)"
        rows.append(line)
    footer = "\n\n---\n\n## Works drawn on\n\n" + "\n".join(rows) + "\n"
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(text + footer, encoding="utf-8")
    bases = [w["base"] for w in selected]
    out.with_suffix(".json").write_text(json.dumps({"works": bases}, indent=2), encoding="utf-8")
    return out
