"""BM25 keyword search over the summaries and the prepared full text, shared by manage.py and the Flask API."""
import re
import sqlite3
from pathlib import Path

from index.schema import ensure_schema
from paper_names import paper_name

# User-facing query prefixes -> real FTS5 column names. FTS5 natively supports
# `column:term` filters (applying to the single term that follows), so this is
# just an alias rewrite: the rest of the query's implicit-AND grammar handles
# combining a field filter with ordinary free-text terms, e.g.
# "lit:foucault author:aaker brand" -> "literature:foucault authors_raw:aaker AND brand".
_FIELD_ALIASES = {
    "author": "authors_raw",
    "title": "title",
    "context": "question_context",   # pepa-sum "Question & context"
    "empirical": "empirical_context",  # pepa-sum "Empirical context"
    "lit": "literature",             # pepa-sum "Literature drawn on"
    "methods": "methods",
    "arguments": "arguments",
    "conclusions": "conclusions",    # pepa-sum "Key conclusions"
    "discussion": "discussion",      # pepa-sum "Discussion items"
}
_FIELD_TOKEN_RE = re.compile(r"\b(" + "|".join(_FIELD_ALIASES) + r"):(\S+)")
# The words the full-text engine reads as operators when written in capitals; every other word is quoted.
_FTS_OPERATORS = [
    "AND",
    "OR",
    "NOT",
]

# Column order/count must match documents_fts (index/schema.py) for bm25()
# weights and snippet()'s column index to line up.
_BM25_WEIGHTS = "5.0, 2.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0"
DEFAULT_LIMIT = 20

SUMMARY_THEN_FULL_TEXT = f"""
WITH summary AS (
    SELECT rowid AS id,
           bm25(documents_fts, {_BM25_WEIGHTS}) AS score,
           snippet(documents_fts, -1, '[', ']', ' ... ', 12) AS snippet
    FROM documents_fts
    WHERE documents_fts MATCH ?
),
full_text AS (
    SELECT d.id, bm25(bodies_fts) AS score
    FROM bodies_fts
    JOIN documents d ON d.body_rowid = bodies_fts.rowid
    WHERE bodies_fts MATCH ?
)
SELECT d.id, d.stem, d.chapter, d.title, d.authors_raw, d.text_path, d.sum_path, found.score, found.snippet
FROM (
    SELECT id, score, snippet, 0 AS tier FROM summary
    UNION ALL
    SELECT id, score, '' AS snippet, 1 AS tier FROM full_text WHERE id NOT IN (SELECT id FROM summary)
) AS found
JOIN documents d ON d.id = found.id
ORDER BY found.tier, found.score
LIMIT ? OFFSET ?
"""

COUNT_SUMMARY_OR_FULL_TEXT = """
SELECT COUNT(*) FROM (
    SELECT rowid AS id FROM documents_fts WHERE documents_fts MATCH ?
    UNION
    SELECT d.id FROM bodies_fts
    JOIN documents d ON d.body_rowid = bodies_fts.rowid
    WHERE bodies_fts MATCH ?
)
"""


def _fts_string(word: str) -> str:
    """A word as a quoted full-text string; a trailing * stays outside the quotes, so it still finds every word starting so."""
    star = ""
    if word.endswith("*"):
        star = "*"
    inner = word.rstrip("*").replace('"', '""')
    if not inner:
        return ""
    return f'"{inner}"{star}'


def _fts_word(word: str) -> str:
    """One typed word as the full-text engine reads it safely: a field filter keeps its field, AND, OR and NOT stay
    operators, and anything else is quoted, so a hyphen, apostrophe or question mark counts as part of the word."""
    if word in _FTS_OPERATORS:
        return word
    field, colon, term = word.partition(":")
    if not colon or field not in _FIELD_ALIASES:
        return _fts_string(word)
    column = _FIELD_ALIASES[field]
    if not term:
        return column + ":"
    return column + ":" + _fts_string(term)


def _fts_query(text: str) -> str:
    """The typed query rewritten for the full-text engine: the words outside double quotes one by one, each quoted
    phrase as one string, as in lit:foucault "brand community" e-commerce."""
    parts = []
    for number, piece in enumerate(text.split('"')):
        inside_quotes = number % 2 == 1
        if inside_quotes:
            parts.append(_fts_string(piece.strip()))
            continue
        for word in piece.split():
            parts.append(_fts_word(word))
    return " ".join(part for part in parts if part)


def _match_expr(text: str, author: str | None) -> str:
    parts = []
    if text.strip():
        parts.append(_fts_query(text))
    if author:
        parts.append("authors_raw:" + _fts_string(author))
    return " AND ".join(p for p in parts if p)


def _open(db_path):
    """The reader's database, made with its empty tables when nothing is indexed yet, so a search finds nothing
    instead of failing."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    ensure_schema(conn)
    return conn


def _plain_words(text: str, author: str | None) -> bool:
    """True when a query is free text only: the full-text index has no fields to filter on."""
    return bool(text.strip()) and not author and not _FIELD_TOKEN_RE.search(text)


def _has_full_text(conn) -> bool:
    """True when the index holds the full-text table; an index not yet rebuilt has the summaries only."""
    found = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'bodies_fts'").fetchone()
    return found is not None


def _result(row, score=None, snippet=""):
    return {
        "id": row["id"],
        "stem": row["stem"],
        "name": paper_name(row["stem"]),
        "chapter": row["chapter"],
        "title": row["title"],
        "authors_raw": row["authors_raw"],
        "has_text": bool(row["text_path"]),
        "has_sum": bool(row["sum_path"]),
        "text_path": row["text_path"],
        "sum_path": row["sum_path"],
        "snippet": snippet,
        "score": score,
    }


def count(db_path, query: str = "", author: str | None = None) -> int:
    """Total rows matching `query`/`author`, ignoring `limit`/`offset`, for pagination."""
    conn = _open(db_path)
    try:
        match_expr = _match_expr(query or "", author)
        if _plain_words(query or "", author) and _has_full_text(conn):
            row = conn.execute(COUNT_SUMMARY_OR_FULL_TEXT, (match_expr, match_expr)).fetchone()
        elif match_expr:
            row = conn.execute(
                "SELECT COUNT(*) FROM documents_fts WHERE documents_fts MATCH ?",
                (match_expr,),
            ).fetchone()
        else:
            row = conn.execute("SELECT COUNT(*) FROM documents").fetchone()
        return row[0]
    finally:
        conn.close()


def search(db_path, query: str = "", author: str | None = None,
           limit: int = DEFAULT_LIMIT, offset: int = 0) -> list[dict]:
    """Rank documents by BM25 relevance to `query`, optionally filtered by author.

    Args:
        db_path: Path to the reader.db SQLite file.
        query: Free-text query. Supports field-scoped tokens (FTS5 column
            filters under the hood): `author:`, `title:`, `context:`,
            `empirical:`, `lit:`, `methods:`, `arguments:`, `conclusions:`,
            `discussion:`, combinable with free text and each other, e.g.
            `lit:foucault author:aaker brand`.
        author: Explicit author filter, ANDed with any inline `author:` token.
        limit: Maximum number of rows to return.
        offset: Rows to skip, for paging past `limit` (see `count()` for the total).

    Returns:
        Result dicts ordered most-relevant first; for a free-text query, papers that match
        only in their prepared full text follow every summary match. `score` is the raw FTS5
        bm25() value (lower = more relevant), not a 0-1 similarity: it is
        None for the no-query browse path, which instead sorts by title.

    Raises:
        sqlite3.OperationalError: if the free-text query is not valid FTS5
            MATCH syntax.
    """
    conn = _open(db_path)
    try:
        match_expr = _match_expr(query or "", author)
        if _plain_words(query or "", author) and _has_full_text(conn):
            rows = conn.execute(SUMMARY_THEN_FULL_TEXT, (match_expr, match_expr, limit, offset)).fetchall()
            return [_result(r, r["score"], r["snippet"]) for r in rows]
        if match_expr:
            rows = conn.execute(
                f"""
                SELECT d.id, d.stem, d.chapter, d.title, d.authors_raw, d.text_path, d.sum_path,
                       bm25(documents_fts, {_BM25_WEIGHTS}) AS score,
                       snippet(documents_fts, -1, '[', ']', ' ... ', 12) AS snippet
                FROM documents_fts
                JOIN documents d ON d.id = documents_fts.rowid
                WHERE documents_fts MATCH ?
                ORDER BY score
                LIMIT ? OFFSET ?
                """,
                (match_expr, limit, offset),
            ).fetchall()
            return [_result(r, r["score"], r["snippet"]) for r in rows]

        rows = conn.execute(
            "SELECT id, stem, chapter, title, authors_raw, text_path, sum_path FROM documents "
            "ORDER BY title LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return [_result(r) for r in rows]
    finally:
        conn.close()


def list_stems(list_file):
    """The paper names in a list file: one per line, blank lines and # comments skipped."""
    path = Path(list_file)
    if not path.is_file():
        raise SystemExit(f"No list file at {list_file}")
    stems = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            stems.add(line)
    return stems


def search_in_list(db_path, query, stems, author=None):
    """Every result that is a paper named in `stems`, ranked as `search` ranks them; a chapter is named `<book>_<number>`."""
    everything = search(db_path, query, author=author, limit=-1)
    kept = []
    for row in everything:
        chapter_name = f"{row['stem']}_{row['chapter']}" if row["chapter"] else None
        if row["stem"] in stems or chapter_name in stems:
            kept.append(row)
    return kept
