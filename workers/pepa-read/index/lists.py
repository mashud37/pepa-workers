"""Manage named literature lists on top of the read-only search index.
Entries name their paper by stem and chapter, so they outlive every reindex.
"""
import time

from paper_names import paper_name

SAME_PAPER = "d.stem = li.stem AND IFNULL(d.chapter, '') = li.chapter"


class DuplicateListName(Exception):
    pass


def list_summaries(conn):
    """Return [{id, name, count}, ...] ordered by name."""
    rows = conn.execute(
        "SELECT l.id, l.name, COUNT(d.id) AS count "
        "FROM lists l LEFT JOIN list_items li ON li.list_id = l.id "
        f"LEFT JOIN documents d ON {SAME_PAPER} "
        "GROUP BY l.id ORDER BY l.name COLLATE NOCASE"
    ).fetchall()
    return [{"id": r[0], "name": r[1], "count": r[2]} for r in rows]


def get_list_by_name(conn, name):
    return conn.execute("SELECT id, name FROM lists WHERE name = ?", (name,)).fetchone()


def get_list_by_id(conn, list_id):
    return conn.execute("SELECT id, name FROM lists WHERE id = ?", (list_id,)).fetchone()


def create_list(conn, name):
    name = name.strip()
    if not name:
        raise ValueError("list name cannot be blank")
    if get_list_by_name(conn, name):
        raise DuplicateListName(f"a list named '{name}' already exists")
    cur = conn.execute(
        "INSERT INTO lists (name, created_at) VALUES (?, ?)", (name, time.time())
    )
    conn.commit()
    return cur.lastrowid


def rename_list(conn, list_id, name):
    name = name.strip()
    if not name:
        raise ValueError("list name cannot be blank")
    existing = get_list_by_name(conn, name)
    if existing and existing[0] != list_id:
        raise DuplicateListName(f"a list named '{name}' already exists")
    conn.execute("UPDATE lists SET name = ? WHERE id = ?", (name, list_id))
    conn.commit()


def delete_list(conn, list_id):
    conn.execute("DELETE FROM list_items WHERE list_id = ?", (list_id,))
    conn.execute("DELETE FROM lists WHERE id = ?", (list_id,))
    conn.commit()


def add_item(conn, list_id, doc_id):
    """Put the paper of one search result in a list, by its stem and chapter."""
    conn.execute(
        "INSERT OR IGNORE INTO list_items (list_id, stem, chapter, added_at) "
        "SELECT ?, stem, IFNULL(chapter, ''), ? FROM documents WHERE id = ?",
        (list_id, time.time(), doc_id),
    )
    conn.commit()


def remove_item(conn, list_id, doc_id):
    """Take the paper of one search result out of a list."""
    paper = conn.execute("SELECT stem, IFNULL(chapter, '') FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if paper is None:
        return
    conn.execute(
        "DELETE FROM list_items WHERE list_id = ? AND stem = ? AND chapter = ?",
        (list_id, paper[0], paper[1]),
    )
    conn.commit()


def list_items(conn, list_id):
    """Return the documents in a list, in the same shape as a search result row."""
    rows = conn.execute(
        "SELECT d.id, d.stem, d.title, d.authors_raw, d.text_path, d.sum_path "
        f"FROM list_items li JOIN documents d ON {SAME_PAPER} "
        "WHERE li.list_id = ? ORDER BY li.added_at",
        (list_id,),
    ).fetchall()
    return [
        {
            "id": r[0],
            "stem": r[1],
            "name": paper_name(r[1]),
            "title": r[2],
            "authors_raw": r[3],
            "has_text": bool(r[4]),
            "has_sum": bool(r[5]),
            "text_path": r[4],
            "sum_path": r[5],
            "snippet": "",
            "score": None,
        }
        for r in rows
    ]


def memberships_for(conn, doc_ids):
    """Return {document_id: [list_id, ...]} for the given ids, for annotating search results."""
    if not doc_ids:
        return {}
    placeholders = ", ".join("?" * len(doc_ids))
    rows = conn.execute(
        f"SELECT d.id, li.list_id FROM documents d JOIN list_items li ON {SAME_PAPER} "
        f"WHERE d.id IN ({placeholders})",
        list(doc_ids),
    ).fetchall()
    out = {}
    for doc_id, list_id in rows:
        out.setdefault(doc_id, []).append(list_id)
    return out


def export_stems(conn, list_id):
    """Return the sorted, deduplicated `stem` values of a list's documents."""
    rows = conn.execute(
        "SELECT DISTINCT d.stem FROM list_items li "
        f"JOIN documents d ON {SAME_PAPER} "
        "WHERE li.list_id = ? ORDER BY d.stem",
        (list_id,),
    ).fetchall()
    return [r[0] for r in rows]
