"""Turn the Ask form into a question or notes run and its size line, and read the kept conversations.
The Ask page, its chats and paper pages show it.
"""
import json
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
    options,
    paths,
    reviews,
)

CONVERSATION_PATTERN = "ask_*.json"
CONVERSATION_NAME = "ask_%Y%m%d_%H%M%S.json"
STORE_KEY = "ask"
PAPERS_FOLDER = "papers"
LABEL_LENGTH = 60
MATCHES_SHOWN = 12
MODES = {
    "chat": {"label": "Chat with papers", "detail": "Talk to one paper or a few that you pick. Ask, read the answer, ask again.", "covers": "Reads only the papers you pick."},
    "question": {"label": "Ask the literature", "detail": "Put a question to your whole library, a list, or a theme from a map. The answer names the papers it draws on.", "covers": "Reads the closest papers of the library, or every paper of a list or theme."},
    "template": {"label": "Work on your own text", "detail": "Give your points, an idea or a draft. The literature is asked for you and the result comes back in a fixed form.", "covers": "Notes on each point, an outline, or a check of a draft."},
}
RESULT_KINDS = {
    "notes": {"label": "Notes on each of your points", "detail": "You give your points, one per line. You get what your papers say on each point, one section per point."},
    "outline": {"label": "An outline of your idea", "detail": "You describe an idea. You get the argument it could make, paragraph by paragraph, and can change it."},
    "check": {"label": "A check of your draft", "detail": "You drop in a manuscript draft. You see which items from the literature you are missing, section by section, and how the draft builds its argument."},
}
ABOUT_WORDS = {
    "library": "The closest papers in your library",
    "list": "A list",
    "theme": "A theme from a map",
    "papers": "Papers you picked",
}
# What each kind of Ask can be about, the usual one first.
ABOUT_OF_MODE = {
    "chat": ["papers"],
    "question": ["library", "list", "theme"],
    "template": ["library", "list", "theme", "papers"],
}
READ_PARTS = {
    "brief": "Brief",
    "rundown": "Paragraph rundown",
    "quotes": "Quotes",
    "text": "Full text",
}
LENGTHS = {
    "short": "Short, about 150 words",
    "medium": "Medium, about 400 words",
    "long": "Long, about 800 words",
    "words": "My own number of words",
}
CITE_STYLES = {
    "author-year": "Author and year",
    "author-year-title": "Author, year and title",
    "numbered": "Numbered, with a source list",
}
FOLLOW_UPS = {
    "on": "Yes, two or three",
    "off": "No",
}
TURNS = {
    "all": "All of this conversation",
    "0": "None",
    "1": "The last one",
    "2": "The last 2",
    "3": "The last 3",
    "5": "The last 5",
}
STRUCTURES = {
    "follow": "One section for each of your points",
    "synthesise": "Let the papers suggest the sections",
}
USUAL = {
    "read": [],
    "length": "medium",
    "words": "",
    "cite": "author-year",
    "follow_ups": "on",
    "turns": "all",
    "structure": "follow",
}
READ_FIRST = "Tick what the model reads of each paper to see the size and cost."
ANSWER_ADVICE = "Read only the passages closest to each question, fewer papers, or less of each."
NOTES_ADVICE = "Choose fewer papers, or less of each."


# ---- The conversations kept ----

def load_conversation(name):
    """One kept conversation as pepa-review wrote it, or None when there is no such conversation."""
    path = maps.results_folder() / Path(name).name
    if not path.match(CONVERSATION_PATTERN) or not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def conversations():
    """Every kept conversation, newest first, with its first question and how many questions it holds."""
    folder = maps.results_folder()
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.glob(CONVERSATION_PATTERN), key=lambda path: path.stat().st_mtime, reverse=True):
        try:
            conversation = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        last_asked = datetime.fromisoformat(conversation["turns"][-1]["when"])
        found.append({
            "file": path.name,
            "title": names.name_of("chat:" + path.name, conversation["title"]),
            "questions": len(conversation["turns"]),
            "when": last_asked.strftime(documents.TIME_FORMAT),
        })
    return found


def turn_view(turn):
    """One question and its answer as the page shows them, with what was read and the model when the file says."""
    view = {
        "question": turn["question"],
        "answer": documents.render_markdown(turn["answer"]),
        "when": turn["when"].replace("T", " ")[:16],
        "model": "",
        "read": None,
    }
    if turn.get("model"):
        view["model"] = models.model_words("claude|" + turn["model"])
    read = turn.get("read")
    if read:
        parts = []
        for part in read["parts"]:
            parts.append(READ_PARTS.get(part, part).lower())
        papers = []
        for paper in read["papers"]:
            papers.append({"stem": paper["base"], "name": connections.named(paper["base"])["name"], "tokens": paper["tokens"]})
        view["read"] = {"parts": ", ".join(parts), "passages": read.get("passages", 0), "papers": papers}
    return view


def conversation_view(name):
    """One conversation with each answer as HTML and its papers named, or None when it does not exist yet."""
    conversation = load_conversation(name)
    if conversation is None:
        return None
    turns = []
    for turn in conversation["turns"]:
        turns.append(turn_view(turn))
    list_name = ""
    for entry in lists.all_lists():
        if entry["name"] == conversation["list"]:
            list_name = entry["name"]
    return {
        "file": Path(name).name,
        "title": names.name_of("chat:" + Path(name).name, conversation["title"]),
        "list": list_name,
        "turns": turns,
        "works": conversation["works"],
        "papers": maps.named_papers(conversation["works"]),
    }


def conversation_markdown(name):
    """One conversation as Markdown: its questions as headings and its answers below them, or None."""
    conversation = load_conversation(name)
    if conversation is None:
        return None
    lines = [f"# {conversation['title']}", ""]
    for turn in conversation["turns"]:
        lines = lines + [f"## {turn['question']}", "", turn["answer"].strip(), ""]
    return "\n".join(lines)


def new_name():
    """A file name for a new conversation, from the time it starts."""
    return datetime.now().strftime(CONVERSATION_NAME)


# ---- The form ----

def without_repeats(stems):
    """The stems in their order, each kept once."""
    kept = []
    for stem in stems:
        if stem not in kept:
            kept.append(stem)
    return kept


def papers_of(names):
    """The paper stems behind names sent from any page: a Library item prepared as chapters gives each chapter."""
    pdf_names = [name + ".pdf" for name in names if name]
    return without_repeats(lists.stems_of_pdfs(pdf_names))


def saved_choices():
    """The Ask form's choices from its last run, else the usual ones: nothing ticked to read until the user picks."""
    choices = dict(USUAL)
    choices.update(options.load_store().get(STORE_KEY, {}))
    return choices


def remember_choices(form):
    """Keep the choices a run started with, so the next form starts from them."""
    with paths.WRITE_LOCK:
        store = options.load_store()
        kept = dict(store.get(STORE_KEY, {}))
        kept["read"] = form.getlist("read")
        for name in USUAL:
            if name != "read" and name in form:
                kept[name] = form.get(name)
        store[STORE_KEY] = kept
        options.save_store(store)


def asked(values, name, saved):
    """What the form shows for one choice: the value sent with the page, else the last run's."""
    if name in values:
        return values.get(name)
    return saved[name]


def read_field(values, saved):
    """The tick boxes for what the model reads of each paper."""
    read = saved["read"]
    if "read" in values:
        read = values.getlist("read")
    return {
        "variable": "read",
        "kind": "checks",
        "label": "What the model reads of each paper",
        "choices": READ_PARTS,
        "default": [],
        "value": read,
        "required": True,
        "hint": "Nothing is ticked until you choose, then your last choice is kept. One paper is often read in full, many papers by their brief.",
    }


def passages_field(values):
    """The number of passages read of each paper's rundown and full text; blank reads them whole."""
    return {
        "variable": "passages",
        "label": "Read only the passages closest to each question",
        "default": "",
        "value": values.get("passages", ""),
        "low": 0,
        "high": 500,
        "hint": "Usual: blank, which reads them whole. A number of passages per paper, found by the words they share with the question; no model is used.",
    }


def cite_field(values, saved):
    """How the papers are cited in an answer or in notes."""
    return {"variable": "cite", "label": "How papers are cited", "choices": CITE_STYLES, "default": "author-year", "value": asked(values, "cite", saved)}


def answer_fields(values, saved, following_up):
    """An answer's More settings: length, citation style, follow-up questions, and on a follow-up the earlier turns."""
    fields = [
        {"variable": "length", "label": "How long the answer is", "choices": LENGTHS, "default": "medium", "value": asked(values, "length", saved), "hint": "A longer answer costs a little more."},
        {"variable": "words", "label": "My own number of words", "default": "", "value": asked(values, "words", saved), "low": 50, "high": 5000, "hint": "Used only when the length above is your own number."},
        cite_field(values, saved),
        {"variable": "follow_ups", "label": "Suggest follow-up questions at the end", "choices": FOLLOW_UPS, "default": "on", "value": asked(values, "follow_ups", saved)},
    ]
    if following_up:
        fields.append({"variable": "turns", "label": "How much of this chat the model rereads", "choices": TURNS, "default": "all", "value": asked(values, "turns", saved), "hint": "Rereading less costs less but loses the thread."})
    return fields


def notes_fields(values, saved, library):
    """The notes' own fields: the user's points, how the sections are found, and for the whole library how many papers."""
    fields = [
        {"variable": "points", "kind": "textarea", "label": "Your points, one per line", "default": "", "value": values.get("points", ""), "rows": 6, "required": True},
        {"variable": "structure", "kind": "radio", "label": "How the notes are divided", "choices": STRUCTURES, "default": "follow", "value": asked(values, "structure", saved)},
        {"variable": "sections", "label": "How many sections the papers suggest", "default": "", "value": values.get("sections", ""), "low": 1, "high": 12, "hint": "Blank lets the model choose 3 or 4. Used only when the papers suggest the sections."},
    ]
    if library:
        fields.append({"variable": "candidates", "label": "How many of the closest papers to read", "default": "40", "value": values.get("candidates", ""), "low": 1, "high": 500, "unit": "papers", "hint": "The papers in your library closest to your points"})
    return fields


def mode_of(values):
    """Which of the three kinds of Ask a page shows: the one it names, else the one its other values fit."""
    if values.get("mode") in MODES:
        return values.get("mode")
    if values.get("answer_as") == "notes" or values.get("kind") in RESULT_KINDS:
        return "template"
    if values.getlist("stem"):
        return "chat"
    if values.get("list") or values.get("theme") or values.get("about") in ABOUT_OF_MODE["question"]:
        return "question"
    return "chat"


def pickable_papers():
    """Every prepared paper by its name, sorted, for the chat's Add a paper box."""
    folder = paths.chosen("pepa-prep", "results") / "text"
    if not folder.is_dir():
        return []
    papers = []
    for path in folder.glob("text_*.md"):
        papers.append(connections.named(path.stem[len("text_"):]))
    return sorted(papers, key=lambda paper: paper["name"].lower())


def picked(values):
    """What the chat's Add a paper box and its list menu add: {"text", "stems", "matches", "more"}.

    A name typed in full, or a part of a name only one paper holds, adds that paper; a part several papers hold
    gives them as "matches" to pick from, the first MATCHES_SHOWN of them, with "more" counting the rest.

    Raises:
        ValueError: a list name that is not allowed.
    """
    text = values.get("pick", "").strip()
    stems = []
    matches = []
    if text:
        for paper in pickable_papers():
            if paper["name"] == text:
                stems = [paper["stem"]]
            if text.lower() in paper["name"].lower() or text.lower() in paper["stem"].lower():
                matches.append(paper)
        if not stems and len(matches) == 1:
            stems = [matches[0]["stem"]]
    if stems:
        matches = []
    if values.get("add_list"):
        stems = stems + lists.read_list(values.get("add_list"))
    return {"text": text, "stems": stems, "matches": matches[:MATCHES_SHOWN], "more": max(0, len(matches) - MATCHES_SHOWN)}


def map_choices():
    """Every map, newest first, as the form's choices: its file and its name with when it was made."""
    choices = []
    for each in maps.all_maps():
        choices.append({"value": each["file"], "name": f"{each['title']}, {each['generated']}"})
    return choices


def theme_choices(map_file):
    """The themes of one map, each with the value the form sends for it."""
    field_map = maps.load_map(map_file)
    if field_map is None:
        return []
    choices = []
    for thread in field_map["threads"]:
        count = len(thread["bases"]) + len(thread["also_bases"])
        choices.append({"value": f"{field_map['file']}|{thread['id']}", "name": thread["name"], "count": count})
    return choices


def chosen_map(values, theme):
    """The map whose themes the form offers: the one asked for, else the chosen theme's, else the default map."""
    if values.get("theme_map"):
        return Path(values.get("theme_map")).name
    if theme:
        return theme.partition("|")[0]
    return maps.default_map()


def theme_stems(value):
    """The papers of the theme a form names as "map file|theme number", or [] when there is no such theme."""
    name, _, number = value.partition("|")
    field_map = maps.load_map(name)
    if field_map is None:
        return []
    for thread in field_map["threads"]:
        if str(thread["id"]) == number:
            return thread["bases"] + thread["also_bases"]
    return []


def chosen_papers(values, earlier, mode):
    """What a question is about: named "papers", a "list" or a "theme" with its papers, or the whole "library", and the "choices" offered.

    Args:
        earlier: a follow-up's papers so far, or None for a new question.
        mode: the kind of Ask, which sets what it can be about.

    Raises:
        ValueError: a list name that is not allowed.
    """
    list_name = values.get("list", "")
    theme = values.get("theme", "")
    stems = papers_of(values.getlist("shown") + values.getlist("stem"))
    if earlier is not None:
        added = []
        if list_name:
            added = lists.read_list(list_name)
        every = without_repeats(earlier + stems + added)
        return {"about": "papers", "papers": [connections.named(stem) for stem in every], "list_name": "", "list_papers": [], "theme": "", "theme_papers": [], "choices": {}}
    allowed = ABOUT_OF_MODE[mode]
    about = values.get("about", "")
    if about not in allowed:
        about = allowed[0]
        if list_name and "list" in allowed:
            about = "list"
        if theme and "theme" in allowed:
            about = "theme"
    list_papers = []
    if about == "list" and list_name:
        list_papers = lists.list_papers(list_name)
    theme_papers = []
    if about == "theme":
        theme_papers = maps.named_papers(theme_stems(theme))
    choices = {}
    for each in allowed:
        if each != "papers" or stems:
            choices[each] = ABOUT_WORDS[each]
    return {
        "about": about,
        "choices": choices,
        "papers": [connections.named(stem) for stem in stems],
        "list_name": list_name,
        "list_papers": list_papers,
        "theme": theme,
        "theme_papers": theme_papers,
    }


def ticked_stems(values, papers):
    """The chat's papers that are ticked: those the form sent back ticked once it has been shown, else every one."""
    if values.getlist("shown"):
        return papers_of(values.getlist("stem"))
    return [paper["stem"] for paper in papers]


def form_view(values, follow_up=None, short=False):
    """Everything the one Ask form shows, set to what `values` asks for, else the last run's choices.

    Args:
        values: the page's values, such as request.args.
        follow_up: {"file", "works"} of the conversation being followed up, or None for a new question.
        short: True for a paper page's panel: the question, what is read, the model and Ask.

    Raises:
        ValueError: a list name that is not allowed.
    """
    saved = saved_choices()
    earlier = None
    if follow_up is not None:
        earlier = follow_up["works"]
    mode = mode_of(values)
    kind = values.get("kind") if values.get("kind") in RESULT_KINDS else "notes"
    papers = chosen_papers(values, earlier, mode)
    library = papers["about"] == "library"
    notes = mode == "template" and kind == "notes" and follow_up is None and not short
    if notes:
        main = notes_fields(values, saved, library) + [read_field(values, saved)]
        more = [cite_field(values, saved)]
    elif short:
        main = [read_field(values, saved)]
        more = [passages_field(values)] + answer_fields(values, saved, False)
    else:
        main = [read_field(values, saved), passages_field(values)]
        more = answer_fields(values, saved, follow_up is not None)
    closest = None
    if library and not notes:
        closest = {"variable": "closest", "label": "How many of the closest papers to read", "default": "40", "value": values.get("closest", ""), "low": 1, "high": 500, "unit": "papers", "hint": "Each question finds the papers in your library closest to it and reads only those"}
    needs = ["generation", "embedding"] if library else ["generation"]
    return {
        "mode": mode,
        "modes": MODES,
        "kind": kind,
        "kinds": RESULT_KINDS,
        "about_choices": papers["choices"],
        "maps": map_choices(),
        "theme_map": chosen_map(values, papers["theme"]),
        "themes": theme_choices(chosen_map(values, papers["theme"])),
        "theme": papers["theme"],
        "theme_papers": papers["theme_papers"],
        "answer_as": "notes" if notes else "answer",
        "follow_up": follow_up["file"] if follow_up else "",
        "short": short,
        "question": values.get("question", ""),
        "pickable": pickable_papers() if (mode == "chat" or follow_up is not None) and not short else [],
        "about": papers["about"],
        "papers": papers["papers"],
        "ticked": ticked_stems(values, papers["papers"]),
        "list_name": papers["list_name"],
        "list_papers": papers["list_papers"],
        "closest": closest,
        "main": main,
        "more": more,
        "models": models.run_model_fields("pepa-review", values, None if notes else ["quality_model"]),
        "uses": models.uses_words(needs),
        "lists": lists.all_lists(),
    }


# ---- From the form to a run ----

def papers_folder():
    """Where the papers files a question or notes run reads are kept, made on first use."""
    folder = explore.texts_folder() / PAPERS_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def read_choice(form):
    """The parts read of each paper, as pepa-review's comma list.

    Raises:
        ValueError: nothing ticked.
    """
    parts = [part for part in form.getlist("read") if part in READ_PARTS]
    if not parts:
        raise ValueError("Tick what the model reads of each paper.")
    return ",".join(parts)


def length_choice(form):
    """An answer's length: short, medium, long, or a number of words.

    Raises:
        ValueError: an unknown length, or a number of words that is no whole number.
    """
    length = form.get("length", "medium")
    if length not in LENGTHS:
        raise ValueError("Choose the answer's length.")
    if length != "words":
        return length
    words = form.get("words", "").strip()
    if not words.isdigit() or int(words) == 0:
        raise ValueError("Give the length as a number of words, or choose short, medium or long.")
    return words


def papers_values(form, papers_path, notes):
    """The flags naming what a run is about: a papers file it writes, a list's file, or the whole library.

    Raises:
        ValueError: no paper picked, or no list or theme chosen.
    """
    about = form.get("about", "library")
    stems = None
    if form.get("conversation") or about == "papers":
        stems = papers_of(form.getlist("stem"))
        if not stems:
            raise ValueError("Pick at least one paper.")
    elif about == "theme":
        stems = theme_stems(form.get("theme", ""))
        if not stems:
            raise ValueError("Choose a theme.")
    if stems is not None:
        lines = [f"{stem}\n" for stem in stems]
        papers_path.write_text("".join(lines), encoding="utf-8")
        flag = "--papers"
        if notes:
            flag = "--list"
        return {flag: str(papers_path)}
    if about == "list":
        list_name = form.get("list", "")
        if not list_name:
            raise ValueError("Choose a list.")
        return {"--list": str(lists.list_path(list_name))}
    if notes:
        return {"--auto": "on", "--candidates": form.get("candidates", "").strip()}
    return {"--closest": form.get("closest", "").strip()}


def question_values(form, papers_path):
    """The values one question runs with, from the Ask form.

    Raises:
        ValueError: nothing ticked to read, no paper ticked, no list chosen, or an unknown choice.
    """
    values = {
        "--question": form.get("question", "").strip(),
        "--read": read_choice(form),
        "--passages": form.get("passages", "").strip(),
        "--length": length_choice(form),
        "--cite": form.get("cite", "author-year"),
        "--follow-ups": form.get("follow_ups", "on"),
        "--turns": form.get("turns", "all"),
    }
    conversation = Path(form.get("conversation", "")).name
    if conversation:
        if load_conversation(conversation) is None:
            raise ValueError("That conversation is no longer kept.")
        values["--conversation"] = conversation
    values.update(papers_values(form, papers_path, False))
    return values


def notes_values(form, papers_path):
    """The values a notes run takes from the Ask form, all but the points file.

    Raises:
        ValueError: an unknown structure, nothing ticked to read, no paper ticked or no list chosen.
    """
    structure = form.get("structure", "follow")
    if structure not in STRUCTURES:
        raise ValueError("Choose how the sections are found.")
    values = {
        "--structure": structure,
        "--read": read_choice(form),
        "--cite": form.get("cite", "author-year"),
    }
    if structure == "synthesise":
        values["--sections"] = form.get("sections", "").strip()
    values.update(papers_values(form, papers_path, True))
    return values


def question_job(form):
    """The job one question runs as: its conversation's file name, command, values and run chip label.

    Raises:
        ValueError: no question, or a choice the form does not accept.
    """
    question = form.get("question", "").strip()
    if not question:
        raise ValueError("Write a question first.")
    name = Path(form.get("conversation", "")).name or new_name()
    values = question_values(form, papers_folder() / f"{Path(name).stem}.txt")
    values["--conversation"] = name
    remember_choices(form)
    return {"name": name, "command": "ask", "values": values, "label": "Ask: " + question[:LABEL_LENGTH]}


def notes_job(form):
    """The job notes on the user's points run as: the notes' file name, command, values and run chip label.

    Raises:
        ValueError: no points, or a choice the form does not accept.
    """
    points = form.get("points", "").strip()
    if not points:
        raise ValueError("Write your points first, one per line.")
    points_path = explore.texts_folder() / explore.pasted_name(points)
    name = reviews.new_name(points_path)
    values = notes_values(form, papers_folder() / f"{Path(name).stem}.txt")
    points_path.write_text(points, encoding="utf-8")
    values["--input"] = str(points_path)
    values["--output"] = name
    remember_choices(form)
    count = len([line for line in points.splitlines() if line.strip()])
    label = f"Ask: notes on {count} points"
    if count == 1:
        label = "Ask: notes on 1 point"
    return {"name": name, "command": "review", "values": values, "label": label}


# ---- The size line ----

def missing_words(missing):
    """What the papers lack, in words: "3 papers have no paragraph rundown; they are read without it."."""
    counts = {}
    for line in missing:
        part = line.rpartition(": ")[2]
        counts[part] = counts.get(part, 0) + 1
    sentences = []
    for part, count in counts.items():
        lacking = READ_PARTS.get(part, part).lower()
        if count == 1:
            sentences.append(f"1 paper has no {lacking}; it is read without it.")
        else:
            sentences.append(f"{count:,} papers have no {lacking}; they are read without it.")
    return " ".join(sentences)


def price_words(estimate):
    """What a run costs at list price, in words."""
    if estimate["dollars"] is None:
        return "the price of this model is not known here"
    if estimate["dollars"] == 0:
        return "no cost, on your computer"
    return estimates.dollars_words(estimate["dollars"])


def size_words(estimate, limit, advice):
    """The size line from a worker's estimate: papers, tokens and price, and a warning when one request is too big for the model."""
    if "no_reply" in estimate:
        return {"words": estimate["no_reply"], "warn": True}
    model = models.model_words("claude|" + estimate["model"])
    request_tokens = estimate["input_tokens"] // max(1, estimate.get("calls", 1))
    sentences = []
    warn = bool(limit["tokens"]) and request_tokens > limit["tokens"]
    if warn:
        sentences.append(f"This is {request_tokens:,} tokens; the model takes {limit['tokens']:,}. {advice}")
    else:
        sentences.append(f"{connections.paper_count(estimate['papers'])}, about {estimate['input_tokens']:,} tokens in, {estimate['output_tokens']:,} out, on {model}: {price_words(estimate)}.")
    lacking = missing_words(estimate.get("missing", []))
    if lacking:
        sentences.append(lacking)
    return {"words": " ".join(sentences), "warn": warn, "dollars": estimate["dollars"]}


def worker_estimate(command_name, values, environment):
    """What pepa-review's --estimate prints for one run of a command with these values."""
    flags = jobs.form_flags(get_command("pepa-review", command_name), values)
    return jobs.json_reply("pepa-review", command_name, flags + ["--estimate"], environment)


def question_size(form, environment, limit):
    """The size line of one question, from pepa-review's own estimate with the flags the run would take.

    Raises:
        ValueError: a choice the form does not accept.
    """
    papers_path = papers_folder() / f"estimate-{time.monotonic_ns()}.txt"
    try:
        estimate = worker_estimate("ask", question_values(form, papers_path), environment)
    finally:
        papers_path.unlink(missing_ok=True)
    return size_words(estimate, limit, ANSWER_ADVICE)


def notes_size(form, environment, limit):
    """The size line of notes on the user's points, with about what they cost.

    Raises:
        ValueError: a choice the form does not accept.
    """
    stamp = time.monotonic_ns()
    papers_path = papers_folder() / f"estimate-{stamp}.txt"
    points_path = papers_folder() / f"estimate-{stamp}.md"
    points_path.write_text(form.get("points", ""), encoding="utf-8")
    try:
        values = notes_values(form, papers_path)
        values["--input"] = str(points_path)
        estimate = worker_estimate("review", values, environment)
    finally:
        papers_path.unlink(missing_ok=True)
        points_path.unlink(missing_ok=True)
    return size_words(estimate, limit, NOTES_ADVICE)
