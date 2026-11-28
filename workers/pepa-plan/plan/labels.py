"""Check an outline's paragraph tags against the move labels and ask once for the wrong ones to be replaced.
pepa-draft places each paragraph in a section by its move label.
"""
import re

import config
from backends import llm, prompt

PARAGRAPH_PATTERN = re.compile(r"^(\s*\d+[.)]\s*)(.*)$")
BARE_LABEL_PATTERN = re.compile(r"^([A-Z_]+)(\s*:.*)$")
TAG_PATTERN = re.compile(r"^\[([^\]]+)\]")
KNOWN_MOVES = prompt.MOVE_VOCABULARY.split(", ")


def bracket_bare_labels(outline):
    """Put square brackets round a move label a paragraph line gives without them, as in '3. GAP: ...'."""
    lines = []
    for line in outline.splitlines():
        paragraph = PARAGRAPH_PATTERN.match(line)
        if paragraph:
            bare = BARE_LABEL_PATTERN.match(paragraph.group(2))
            if bare and bare.group(1) in KNOWN_MOVES:
                line = f"{paragraph.group(1)}[{bare.group(1)}]{bare.group(2)}"
        lines.append(line)
    return "\n".join(lines)


def wrong_tags(outline):
    """Each paragraph tag that is not a move label, listed once, and how many paragraphs carry no tag."""
    unknown = []
    untagged = 0
    for line in outline.splitlines():
        paragraph = PARAGRAPH_PATTERN.match(line)
        if not paragraph:
            continue
        tag = TAG_PATTERN.match(paragraph.group(2))
        if not tag:
            untagged += 1
        elif tag.group(1) not in KNOWN_MOVES and tag.group(1) not in unknown:
            unknown.append(tag.group(1))
    return {"unknown": unknown, "untagged": untagged}


def with_move_labels(outline):
    """The outline with every paragraph tagged by a move label: one more model call when brackets alone do not fix it."""
    outline = bracket_bare_labels(outline)
    wrong = wrong_tags(outline)
    if not wrong["unknown"] and not wrong["untagged"]:
        return outline
    problems = []
    if wrong["unknown"]:
        problems.append("these tags are not move labels: " + "; ".join(wrong["unknown"]))
    if wrong["untagged"]:
        problems.append(f"{wrong['untagged']} numbered paragraphs have no [MOVE] tag")
    feedback = (
        "Fix the tags only: " + ", and ".join(problems) + ". "
        "Give every numbered paragraph the one move label that fits it best. Change nothing else."
    )
    revised = llm.complete(
        prompt.refine_system(),
        prompt.refine_prompt(outline, feedback),
        max_tokens=config.MAX_TOKENS_OUTLINE,
        quality=True,
    )
    return bracket_bare_labels(revised)
