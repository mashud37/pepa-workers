"""Answer one question about the literature and keep it in a conversation file in output/.
The console's Ask page runs each question as a job and reads the kept conversations.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

import config
from backends import llm
from backends import prompt as prompts
from cli import costs, items, ui
from corpus import read_parts
from corpus.metadata import list_bases

LENGTH_WORDS = {
    "short": 150,
    "medium": 400,
    "long": 800,
}
# A conservative count of the tokens an answer spends per word, its suggested follow-ups included.
TOKENS_PER_WORD = 2
CONVERSATION_NAME = "ask_%Y%m%d_%H%M%S.json"


def words_for(length):
    """The words an answer aims at: short, medium or long, or a number of words given outright."""
    if length in LENGTH_WORDS:
        return LENGTH_WORDS[length]
    if length.isdigit() and int(length) > 0:
        return int(length)
    raise SystemExit("--length takes short, medium, long or a number of words.")


def answer_tokens(words):
    """The output room an answer of this many words needs, never below the usual answer limit."""
    return max(config.MAX_TOKENS_ANSWER, words * TOKENS_PER_WORD)


def load_conversation(name):
    """A kept conversation by its file name in output/, or None when there is none by that name yet."""
    path = config.OUTPUT_DIR / Path(name).name
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def earlier_text(conversation, turns):
    """The conversation's earlier questions and answers as text: the last `turns` of them, or all."""
    if conversation is None:
        return ""
    kept = conversation["turns"]
    if turns != "all":
        if not turns.isdigit():
            raise SystemExit("--turns takes a number or all.")
        count = int(turns)
        if count < len(kept):
            kept = kept[len(kept) - count:]
    lines = []
    for turn in kept:
        lines.append(f"Question: {turn['question']}\n\nAnswer: {turn['answer']}")
    return "\n\n---\n\n".join(lines)


def named_papers(options, conversation):
    """The papers named for this question: the list file's, else the conversation's own, else None to search the library."""
    if options["papers"]:
        return list_bases(options["papers"])
    if conversation is not None:
        return conversation["works"]
    return None


def closest_papers(question, count):
    """The count papers in the whole library closest to the question, by meaning and by words."""
    from index.store import retrieve_hybrid
    items.stage("Finding the closest papers")
    hits = retrieve_hybrid(question, k=count)
    if not hits:
        raise SystemExit("No papers to answer from. Is the review index built?")
    ui.info(f"chose the {len(hits)} papers closest to the question:")
    bases = []
    for hit in hits:
        bases.append(hit["base"])
    return bases


def ask_estimate(options, conversation, how, words):
    """What one question costs: the papers it reads, its input and output tokens, and the parts papers lack."""
    bases = named_papers(options, conversation)
    missing = []
    if bases is None:
        count = min(options["closest"], len(read_parts.library_bases()))
        input_chars = count * read_parts.mean_reading_chars(how)
    else:
        reading = read_parts.read_papers(bases, how)
        count = len(bases)
        input_chars = read_parts.reading_chars(reading)
        missing = reading["missing"]
    input_chars += len(options["question"]) + len(earlier_text(conversation, options["turns"]))
    cost = costs.estimate([{"input_chars": input_chars, "output_tokens": answer_tokens(words)}], quality=True)
    return {
        "papers": count,
        "input_tokens": cost["input_tokens"],
        "output_tokens": cost["output_tokens"],
        "dollars": cost["dollars"],
        "model": cost["model"],
        "missing": missing,
    }


def keep_turn(options, conversation, how, reading, answer):
    """Add the question and its answer to the conversation file, with what was read and the model, and return the file written."""
    now = datetime.now()
    name = options["conversation"] or now.strftime(CONVERSATION_NAME)
    kept = {"title": options["question"], "list": "", "works": [], "turns": []}
    if conversation is not None:
        kept = dict(conversation)
    if options["papers"]:
        kept["list"] = Path(options["papers"]).stem
    papers_read = []
    works = []
    for paper in reading["papers"]:
        papers_read.append({"base": paper["base"], "tokens": len(paper["text"]) // costs.CHARS_PER_TOKEN})
        works.append(paper["base"])
    turn = {
        "question": options["question"],
        "answer": answer,
        "when": now.isoformat(timespec="seconds"),
        "model": config.model_names()["quality"],
        "read": {"parts": how["parts"], "passages": how["passages"], "papers": papers_read},
    }
    kept["works"] = works
    kept["turns"] = kept["turns"] + [turn]
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = config.OUTPUT_DIR / Path(name).name
    path.write_text(json.dumps(kept, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def run(options):
    """Answer one question from the papers named, the conversation's own, or the closest in the library.

    Args:
        options: "question", "conversation", "papers", "closest", "read", "passages", "length",
            "cite", "follow_ups", "turns", "only_estimate" and "approved", as manage.py parses them.
    """
    how = {"parts": read_parts.parse_parts(options["read"]), "question": options["question"], "passages": options["passages"], "brief_chars": None}
    words = words_for(options["length"])
    conversation = load_conversation(options["conversation"]) if options["conversation"] else None
    estimate = ask_estimate(options, conversation, how, words)
    if options["only_estimate"]:
        print(json.dumps(estimate))
        return
    if not options["question"]:
        raise SystemExit("Ask a question with --question.")
    costs.approve_spending(estimate, options.get("approved"))

    bases = named_papers(options, conversation)
    chosen = 0 if bases is None else len(bases)
    if bases is None:
        bases = closest_papers(options["question"], options["closest"])
    items.stage(f"Reading {len(bases)} papers")
    reading = read_parts.read_papers(bases, how)
    read_parts.report_reading(reading)

    items.stage("Writing the answer")
    system = prompts.ask_system(options["cite"], options["follow_ups"] == "on", chosen)
    papers_text = prompts.papers_block(reading["papers"], options["cite"])
    prompt = prompts.ask_prompt(options["question"], papers_text, earlier_text(conversation, options["turns"]), words)
    answer = llm.complete(system, prompt, max_tokens=answer_tokens(words), quality=True)
    if options["cite"] == "numbered":
        answer = answer.rstrip() + "\n\n" + prompts.source_list(answer, reading["papers"])

    path = keep_turn(options, conversation, how, reading, answer)
    print(answer)
    print(f"\nKept in {path}", file=sys.stderr)
    costs.report_usage()
