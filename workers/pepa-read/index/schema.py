"""Define the SQLite schema: one row per (stem, chapter) document, FTS5 search over each section and the full text, and literature lists kept by paper name.
"""
import sqlite3
import time
from pathlib import Path

from index.scan import SECTION_FIELDS

SCHEMA_VERSION = 2

CREATE_DOCUMENTS = f"""
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    stem TEXT NOT NULL,
    chapter TEXT,
    title TEXT,
    authors_raw TEXT,
    {", ".join(f"{f} TEXT" for f in SECTION_FIELDS)},
    text_path TEXT,
    sum_path TEXT,
    text_mtime REAL,
    sum_mtime REAL,
    indexed_at REAL,
    body_rowid INTEGER,
    UNIQUE(stem, chapter)
)
"""

CREATE_FTS = f"""
CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
    title, authors_raw, {", ".join(SECTION_FIELDS)},
    content='documents', content_rowid='id'
)
"""

CREATE_BODIES_FTS = """
CREATE VIRTUAL TABLE IF NOT EXISTS bodies_fts USING fts5(body, content='')
"""

CREATE_LISTS = """
CREATE TABLE IF NOT EXISTS lists (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    created_at REAL
)
"""

# A whole book has no chapter; it is stored as '' because SQLite never treats two NULLs as the same key.
CREATE_LIST_ITEMS = """
CREATE TABLE IF NOT EXISTS list_items (
    list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
    stem TEXT NOT NULL,
    chapter TEXT NOT NULL DEFAULT '',
    added_at REAL,
    PRIMARY KEY (list_id, stem, chapter)
)
"""

MOVE_LIST_ITEMS = """
INSERT OR IGNORE INTO list_items (list_id, stem, chapter, added_at)
SELECT old.list_id, d.stem, IFNULL(d.chapter, ''), old.added_at
FROM list_items_by_row old JOIN documents d ON d.id = old.document_id
"""


def column_names(conn, table):
    """The column names of one table, or an empty list when the table does not exist."""
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def keep_copy(conn):
    """Save a dated copy of the whole database beside it before an upgrade changes it, and return its path.

    Raises:
        SystemExit: the copy could not be written, so nothing is changed.
    """
    database = Path(conn.execute("PRAGMA database_list").fetchone()[2])
    stamp = time.strftime("%Y-%m-%d-%H%M%S")
    copy = database.with_name(f"{database.stem}-before-upgrade-{stamp}{database.suffix}")
    number = 1
    while copy.exists():
        number += 1
        copy = database.with_name(f"{database.stem}-before-upgrade-{stamp}-{number}{database.suffix}")
    conn.commit()
    try:
        conn.execute("VACUUM INTO ?", (str(copy),))
    except sqlite3.Error as error:
        raise SystemExit(f"The index needs an upgrade, but no copy of it could be saved first, so it was left as it is: {error}")
    return copy


def move_lists_to_names(conn):
    """Rewrite each list entry from the document's row number to its paper name and chapter, which survive a reindex."""
    conn.execute("ALTER TABLE list_items RENAME TO list_items_by_row")
    conn.execute(CREATE_LIST_ITEMS)
    conn.execute(MOVE_LIST_ITEMS)
    conn.execute("DROP TABLE list_items_by_row")
    conn.commit()


def ensure_schema(conn) -> bool:
    """Create the schema, upgrading an older one after saving a copy of it.

    Lists stored by row number move to paper names first, so dropping the documents of an older
    SCHEMA_VERSION leaves them whole; those documents are rebuilt from the prepared and summarised files.

    Returns:
        True when the documents were dropped, so the caller can say a full reindex follows.
    """
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    lists_by_row = "document_id" in column_names(conn, "list_items")
    drops_documents = 0 < version < SCHEMA_VERSION
    if lists_by_row or drops_documents:
        keep_copy(conn)
    if lists_by_row:
        move_lists_to_names(conn)
    if version < SCHEMA_VERSION:
        conn.execute("DROP TABLE IF EXISTS documents_fts")
        conn.execute("DROP TABLE IF EXISTS bodies_fts")
        conn.execute("DROP TABLE IF EXISTS documents")
        conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    conn.execute(CREATE_DOCUMENTS)
    conn.execute(CREATE_FTS)
    conn.execute(CREATE_BODIES_FTS)
    if "body_rowid" not in column_names(conn, "documents"):
        conn.execute("ALTER TABLE documents ADD COLUMN body_rowid INTEGER")
    conn.execute("CREATE INDEX IF NOT EXISTS documents_body ON documents(body_rowid)")
    conn.execute(CREATE_LISTS)
    conn.execute(CREATE_LIST_ITEMS)
    conn.commit()
    return drops_documents
