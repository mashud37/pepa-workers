"""Split a book into chapters from a verified outline, a printed table of contents,
or a heading pattern.
"""
import re
import statistics
from pathlib import Path

from . import anchor, pdf, shape, toc
from .text import _is_heading, norm, render, strip_references

_CHAPTER_HEADING_RE = re.compile(
    r"^\s*#*\s*(?:chapter|kapitel|part|teil)\s+(?:\d{1,3}|[ivxlcdm]+|"
    + toc._NUM_WORDS + r")\b",
    re.IGNORECASE,
)
_MIN_CHAPTER_CHARS = shape._MIN_CHAPTER_CHARS
_MIN_ACCEPT = 0.50
_FULL_ACCEPT = 0.70
# A top-level outline entry longer than this, with entries inside it, is a part holding chapters.
_PART_PAGES = 60
_DEFAULT_TOC_WORDS = ("contents", "table of contents", "inhalt", "inhaltsverzeichnis")


def _toc_words(cfg: dict) -> set:
    return {w.casefold() for w in cfg.get("toc_headings", _DEFAULT_TOC_WORDS)}


def outline_candidates(doc) -> dict:
    try:
        raw = pdf.outline(doc)
    except Exception:
        raw = None
    levels: dict = {}
    for level, title, page in raw or []:
        if page >= 1:
            levels.setdefault(level, []).append({"title": norm(title), "page": page - 1})
    return levels


def kept_candidates(cands: list, cfg: dict) -> list:
    """The candidate chapter starts not on a page the user left out, since a left-out page opens no chapter."""
    left_out = cfg.get("marked_pages", {}).get("left_out", set())
    return [cand for cand in cands if cand["page"] is None or cand["page"] not in left_out]


def parts_with_chapters(levels: dict, page_count: int) -> list:
    """The outline's parts and the chapters inside them as one list, or [] when its top level holds no parts.

    A part's divider page stays a unit of its own, as a reader marks it, and so does every top-level entry
    without chapters inside, such as an introduction.
    """
    tops = sorted(levels.get(1, []), key=lambda cand: cand["page"])
    inner = sorted(levels.get(2, []), key=lambda cand: cand["page"])
    if len(tops) < 2 or len(inner) < 2:
        return []
    ends = [cand["page"] for cand in tops[1:]] + [page_count]
    has_parts = False
    for top, end in zip(tops, ends):
        inside = [cand for cand in inner if top["page"] < cand["page"] < end]
        if end - top["page"] > _PART_PAGES and inside:
            has_parts = True
    if not has_parts:
        return []
    by_page = {}
    for cand in tops + inner:
        by_page.setdefault(cand["page"], cand)
    return [by_page[page] for page in sorted(by_page)]


def _outline_results(doc, index: list, page_count: int, cfg: dict) -> list:
    levels = outline_candidates(doc)
    nested = parts_with_chapters(levels, page_count)
    if nested:
        levels = dict(levels)
        levels[1] = nested
    choices = sorted(levels.items())
    results = []
    for level, every_cand in choices:
        cands = kept_candidates(every_cand, cfg)
        if not 2 <= len(cands) <= 2 * cfg.get("max_chapters", 80):
            continue
        verified = anchor.verify(cands, index)
        bounds, frac = verified["bounds"], verified["verified_fraction"]
        if shape.plausible(bounds, page_count, cfg)["ok"]:
            results.append((frac, "outline", bounds, None, level))
    return results


def _toc_results(doc, pages: list, entries: list, index: list, cfg: dict) -> list:
    """Candidate chapter lists from the printed contents; its parts alone are tried when the full list does not verify."""
    chap = [e for e in entries if e["level"] <= 1 and not e["roman"]]
    if len(chap) < 2:
        return []
    offsets = []
    for off in (toc.folio_offset(pages), toc.label_offset(doc, entries),
                anchor.derive_offset(chap, index)):
        if off is not None and off not in offsets:
            offsets.append(off)
    results = _toc_list_results(pages, chap, index, offsets, cfg)
    accepted = [result for result in results if result[0] >= _MIN_ACCEPT]
    parts = [e for e in entries if e["level"] == 0 and not e["roman"]]
    if not accepted and len(parts) >= 2:
        results = results + _toc_list_results(pages, parts, index, offsets, cfg)
    return results


def _toc_list_results(pages: list, wanted: list, index: list, offsets: list, cfg: dict) -> list:
    """One candidate per page offset for a list of contents entries, verified against the headings in the text."""
    results = []
    for off in offsets or [None]:
        cands = [{"title": e["title"],
                  "page": e["no"] + off if off is not None and not e["roman"] else None}
                 for e in wanted]
        cands = kept_candidates(cands, cfg)
        verified = anchor.verify(cands, index)
        bounds, frac = verified["bounds"], verified["verified_fraction"]
        if shape.plausible(bounds, len(pages), cfg)["ok"]:
            results.append((frac, "toc", bounds, off, 1))
    return results


def _rank(result: tuple, page_count: int) -> dict:  # lint-style: ignore FN004
    """How a candidate list of chapters ranks; between equals, the publisher's own outline beats a parsed contents page."""
    frac, strategy, bounds, _, level = result
    median_span = statistics.median(shape.spans(bounds, page_count))
    return {
        "full_accept": frac >= _FULL_ACCEPT,
        "good_span": 6 <= median_span <= 70,
        "neg_level": -level,
        "from_outline": strategy == "outline",
        "frac": frac,
    }


def detect_chapters(doc, pages: list, dims: list, stats: dict,
                    cfg: dict) -> dict:
    """Locate chapter boundaries as page indices; the strategy drives the output path.

    Args:
        doc: Open pypdfium2 document.
        pages: Per-page line blocks from doc_lines().
        dims: Per-page (width, height) from doc_dims().
        stats: {"body", "heads", "lh"} from doc_stats().
        cfg: Loaded config dict; optional "marked_pages" holds the user's 0-based "left_out" and "contents" pages.

    Returns:
        {"bounds", "meta"}: bounds as [{"title", "page"}] with 0-based start
        pages, meta = {"strategy", "verified", "offset", "notes"} where strategy
        is "outline" | "toc" | "regex" | "none".
    """
    page_count = len(pages)
    marked = cfg.get("marked_pages", {"left_out": set(), "contents": []})
    index = anchor.heading_index(pages, dims, stats)
    index = [c for c in index if c["page"] not in marked["left_out"]]
    widths = [d[0] for d in dims]
    if marked["contents"]:
        toc_rng = range(marked["contents"][0], marked["contents"][-1] + 1)
    else:
        toc_rng = toc.find_toc(pages, widths, _toc_words(cfg))
    entries = toc.parse_entries(pages, toc_rng, widths, _toc_words(cfg)) if toc_rng else []
    if toc_rng is not None:
        index = [c for c in index if c["page"] not in toc_rng]

    results = _outline_results(doc, index, page_count, cfg)
    results += _toc_results(doc, pages, entries, index, cfg)
    results.sort(key=lambda r: tuple(_rank(r, page_count).values()), reverse=True)
    if results and results[0][0] >= _MIN_ACCEPT:
        frac, strategy, bounds, off, _ = results[0]
        drop_pages = set(toc_rng or ()) | toc.find_lists(pages, widths)
        repaired = shape.repair(bounds, pages, drop_pages)
        bounds, notes = repaired["bounds"], repaired["notes"]
        if len(bounds) >= 2:
            notes += shape.diagnose(bounds, page_count)
            return {
                "bounds": bounds,
                "meta": {
                    "strategy": strategy,
                    "verified": frac,
                    "offset": off,
                    "notes": notes,
                },
            }

    bounds = _regex_boundaries(pages, stats)
    if bounds:
        return {
            "bounds": bounds,
            "meta": {
                "strategy": "regex",
                "verified": None,
                "offset": None,
                "notes": shape.diagnose(bounds, page_count),
            },
        }
    return {"bounds": [], "meta": {"strategy": "none", "verified": None, "offset": None, "notes": []}}


def _is_regex_boundary(ln: dict, stats: dict) -> bool:
    t = norm(ln["text"])
    return (_is_heading(ln, stats["body"], stats["heads"]) and len(t.split()) <= 8
            and bool(_CHAPTER_HEADING_RE.match(t)))


def _regex_boundaries(pages: list, stats: dict) -> list:
    bounds: list = []
    chars = 0
    lines = []
    for pno, page in enumerate(pages):
        for block in page:
            for ln in block:
                lines.append((pno, ln))
    for pno, ln in lines:
        if _is_regex_boundary(ln, stats):
            if not bounds or chars >= _MIN_CHAPTER_CHARS:
                bounds.append({"title": norm(ln["text"]), "page": pno})
                chars = 0
        else:
            chars += len(norm(ln["text"]))
    return bounds if len(bounds) >= 2 else []


def _is_chapter_heading(el: tuple) -> bool:
    if el[0] != "heading":
        return False
    t = el[2].strip()
    return len(t.split()) <= 8 and bool(_CHAPTER_HEADING_RE.match(t))


def split_into_chapters(elements: list) -> list:
    if sum(1 for el in elements if _is_chapter_heading(el)) < 2:
        return [elements]
    chapters, current = [], []
    for el in elements:
        should_split = False
        if _is_chapter_heading(el) and current:
            chars = sum(len(t) for k, _, t in current if k == "para")
            should_split = chars >= _MIN_CHAPTER_CHARS
        if should_split:
            chapters.append(current)
            current = [el]
        else:
            current.append(el)
    if current:
        chapters.append(current)
    return chapters


def write_chapters(stem: str, out_dir: Path, chapters: list) -> str:
    width = max(2, len(str(len(chapters))))
    for i, elements in enumerate(chapters, 1):
        md = strip_references(render(elements))
        (out_dir / f"text_{stem}_{i:0{width}d}.md").write_text(md, encoding="utf-8")
    if len(chapters) == 1:
        return "one chapter file"
    return f"{len(chapters)} chapter files"
