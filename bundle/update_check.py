"""Make a small pepa library with the installed release, or check that a newer release installed over it kept all of it.
Run only inside Windows Sandbox by sandbox-try update.
"""
import hashlib
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

SANDBOX_USER = "WDAGUtilityAccount"
PROJECT = Path.home() / "pepa-workers"
SETTINGS_FOLDER = Path(os.environ.get("APPDATA", "")) / "pepa-workers"
TEXT_FOLDER = PROJECT / "pepa-prep" / "output" / "text"
SUMMARY_FOLDER = PROJECT / "pepa-sum" / "output"
DATABASE = PROJECT / "pepa-read" / "data" / "reader.db"
KEYS_FILE = SETTINGS_FOLDER / "keys.json"
TICKET_ID = "msgbatch_update_test"
TICKET_FILE = PROJECT / "pepa-sum" / "data" / "batches" / f"{TICKET_ID}.json"
MADE_FILE = "made.json"

PAPERS = {
    "smith_2020_power": "Power in everyday practice",
    "jones_2019_book_02": "Fields and their borders",
    "lee_2021_method": "Reading interviews slowly",
}
ADDED_LATER = "adams_2018_archive"
LISTS = {
    "Theory": [
        ["smith_2020_power", None],
        ["jones_2019_book", "02"],
    ],
    "Method": [
        ["lee_2021_method", None],
    ],
}
FIELD_LABELS = [
    "Question & context",
    "Empirical context",
    "Literature drawn on",
    "Methods",
    "Arguments",
    "Key conclusions",
    "Discussion items",
]
KEY_NAME = "update-test"
KEY_VARIABLE = "ANTHROPIC_API_KEY"
KEY_VALUE = "sk-ant-update-test-0001"

LISTS_PROGRAM = """
import json, sqlite3, sys
import config
from index import lists
wanted = json.loads(sys.argv[1])
conn = sqlite3.connect(config.DB_PATH)
for name, stems in wanted.items():
    list_id = lists.create_list(conn, name)
    for stem, chapter in stems:
        found = conn.execute("SELECT id FROM documents WHERE stem = ? AND chapter IS ?", (stem, chapter)).fetchone()
        lists.add_item(conn, list_id, found[0])
conn.close()
"""
KEY_PROGRAM = """
import sys
from web import keys
keys.add_key(sys.argv[1], sys.argv[2], sys.argv[3], True)
"""


# ---- Running the installed release ----

def refuse_outside_sandbox():
    """Stop unless this runs as Windows Sandbox's own account, so no real library can ever be touched."""
    if os.environ.get("USERNAME") != SANDBOX_USER:
        raise SystemExit("update_check.py makes and deletes files in ~/pepa-workers, so it runs only inside Windows Sandbox.")


def run(command):
    """Run one installed command and return what happened as a row."""
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    said = (done.stdout + done.stderr).strip().splitlines()
    return {
        "command": " ".join(command),
        "exit": done.returncode,
        "said": said[-1][:120] if said else "",
        "output": done.stdout,
    }


def run_in_app(app_name, program, arguments):
    """Run a few lines of Python inside one installed app's folder, with its own code, as the release itself would."""
    package = Path(importlib.util.find_spec("pepa_workers").origin).parent
    environment = dict(os.environ, PEPA_PROJECT=str(PROJECT))
    command = [sys.executable, "-c", program, *arguments]
    done = subprocess.run(command, cwd=package / "apps" / app_name, env=environment, capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(f"Could not make the library in {app_name}: {done.stderr.strip()}")


def fingerprint(path):
    """The SHA-256 of a file's bytes, or "missing"."""
    if not path.exists():
        return "missing"
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---- Make ----

def summary_text(stem, title):
    """A filled brief in the shape pepa-sum writes: the ## title, then one bold label per field."""
    lines = [f"sum_{stem}.md", "", f"## {title}", ""]
    for label in FIELD_LABELS:
        lines.append(f"**{label}:** What {stem} says about {label.lower()}.")
        lines.append("")
    return "\n".join(lines)


def write_papers():
    """Write each paper's prepared text and its three summary files, and return every path written."""
    TEXT_FOLDER.mkdir(parents=True, exist_ok=True)
    SUMMARY_FOLDER.mkdir(parents=True, exist_ok=True)
    written = []
    for stem, title in PAPERS.items():
        documents = {
            TEXT_FOLDER / f"text_{stem}.md": f"# {title}\n\nThe whole text of {stem}.\n",
            SUMMARY_FOLDER / f"sum_{stem}.md": summary_text(stem, title),
            SUMMARY_FOLDER / f"para_{stem}.md": f"## {title}\n\nOne paragraph on each part of {stem}.\n",
            SUMMARY_FOLDER / f"quote_{stem}.md": f"## {title}\n\n> A quote from {stem}.\n",
        }
        for path, text in documents.items():
            path.write_text(text, encoding="utf-8")
            written.append(path)
    return written


def write_ticket():
    """Write a collected batch ticket in the shape pepa-sum keeps, and return its path."""
    ticket = {
        "id": TICKET_ID,
        "batches": [TICKET_ID],
        "created": "2026-11-20T10:00:00+00:00",
        "model": "claude-sonnet-5-5",
        "provider": "Anthropic",
        "address": "",
        "out_dir": str(SUMMARY_FOLDER),
        "papers": 1,
        "requests": 2,
        "state": "collected",
        "counts": {"processing": 0, "succeeded": 2, "errored": 0, "canceled": 0, "expired": 0},
        "result": {"done": 1, "failed": 0},
        "plans": [],
    }
    TICKET_FILE.parent.mkdir(parents=True, exist_ok=True)
    TICKET_FILE.write_text(json.dumps(ticket, indent=2), encoding="utf-8")
    return TICKET_FILE


def make(results_folder):
    """Make the library with the installed release and record what it holds."""
    written = write_papers()
    written.append(write_ticket())
    indexed = run(["pepa-read", "index"])
    if indexed["exit"] != 0:
        raise SystemExit(f"pepa-read index failed: {indexed['said']}")
    run_in_app("pepa-read", LISTS_PROGRAM, [json.dumps(LISTS)])
    run_in_app("pepa-console", KEY_PROGRAM, [KEY_NAME, KEY_VARIABLE, KEY_VALUE])
    conn = sqlite3.connect(DATABASE)
    columns = [row[1] for row in conn.execute("PRAGMA table_info(list_items)")]
    conn.close()
    fingerprints = {}
    for path in written:
        fingerprints[str(path)] = fingerprint(path)
    made = {"files": fingerprints, "lists_by_row": "document_id" in columns}
    (Path(results_folder) / MADE_FILE).write_text(json.dumps(made, indent=2), encoding="utf-8")
    print(f"Made {len(written)} files, {len(LISTS)} lists and a key with the installed release.")
    return 0


# ---- Check ----

def use_the_new_release():
    """Use the library the way a user does after the update, having added a paper since, and return each command's row."""
    (TEXT_FOLDER / f"text_{ADDED_LATER}.md").write_text("# An archive\n\nA paper added after the update.\n", encoding="utf-8")
    steps = {
        "index": run(["pepa-read", "index"]),
        "clean": run(["pepa-sum", "--no-input", "clean", "--force"]),
        "batches": run(["pepa-sum", "--no-input", "batches", "--json"]),
        "environment": run(["pepa-console", "environment", "pepa-sum"]),
    }
    for name in LISTS:
        steps[f"list {name}"] = run(["pepa-read", "list-export", name])
    return steps


def read_json(step):
    """The JSON a command printed, or an empty dict when it printed none."""
    try:
        return json.loads(step["output"])
    except json.JSONDecodeError:
        return {}


def check_files(made):
    """One row: every file made before the update is still there with the same bytes."""
    changed = []
    for path, before in made["files"].items():
        if fingerprint(Path(path)) != before:
            changed.append(Path(path).name)
    total = len(made["files"])
    detail = f"{total - len(changed)} of {total} unchanged"
    if changed:
        detail += ", changed or gone: " + ", ".join(changed)
    return {"check": "Papers, summaries and batch ticket kept", "kept": not changed, "detail": detail}


def check_list(name, step):
    """One row: a literature list still holds the papers put in it before the update."""
    wanted = set()
    for stem, _chapter in LISTS[name]:
        wanted.add(stem)
    found = set(step["output"].split())
    detail = "holds " + (", ".join(sorted(found)) or "nothing")
    return {"check": f"List {name} keeps its papers", "kept": found == wanted, "detail": detail}


def check_rows(made, steps):
    """Every check of the library after the update, one row each."""
    rows = [check_files(made)]
    for name in LISTS:
        rows.append(check_list(name, steps[f"list {name}"]))
    key = read_json(steps["environment"]).get(KEY_VARIABLE)
    rows.append({"check": "Stored key reaches pepa-sum", "kept": key == KEY_VALUE, "detail": "found" if key else "no key"})
    tickets = read_json(steps["batches"]).get("tickets", [])
    listed = TICKET_ID in [ticket["id"] for ticket in tickets]
    rows.append({"check": "Batch ticket still listed", "kept": listed, "detail": f"{len(tickets)} ticket(s)"})
    copies = list(DATABASE.parent.glob("reader-before-upgrade-*.db"))
    if made["lists_by_row"]:
        rows.append({"check": "Copy of the index kept before its upgrade", "kept": bool(copies), "detail": f"{len(copies)} copy(ies)"})
    return rows


def check(results_file):
    """Use the library with the new release, check every part of it, and save the rows."""
    made = json.loads((Path(results_file).parent / MADE_FILE).read_text(encoding="utf-8"))
    steps = use_the_new_release()
    rows = check_rows(made, steps)
    step_rows = []
    for step in steps.values():
        step_rows.append({"command": step["command"], "exit": step["exit"], "said": step["said"]})
    Path(results_file).write_text(json.dumps({"checks": rows, "steps": step_rows}, indent=2), encoding="utf-8")
    for row in rows:
        print(f"{'kept' if row['kept'] else 'LOST'}  {row['check']}: {row['detail']}")
    return 0


# ---- Spoil, for the control run ----

def spoil(results_folder):
    """Damage every part of the library on purpose, so the next check shows that each of its tests can fail."""
    first = list(PAPERS)[0]
    (SUMMARY_FOLDER / f"sum_{first}.md").unlink()
    conn = sqlite3.connect(DATABASE)
    conn.execute("DELETE FROM list_items")
    conn.commit()
    conn.close()
    KEYS_FILE.unlink()
    TICKET_FILE.unlink()
    for copy in DATABASE.parent.glob("reader-before-upgrade-*.db"):
        copy.unlink()
    print("Spoiled a summary, every list, the key store, the ticket and the index copies.")
    return 0


MODES = {
    "make": make,
    "check": check,
    "spoil": spoil,
}


def main():
    refuse_outside_sandbox()
    if len(sys.argv) != 3 or sys.argv[1] not in MODES:
        raise SystemExit("Usage: update_check.py make|check|spoil <results folder or file>")
    return MODES[sys.argv[1]](sys.argv[2])


if __name__ == "__main__":
    sys.exit(main())
