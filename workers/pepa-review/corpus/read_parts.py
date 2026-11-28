"""Read each paper's brief, paragraph rundown, quotes or prepared text, whole or as the passages closest to a question.
Ask, review and gaps give this reading to the model."""
import string

import config
from cli import ui
from paper_names import paper_name

PARTS = (
    "brief",
    "rundown",
    "quotes",
    "text",
)
PART_PREFIXES = {
    "brief": "sum",
    "rundown": "para",
    "quotes": "quote",
    "text": "text",
}
PART_HEADINGS = {
    "brief": "Brief",
    "rundown": "Paragraph by paragraph",
    "quotes": "Quotes",
    "text": "Full text",
}
PASSAGE_PARTS = (
    "rundown",
    "text",
)
PUNCTUATION = string.punctuation + "\u201c\u201d\u2018\u2019"
ESTIMATE_SAMPLE = 50


def parse_parts(raw):
    """The parts named in a comma list such as "brief,quotes", each checked against PARTS."""
    parts = []
    for word in raw.split(","):
        part = word.strip().lower()
        if not part or part in parts:
            continue
        if part not in PARTS:
            raise SystemExit(f"--read does not know '{part}'. Use any of: {', '.join(PARTS)}.")
        parts.append(part)
    if not parts:
        raise SystemExit(f"--read names no part. Use any of: {', '.join(PARTS)}.")
    return parts


def part_file(base, part):
    """Where one part of a paper lives: pepa-sum's sum_, para_ and quote_ files, or pepa-prep's text_ file."""
    file_name = f"{PART_PREFIXES[part]}_{base}.md"
    if part == "text":
        return config.TEXT_DIR / file_name
    return config.corpus_dir() / file_name


def read_part(base, part):
    """One part of a paper as text, without the first line pepa-sum writes to name its source; "" when the paper lacks it."""
    path = part_file(base, part)
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    if part != "text":
        text = text.partition("\n")[2]
    return text.strip()


def words_of(text):
    """The lower-case words of a text, without the punctuation around them."""
    words = []
    for word in text.lower().split():
        word = word.strip(PUNCTUATION)
        if word:
            words.append(word)
    return words


def passages_of(text, part):
    """A part cut into passages: one line per paragraph in a rundown, one paragraph per blank-line block in a text."""
    pieces = text.split("\n\n")
    if part == "rundown":
        pieces = text.splitlines()
    passages = []
    for piece in pieces:
        if piece.strip():
            passages.append(piece.strip())
    return passages


def closest_passages(text, part, question, count):
    """The count passages of a part that share the most words with the question, scored by BM25, kept in reading order."""
    try:
        from rank_bm25 import BM25Okapi
    except ImportError:
        raise SystemExit("Reading passages needs rank-bm25. Run: pip install -r requirements.txt")
    passages = passages_of(text, part)
    if len(passages) <= count:
        return text
    passage_words = []
    for passage in passages:
        passage_words.append(words_of(passage))
    scores = BM25Okapi(passage_words).get_scores(words_of(question))
    ranked = sorted(range(len(passages)), key=lambda position: scores[position], reverse=True)
    chosen = []
    for position in sorted(ranked[:count]):
        chosen.append(passages[position])
    return "\n\n".join(chosen)


def read_paper(base, how):
    """Read one paper as the parts asked for, each under its own heading.

    Args:
        base: the paper's file-name stem.
        how: dict with "parts", "question", "passages" (0 reads rundown and text whole) and
            "brief_chars" (None reads the whole brief).

    Returns:
        dict with "base", "name", "text", and "missing", the parts this paper lacks.
    """
    sections = []
    missing = []
    for part in how["parts"]:
        text = read_part(base, part)
        if not text:
            missing.append(part)
            continue
        if part in PASSAGE_PARTS and how["passages"]:
            text = closest_passages(text, part, how["question"], how["passages"])
        if part == "brief" and how["brief_chars"]:
            text = text[:how["brief_chars"]]
        sections.append(f"{PART_HEADINGS[part]}:\n{text}")
    return {"base": base, "name": paper_name(base), "text": "\n\n".join(sections), "missing": missing}


def read_papers(bases, how):
    """Read every paper named, none dropped, numbering them from 1 in the order given.

    Returns:
        dict with "papers", read_paper's dict for each paper plus its "number", and "missing",
        one "stem: part" line for every part a paper lacks.
    """
    papers = []
    missing = []
    for number, base in enumerate(bases, start=1):
        paper = read_paper(base, how)
        paper["number"] = number
        papers.append(paper)
        for part in paper["missing"]:
            missing.append(f"{base}: {part}")
    return {"papers": papers, "missing": missing}


def report_reading(reading):
    """Log each paper read by its name, and every part it lacks."""
    total = len(reading["papers"])
    for paper in reading["papers"]:
        ui.info(f"[{paper['number']}/{total}] {paper['name']}")
        for part in paper["missing"]:
            ui.warn(f"{paper['name']}: no {PART_HEADINGS[part].lower()}, skipped")


def reading_chars(reading):
    """How many characters a reading adds to a prompt, headings included."""
    total = 0
    for paper in reading["papers"]:
        total += len(paper["name"]) + len(paper["text"])
    return total


def library_bases():
    """Every paper pepa-sum has summarised, by file-name stem."""
    from corpus.load import load_corpus
    bases = []
    for entry in load_corpus():
        bases.append(entry["base"])
    return bases


def mean_reading_chars(how):
    """The mean characters one library paper's reading adds, from up to ESTIMATE_SAMPLE papers spread over the library."""
    bases = library_bases()
    if not bases:
        return 0
    step = max(1, len(bases) // ESTIMATE_SAMPLE)
    sample = bases[::step]
    return reading_chars(read_papers(sample, how)) // len(sample)
