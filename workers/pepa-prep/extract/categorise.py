"""Scan PDFs and determine their extraction route."""
import re
from pathlib import Path

from . import pdf
from .text import _TEXT_THRESHOLD

_SCAN_SAMPLE = 24
_CHAPTER_FILE_RE = re.compile(r"^text_(.+)_(\d+)\.md$")


def _sample_indices(n: int) -> list:
    if n <= _SCAN_SAMPLE:
        return list(range(n))
    step = (n - 1) / (_SCAN_SAMPLE - 1)
    return sorted({int(round(i * step)) for i in range(_SCAN_SAMPLE)})


def scan_one(path: Path) -> dict | None:
    """Return the page count and text-layer fraction, or None if unreadable.

    The fraction is estimated from an evenly spaced page sample, not the whole
    document: routing only needs a coarse text-layer signal.

    Returns:
        {"pages": page count, "fraction": share of sampled pages with a text layer}.
    """
    try:
        doc = pdf.open_pdf(path)
    except Exception:
        return None
    try:
        n = pdf.page_count(doc)
        if n == 0:
            return {"pages": 0, "fraction": 0.0}
        sample = _sample_indices(n)
        have = sum(1 for i in sample if len(pdf.page_text(doc, i).strip()) >= _TEXT_THRESHOLD)
    except Exception:
        return None
    finally:
        pdf.close_pdf(doc)
    return {"pages": n, "fraction": have / len(sample)}


def splits_into_chapters(pages: int, cfg: dict) -> bool:
    """True when a PDF of this many pages is split into chapters: splitting is on and it is longer than a book's threshold."""
    return bool(cfg.get("split_books")) and pages > cfg.get("book_page_threshold", 100)


def route(pages: int, fraction: float, cfg: dict) -> str:
    text_frac = 0.10
    if fraction < text_frac:
        return "ocr"
    return "book" if splits_into_chapters(pages, cfg) else "straight"


def is_chapter_of(file_name: str, stem: str, pdf_stems: set) -> bool:
    """True when an output file is a chapter of this PDF: text_Smith_02.md is one of Smith.pdf, unless a PDF
    named Smith_02 sits in the input folder too, whose own text it then is."""
    match = _CHAPTER_FILE_RE.match(file_name)
    if not match or match.group(1) != stem:
        return False
    return f"{stem}_{match.group(2)}" not in pdf_stems


def scan_existing(out_dir: Path, pdf_stems: set) -> dict:
    """Snapshot output filenames once; `pdf_stems` names every PDF in the input folder, so a paper named like a
    chapter, such as Smith_2020.pdf, is not taken for a chapter of Smith.pdf.

    Returns:
        {"names": all text_*.md filenames, "chaptered": stems that have chapter files}.
    """
    names = {p.name for p in out_dir.glob("text_*.md")}
    chaptered = set()
    for name in names:
        match = _CHAPTER_FILE_RE.match(name)
        if match and is_chapter_of(name, match.group(1), pdf_stems):
            chaptered.add(match.group(1))
    return {"names": names, "chaptered": chaptered}


def any_output(existing: dict, stem: str) -> bool:
    """True if any output file exists for this stem, regardless of route."""
    names, chaptered = existing["names"], existing["chaptered"]
    return f"text_{stem}.md" in names or stem in chaptered


def already_done(existing: dict, stem: str, file_route: str, pages: int, cfg: dict) -> bool:
    names, chaptered = existing["names"], existing["chaptered"]
    straight = f"text_{stem}.md" in names
    has_chapters = stem in chaptered
    if file_route == "straight":
        return straight
    if file_route == "book":
        return has_chapters
    return has_chapters if splits_into_chapters(pages, cfg) else straight
