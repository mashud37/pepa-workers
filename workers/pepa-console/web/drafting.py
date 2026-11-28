"""Start and read outlines and checks of the user's own text, each kept with what it was made from.
The Outline and Check a text tabs show them.
"""
import json
import re
import tempfile
import time
from datetime import datetime
from pathlib import Path

from registry import get_command
from web import (
    connections,
    documents,
    estimates,
    explore,
    jobs,
    lists,
    maps,
    models,
    names,
    paths,
    reviews,
)

# Every kind of text an outline or check works on or writes: its name, the run that writes it, and its files.
KINDS = {
    "text": {"label": "Your text", "app": "", "command": "", "pattern": "*.md"},
    "outline": {"label": "Outline", "app": "pepa-plan", "command": "outline", "pattern": "outline_*.md"},
    "feedback": {"label": "The argument", "app": "pepa-plan", "command": "review", "pattern": "feedback_*.md"},
    "gaps": {"label": "The literature", "app": "pepa-review", "command": "gaps", "pattern": "gaps_*.md"},
    "review": {"label": "Notes", "app": "pepa-review", "command": "review", "pattern": "review_*.md"},
    "conversation": {"label": "Answer from Ask", "app": "pepa-review", "command": "ask", "pattern": "ask_*.json"},
}
IDEA_KINDS = [
    "text",
]
CHECK_KINDS = [
    "text",
    "outline",
]
READ_KINDS = [
    "text",
    "outline",
    "feedback",
    "gaps",
]
NOTES_GROUPS = {
    "review": "Notes",
    "conversation": "Answers from Ask",
}
# The two parts of Check a text: the run each starts, the prefix of its model fields, the model slot it uses, and its words.
CHECKS = {
    "argument": {
        "kind": "feedback",
        "app": "pepa-plan",
        "command": "review",
        "prefix": "argument|",
        "slots": ["quality_model"],
        "label": "Check a text: argument",
        "heading": "The argument",
        "words": "The argument, how it is built",
    },
    "literature": {
        "kind": "gaps",
        "app": "pepa-review",
        "command": "gaps",
        "prefix": "literature|",
        "slots": ["model"],
        "label": "Check a text: literature",
        "heading": "The literature",
        "words": "The literature it misses, papers in your library it does not yet engage",
    },
}
READ_PARTS = {
    "brief": "Brief",
    "rundown": "Paragraph rundown",
    "quotes": "Quotes",
    "text": "Full text",
}
NUMBERS = {
    "per_section": {"label": "Papers per section", "default": 8, "low": 1, "high": 50, "unit": "papers"},
}
MADE_FROM_FILE = Path("pepa-console") / "made_from.json"
NOTES_FOLDER = Path("pepa-console") / "notes"
TEXT_SUFFIXES = [
    ".md",
    ".txt",
    ".docx",
]
# An outline line's move tag, "[GAP]:" or "[GAP] -", which a reader sees in plain words.
MOVE_TAG = re.compile(r"\[([A-Z_]+)\]\s*[:\-]?")
MOVE_NAMES = {
    "HOOK_PROBLEM": "Opening problem",
    "BACKGROUND": "Background",
    "GAP": "Gap",
    "THESIS_AIM": "Aim",
    "CONTRIBUTION_PREVIEW": "Contribution",
    "ROADMAP": "Roadmap",
    "LIT_POSITIONING": "Place in the literature",
    "THEORY_CONCEPT": "Theory and concepts",
    "METHOD": "Method",
    "DATA_SETTING": "Data and setting",
    "ANALYSIS_FINDING": "Findings",
    "INTERPRETATION": "Interpretation",
    "COUNTERPOINT_LIMITATION": "Counterpoints and limits",
    "IMPLICATION": "Implications",
    "FUTURE_WORK": "Future work",
    "CONCLUSION": "Conclusion",
    "OTHER": "Other",
}
NAME_TIME = "%Y%m%d_%H%M%S"
# The kind each of these keys has among the things a user can rename, which keeps its name.
KEPT_KEYS = {
    "outline": "outline",
    "check": "check",
    "review": "notes",
    "conversation": "chat",
}
# The kinds a chain of outputs starts from, which an output is named after.
ORIGIN_KINDS = [
    "text",
    "review",
    "conversation",
]
# How far back a name looks along a chain of outputs, each made from the one before.
MOST_HOPS = 10
TEXT_NOT_KEPT = "That text could not be kept. Choose a .md, .txt or .docx file."
# Where a gap report starts the papers it names; the page shows them beside the report instead.
RANKED_HEADING = "## Raw ranked candidates"


# ---- Texts and outputs ----

def folder_of(kind):
    """The folder a kind of text is kept in."""
    if kind == "text":
        return explore.texts_folder()
    return paths.chosen(KINDS[kind]["app"], "results")


def source_path(key):
    """The file a key like "outline:outline_20261012_101500.md" names, or None when there is no such file."""
    kind, _, name = key.partition(":")
    if kind not in KINDS or not name:
        return None
    path = folder_of(kind) / Path(name).name
    if not path.match(KINDS[kind]["pattern"]) or not path.is_file():
        return None
    return path


def load_made_from():
    """What every output was made from, by file name: {"kind", "inputs", "papers"}, and a check's "parts"."""
    path = paths.project_folder() / MADE_FROM_FILE
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def record_made_from(name, record):
    """Remember what the output `name` is made from."""
    with paths.WRITE_LOCK:
        records = load_made_from()
        records[name] = record
        paths.write_json(paths.project_folder() / MADE_FROM_FILE, records)


def stamp_words(name):
    """The time in a name such as "outline_20261012_101500.md", in words, or "" when it holds none."""
    stamp = "_".join(Path(name).stem.split("_")[-2:])
    try:
        return datetime.strptime(stamp, NAME_TIME).strftime(documents.TIME_FORMAT)
    except ValueError:
        return ""


def title_of(key):
    """A short name for a text: the name the user gave it, else a text's file name, notes' topic, an Ask question,
    or an output named after what it was made from."""
    given = names.load_names().get(KEPT_KEYS.get(key.partition(":")[0], "") + ":" + key.partition(":")[2])
    if given:
        return given
    kind, _, name = key.partition(":")
    if kind == "text":
        return Path(name).stem
    if kind == "review":
        return names.name_of("notes:" + name, "Notes on " + reviews.points_name(Path(name)))
    if kind == "conversation":
        path = source_path(key)
        if path is None:
            return name
        return json.loads(path.read_text(encoding="utf-8"))["title"]
    label = "Check" if kind == "check" else KINDS[kind]["label"]
    record = load_made_from().get(name)
    if record and record["inputs"]:
        origin = origin_key(record["inputs"][0])
        return f"{label} of {title_of(origin)}"
    when = stamp_words(name)
    if when:
        return f"{label} of {when}"
    return f"{label} {name}"


def origin_key(key):
    """The text, notes or Ask answer a chain of outputs started from, so a changed outline of an idea is named after the idea.

    Where the chain breaks off, the last output reached stands for its start.
    """
    records = load_made_from()
    for hop in range(MOST_HOPS):
        kind, _, name = key.partition(":")
        record = records.get(name)
        if kind in ORIGIN_KINDS or not record or not record["inputs"]:
            return key
        key = record["inputs"][0]
    return key


def choices(kinds):
    """Every kept text of the given kinds, newest first, as {"key", "label", "when"} for a dropdown."""
    found = []
    for kind in kinds:
        folder = folder_of(kind)
        if not folder.is_dir():
            continue
        for path in folder.glob(KINDS[kind]["pattern"]):
            found.append({"key": f"{kind}:{path.name}", "stamp": path.stat().st_mtime})
    found.sort(key=lambda each: each["stamp"], reverse=True)
    for each in found:
        each["label"] = title_of(each["key"])
        each["when"] = datetime.fromtimestamp(each["stamp"]).strftime(documents.TIME_FORMAT)
    return found


def keep_input(upload, pasted, chosen, kinds):
    """The key of a run's main text: a new text kept from a file or paste, else the one picked from `kinds`.

    Raises:
        ValueError: no text given or picked, or a file of a kind that holds no plain text.
    """
    if (upload is not None and upload.filename) or pasted.strip():
        name = explore.save_text(upload, pasted)
        if name.endswith(".txt"):
            kept = explore.texts_folder() / name
            name = explore.free_name(kept.stem, ".md")
            kept.replace(explore.texts_folder() / name)
        return "text:" + name
    if chosen.partition(":")[0] not in kinds or source_path(chosen) is None:
        raise ValueError("Paste a text, choose a file, or pick one you have.")
    return chosen


def new_name(kind):
    """A file name for a new output of this kind, from the time it starts."""
    return KINDS[kind]["pattern"].removesuffix("*.md") + datetime.now().strftime(NAME_TIME) + ".md"


# ---- Notes, templates and numbers ----

def notes_groups():
    """The notes a run can lean on, as kept notes and answers from Ask, each newest first."""
    groups = []
    for kind, label in NOTES_GROUPS.items():
        found = choices([kind])
        if found:
            groups.append({"label": label, "options": found})
    return groups


def conversation_notes(path):
    """Write an Ask conversation as a notes file, each question a heading over its answer, with its papers beside it."""
    conversation = json.loads(path.read_text(encoding="utf-8"))
    lines = [f"# {conversation['title']}", ""]
    for turn in conversation["turns"]:
        question = " ".join(turn["question"].split())
        lines.append(f"## {question}")
        lines.append("")
        lines.append(turn["answer"].strip())
        lines.append("")
    notes = paths.project_folder() / NOTES_FOLDER / f"{path.stem}.md"
    notes.parent.mkdir(parents=True, exist_ok=True)
    notes.write_text("\n".join(lines), encoding="utf-8")
    paths.write_json(notes.with_suffix(".json"), {"works": conversation["works"]})
    return notes


def notes_file(key):
    """The notes file a run leans on for a notes key, or None for none; an answer from Ask is written out as notes first.

    Raises:
        ValueError: a key that names no kept notes.
    """
    if not key:
        return None
    path = source_path(key)
    if key.partition(":")[0] not in NOTES_GROUPS or path is None:
        raise ValueError("Those notes are no longer there. Pick others.")
    if key.startswith("review:"):
        return path
    return conversation_notes(path)


def notes_used(key):
    """The notes an output was made with, as a key, or "" when it used none."""
    record = load_made_from().get(key.partition(":")[2], {"inputs": []})
    for input_key in record["inputs"]:
        if input_key.partition(":")[0] in NOTES_GROUPS:
            return input_key
    return ""


def templates():
    """The outline templates pepa-plan offers, as {"name", "file", "description"}, or [] when it could not say."""
    reply = jobs.json_reply("pepa-plan", "template", ["--json"])
    if "no_reply" in reply:
        return []
    return reply


def template_file(name):
    """The file of the template with this name.

    Raises:
        ValueError: no template has this name.
    """
    for template in templates():
        if template["name"] == name:
            return template["file"]
    raise ValueError("Pick a template to follow, or let the model choose.")


def whole_number(form, name):
    """A number field of a form as text, its usual value when blank.

    Raises:
        ValueError: not a whole number, or outside the field's range.
    """
    number = NUMBERS[name]
    raw = form.get(name, "").strip() or str(number["default"])
    problem = f"{number['label']} takes a whole number from {number['low']} to {number['high']}."
    if not raw.isdigit():
        raise ValueError(problem)
    if int(raw) < number["low"] or int(raw) > number["high"]:
        raise ValueError(problem)
    return raw


def number_field(name, asked):
    """The form field of one number, set to what was asked, else its usual value."""
    number = NUMBERS[name]
    return {
        "variable": name,
        "label": number["label"],
        "default": number["default"],
        "value": asked.get(name, ""),
        "low": number["low"],
        "high": number["high"],
        "unit": number["unit"],
    }


def structure_field(asked):
    """The Outline form's choice of structure: the model's own, or a template."""
    return {
        "variable": "structure",
        "label": "Structure",
        "kind": "radio",
        "default": "model",
        "value": asked.get("structure", ""),
        "choices": {"model": "Let the model choose", "template": "Follow a template"},
        "hint": "Usual: let the model choose.",
    }


def check_fields(asked):
    """The Check a text form's choices, each set to what was asked, else its usual value."""
    papers = {"": "The whole library"}
    for each in lists.all_lists():
        papers[each["name"]] = f"{each['name']} ({connections.paper_count(each['count'])})"
    what = {}
    for check, info in CHECKS.items():
        what[check] = info["words"]
    return {
        "checks": {"variable": "check", "label": "What to check", "kind": "checks", "required": True, "choices": what, "value": asked.getlist("check") or list(CHECKS), "hint": "Usual: both."},
        "papers": {"variable": "papers", "label": "Papers to compare against", "default": "", "value": asked.get("papers", ""), "choices": papers},
        "per_section": number_field("per_section", asked),
        "read": {"variable": "read", "label": "What is read of each paper", "kind": "checks", "required": True, "choices": READ_PARTS, "value": asked.getlist("read") or ["brief"], "hint": "Usual: the brief."},
    }


def asked_for(form, prefix):
    """The model fields of one worker in a form that holds two, with the worker's prefix taken off their names."""
    asked = {}
    for name in form:
        if name.startswith(prefix):
            asked[name.removeprefix(prefix)] = form[name]
    return asked


def check_model_fields(check, asked):
    """The model fields of one part of Check a text, named with that part's prefix."""
    info = CHECKS[check]
    fields = []
    for field in models.run_model_fields(info["app"], asked_for(asked, info["prefix"]), only=info["slots"]):
        fields.append(dict(field, variable=info["prefix"] + field["variable"]))
    return fields


# ---- What each run is given ----

def outline_values(idea_path, form):
    """The flags an outline runs with besides its output: the idea, the notes it leans on, and its structure.

    Raises:
        ValueError: notes or a template that are not there.
    """
    values = {"--input": str(idea_path)}
    notes = notes_file(form.get("literature", ""))
    if notes is not None:
        values["--literature"] = str(notes)
    if form.get("structure") == "template":
        values["--template"] = template_file(form.get("template", ""))
    else:
        values["--no-skeleton"] = "on"
    return values


def outline_path(form):
    """The outline a change starts from, named in the form.

    Raises:
        ValueError: the outline is not there.
    """
    key = form.get("outline", "")
    path = source_path(key)
    if not key.startswith("outline:") or path is None:
        raise ValueError("That outline is no longer there.")
    return path


def revise_values(form):
    """The flags a change to an outline runs with besides its output.

    Raises:
        ValueError: the outline is not there, or nothing is said to change.
    """
    path = outline_path(form)
    feedback = form.get("feedback", "").strip()
    if not feedback:
        raise ValueError("Say what to change in the outline.")
    return {"--revise": str(path), "--feedback": feedback}


def ticked_checks(form):
    """The parts of Check a text the form ticks, in their usual order."""
    ticked = form.getlist("check")
    return [check for check in CHECKS if check in ticked]


def check_values(check, text_path, form):
    """The flags one part of Check a text runs with besides its output.

    Raises:
        ValueError: a list that is not allowed, a number out of range, or no part of a paper ticked.
    """
    values = {"--input": str(text_path)}
    if check != "literature":
        return values
    if form.get("papers"):
        values["--list"] = str(lists.list_path(form["papers"]))
    values["--per-section"] = whole_number(form, "per_section")
    parts = []
    for part in form.getlist("read"):
        if part in READ_PARTS:
            parts.append(part)
    if not parts:
        raise ValueError("Tick at least one part of each paper to read.")
    values["--read"] = ",".join(parts)
    return values


# ---- Starting a run ----

def outline_job(form, upload):
    """The run that outlines an idea, from the Outline form.

    Raises:
        ValueError: no idea given, or notes or a template that are not there.
    """
    source = keep_input(upload, form.get("pasted", ""), form.get("source", ""), IDEA_KINDS)
    idea_path = source_path(source)
    if idea_path is None:
        raise ValueError(TEXT_NOT_KEPT)
    values = estimates.approved_values(outline_values(idea_path, form), form)
    name = new_name("outline")
    values["--output"] = name
    made_from = [source]
    if form.get("literature"):
        made_from.append(form["literature"])
    return {"kind": "outline", "name": name, "key": "outline:" + name, "values": values, "made_from": made_from, "label": "Outline: " + title_of(source)}


def revise_job(form):
    """The run that writes a changed outline, keeping the notes the first one used.

    Raises:
        ValueError: the outline is not there, or nothing is said to change.
    """
    outline = form.get("outline", "")
    values = estimates.approved_values(revise_values(form), form)
    name = new_name("outline")
    values["--output"] = name
    made_from = [outline]
    if notes_used(outline):
        made_from.append(notes_used(outline))
    return {"kind": "outline", "name": name, "key": "outline:" + name, "values": values, "made_from": made_from, "label": "Change outline: " + title_of(outline)}


def start(job, environment, result_url):
    """Start one outline run and remember what its output is made from."""
    kind = KINDS[job["kind"]]
    jobs.start_job(kind["app"], kind["command"], job["values"], environment, {"label": job["label"], "result_url": result_url})
    record_made_from(job["name"], {"kind": job["kind"], "inputs": job["made_from"], "papers": ""})


def check_plan(form, upload):
    """The runs Check a text starts, one per ticked part, writing under one check name.

    Raises:
        ValueError: nothing ticked or given, the literature check not ready, or a choice it cannot take.
    """
    ticked = ticked_checks(form)
    if not ticked:
        raise ValueError("Tick what to check.")
    if "literature" in ticked and models.missing_step(True):
        raise ValueError("The literature check needs the review index, an embedding model and a model first.")
    source = keep_input(upload, form.get("pasted", ""), form.get("source", ""), CHECK_KINDS)
    text_path = source_path(source)
    if text_path is None:
        raise ValueError(TEXT_NOT_KEPT)
    stamp = datetime.now().strftime(NAME_TIME)
    planned = []
    for check in ticked:
        values = estimates.approved_values(check_values(check, text_path, form), form)
        values["--output"] = f"{CHECKS[check]['kind']}_{stamp}.md"
        planned.append({"check": check, "values": values})
    return {"name": "check_" + stamp, "source": source, "jobs": planned}


def start_check(plan, form, result_url):
    """Start every run of one check and remember them as one report.

    Raises:
        ValueError: two models of one run from different providers, or a run that could not start.
    """
    environments = {}
    for job in plan["jobs"]:
        info = CHECKS[job["check"]]
        environments[job["check"]] = models.start_environment(info["app"], asked_for(form, info["prefix"]))
    parts = {}
    for job in plan["jobs"]:
        info = CHECKS[job["check"]]
        jobs.start_job(info["app"], info["command"], job["values"], environments[job["check"]], {"label": info["label"], "result_url": result_url})
        parts[job["check"]] = job["values"]["--output"]
    papers = ""
    if "literature" in parts:
        papers = form.get("papers") or "The whole library"
    record_made_from(plan["name"], {"kind": "check", "inputs": [plan["source"]], "papers": papers, "parts": parts})


# ---- What a run costs ----

def estimate_input(form, upload, kinds):
    """The file an estimate reads the main text from: a temporary copy of a paste or upload, else the text picked, else None.

    Raises:
        ValueError: a file of a kind that holds no plain text.
    """
    folder = Path(tempfile.gettempdir())
    stem = f"pepa-estimate-{time.monotonic_ns()}"
    text_path = folder / (stem + ".md")
    if upload is not None and upload.filename:
        suffix = Path(upload.filename).suffix.lower()
        if suffix not in TEXT_SUFFIXES:
            raise ValueError("Choose a .md, .txt or .docx file.")
        saved = folder / (stem + suffix)
        upload.save(saved)
        if suffix != ".docx":
            return {"path": saved, "temporary": True}
        text_path.write_text(documents.docx_text(saved), encoding="utf-8")
        saved.unlink()
        return {"path": text_path, "temporary": True}
    if form.get("pasted", "").strip():
        text_path.write_text(form["pasted"], encoding="utf-8")
        return {"path": text_path, "temporary": True}
    chosen = form.get("source", "")
    if chosen.partition(":")[0] in kinds and source_path(chosen) is not None:
        return {"path": source_path(chosen), "temporary": False}
    return {"path": None, "temporary": False}


def estimate_reply(app_name, command_name, values, asked):
    """What one run costs, in words for a form's cost line with its "dollars", warning when the worker could not say.

    Raises:
        ValueError: two models from different providers, or a value the run cannot take.
    """
    environment = models.run_model_environment(app_name, asked)
    flags = jobs.form_flags(get_command(app_name, command_name), values)
    reply = estimates.estimate(app_name, command_name, flags, environment)
    if "no_reply" in reply:
        return {"words": "The cost could not be worked out. " + reply["no_reply"], "warn": True}
    return {"words": reply["words"], "warn": False, "dollars": reply["dollars"]}


def outline_estimate(form, upload):
    """What outlining the form's idea costs, as {"words", "warn"} and, once worked out, "dollars"; a pasted or uploaded idea is read from a temporary copy."""
    given = {"path": None, "temporary": False}
    try:
        given = estimate_input(form, upload, IDEA_KINDS)
        reply = {"words": "Paste your idea, choose a file, or pick one you have, to see what outlining it costs.", "warn": False}
        if given["path"] is not None:
            reply = estimate_reply("pepa-plan", "outline", outline_values(given["path"], form), form)
    except (ValueError, OSError) as error:
        reply = {"words": str(error), "warn": True}
    if given["temporary"]:
        given["path"].unlink(missing_ok=True)
    return reply


def check_estimate(form, upload):
    """What checking the form's text costs, each ticked part in turn, as {"words", "warn"} and, once worked out, "dollars"."""
    ticked = ticked_checks(form)
    if not ticked:
        return {"words": "Tick what to check to see what it costs.", "warn": False}
    given = {"path": None, "temporary": False}
    try:
        given = estimate_input(form, upload, CHECK_KINDS)
        reply = {"words": "Paste a text, choose a file, or pick one you have, to see what checking it costs.", "warn": False}
        if given["path"] is not None:
            reply = checks_cost(ticked, given["path"], form)
    except (ValueError, OSError) as error:
        reply = {"words": str(error), "warn": True}
    if given["temporary"]:
        given["path"].unlink(missing_ok=True)
    return reply


def checks_cost(ticked, text_path, form):
    """What each ticked part of a check costs, one after the other, as {"words", "warn"} and, once worked out, "dollars".

    Raises:
        ValueError: a choice one of the runs cannot take.
    """
    words = []
    warn = False
    dollars = 0
    for check in ticked:
        info = CHECKS[check]
        reply = estimate_reply(info["app"], info["command"], check_values(check, text_path, form), asked_for(form, info["prefix"]))
        words.append(f"{info['heading']}: {reply['words']}")
        if reply["warn"]:
            warn = True
        if reply.get("dollars") is None or dollars is None:
            dollars = None
        else:
            dollars += reply["dollars"]
    if warn:
        return {"words": " ".join(words), "warn": warn}
    return {"words": " ".join(words), "warn": warn, "dollars": dollars}


def revise_estimate(form):
    """What changing the outline costs, as {"words", "warn"} and, once worked out, "dollars"."""
    if not form.get("feedback", "").strip():
        return {"words": "Say what to change to see what it costs.", "warn": False}
    try:
        return estimate_reply("pepa-plan", "outline", revise_values(form), form)
    except (ValueError, OSError) as error:
        return {"words": str(error), "warn": True}


# ---- Reading an output ----

def named_works(path):
    """The papers an output names in the .json beside it, by name, or [] when it has none."""
    works_file = path.with_suffix(".json")
    if not works_file.is_file():
        return []
    return maps.named_papers(json.loads(works_file.read_text(encoding="utf-8"))["works"])


def move_name(move):
    """A move's name in plain words, such as "Findings" for ANALYSIS_FINDING."""
    if move in MOVE_NAMES:
        return MOVE_NAMES[move]
    return move.replace("_", " ").capitalize()


def plain_move(match):
    """One outline tag such as "[ANALYSIS_FINDING]:" as its move in bold plain words."""
    return f"**{move_name(match.group(1))}:**"


def check_text(name):
    """A check report's parts one after the other, each under its heading, or None when there is no such check."""
    record = load_made_from().get(name)
    if record is None or record.get("kind") != "check":
        return None
    pieces = []
    for check, file_name in record["parts"].items():
        text = reading_text(f"{CHECKS[check]['kind']}:{file_name}")
        if text is not None:
            pieces.append(f"# {CHECKS[check]['heading']}\n\n{text}")
    return "\n\n".join(pieces)


def reading_text(key):
    """The text of an output as a reader wants it: an outline's move tags in plain words, a gap report without
    the raw ranking its papers list replaces. None when there is no such output."""
    kind = key.partition(":")[0]
    if kind == "check":
        return check_text(key.partition(":")[2])
    path = source_path(key)
    if path is None or kind not in READ_KINDS + ["review"]:
        return None
    text = path.read_text(encoding="utf-8")
    if kind == "outline":
        text = MOVE_TAG.sub(plain_move, text)
    if kind == "gaps" and path.with_suffix(".json").is_file():
        text = text.partition(RANKED_HEADING)[0]
    return text


def output_view(key):
    """One output or text as HTML, with what it was made from and the papers it names, or None."""
    path = source_path(key)
    kind = key.partition(":")[0]
    if path is None or kind not in READ_KINDS:
        return None
    papers = named_works(path)
    record = load_made_from().get(path.name, {"inputs": []})
    made_from = []
    outline = ""
    for input_key in record["inputs"]:
        input_kind = input_key.partition(":")[0]
        if input_kind not in KINDS:
            continue
        made_from.append({"key": input_key, "kind": KINDS[input_kind]["label"], "title": title_of(input_key)})
        if input_kind == "outline":
            outline = input_key
        if not papers and input_kind in NOTES_GROUPS and source_path(input_key) is not None:
            papers = named_works(source_path(input_key))
    return {
        "key": key,
        "kind": kind,
        "kind_label": KINDS[kind]["label"],
        "title": title_of(key),
        "html": documents.render_markdown(reading_text(key)),
        "made_from": made_from,
        "outline": outline,
        "papers": papers,
    }


def check_view(name):
    """One check report: what it checked, and each ticked part as HTML once written, else the run writing it; None when there is no such check."""
    record = load_made_from().get(name)
    if record is None or record.get("kind") != "check":
        return None
    parts = []
    for check, file_name in record["parts"].items():
        kind = CHECKS[check]["kind"]
        part = {"heading": CHECKS[check]["heading"], "html": "", "papers": [], "run": None}
        path = source_path(f"{kind}:{file_name}")
        if path is None:
            part["run"] = jobs.shown_job_writing(KINDS[kind]["app"], KINDS[kind]["command"], file_name)
        else:
            part["html"] = documents.render_markdown(reading_text(f"{kind}:{file_name}"))
            part["papers"] = named_works(path)
        parts.append(part)
    source = record["inputs"][0]
    made_from = [{"key": source, "kind": KINDS[source.partition(":")[0]]["label"], "title": title_of(source)}]
    return {
        "key": "check:" + name,
        "kind": "check",
        "kind_label": "Check",
        "title": title_of("check:" + name),
        "made_from": made_from,
        "checked_against": record["papers"],
        "parts": parts,
    }


# ---- Earlier outputs ----

def earlier_checks():
    """Every check report, newest first, as {"key", "title", "when", "parts"}."""
    found = []
    for name, record in load_made_from().items():
        if record.get("kind") != "check":
            continue
        headings = []
        for check in record["parts"]:
            headings.append(CHECKS[check]["heading"])
        found.append({"key": "check:" + name, "title": title_of("check:" + name), "when": stamp_words(name), "parts": " and ".join(headings)})
    found.sort(key=lambda each: each["key"], reverse=True)
    return found
