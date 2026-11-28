"""Find the indexed papers closest to a document, such as a draft or a paper not in the corpus.
The console's Search page reads each run's file.
"""
import json
import os
from datetime import datetime
from pathlib import Path

import config
from cli import costs, ui
from corpus.metadata import list_bases
from paper_names import paper_name

MOST_PIECES = 40
# A conservative count for an estimate: real English text runs closer to four characters a token.
CHARS_PER_TOKEN = 3
# List prices in US dollars per million input tokens; a provider missing here has no known price.
PRICE_PER_MILLION = {
    "gemini/gemini-embedding-001": 0.15,
}
OPENAI_PRICE_PER_MILLION = {
    "text-embedding-3-small": 0.02,
    "text-embedding-3-large": 0.13,
    "text-embedding-ada-002": 0.10,
}
OPENAI_ADDRESS = os.environ.get("PEPA_OPENAI_ADDRESS", "https://api.openai.com/v1")
LOCAL_PROVIDERS = [
    "ollama",
]


def pieces_of(text):
    """The document cut into pieces the size the index embeds."""
    pieces = []
    for start in range(0, len(text), config.PIECE_CHARS):
        piece = text[start:start + config.PIECE_CHARS].strip()
        if piece:
            pieces.append(piece)
    return pieces


def spread_out(pieces):
    """At most MOST_PIECES of the pieces, taken evenly from start to end, so a long document is compared throughout."""
    if len(pieces) <= MOST_PIECES:
        return pieces
    step = len(pieces) / MOST_PIECES
    chosen = []
    for number in range(MOST_PIECES):
        chosen.append(pieces[int(number * step)])
    return chosen


def estimate(pieces):
    """How much embedding the pieces takes: tokens, and dollars at list price or None when unknown."""
    embed = config.embed_config()
    if not embed["provider"]:
        raise SystemExit(config.EMBED_MISSING)
    characters = sum(len(piece) for piece in pieces)
    tokens = -(-characters // CHARS_PER_TOKEN)
    model = f"{embed['provider']}/{embed['model']}"
    dollars = None
    if embed["provider"] in LOCAL_PROVIDERS:
        dollars = 0.0
    elif model in PRICE_PER_MILLION:
        dollars = tokens * PRICE_PER_MILLION[model] / 1_000_000
    on_openai = (config.setting("embed_base_url") or "").rstrip("/") == OPENAI_ADDRESS.rstrip("/")
    if on_openai and embed["model"] in OPENAI_PRICE_PER_MILLION:
        dollars = tokens * OPENAI_PRICE_PER_MILLION[embed["model"]] / 1_000_000
    return {"pieces": len(pieces), "tokens": tokens, "model": model, "dollars": dollars}


def closest(pieces, count, wanted):
    """The count indexed papers closest to the pieces' average direction, closest first; only those in `wanted` unless it is None."""
    import numpy as np

    from index.embeddings import embed
    from index.store import checked_index
    index = checked_index()
    vectors = np.array(embed(pieces)["vectors"], dtype=float)
    vectors = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
    centre = vectors.mean(axis=0)
    matrix = np.array(index["vectors"], dtype=float)
    scores = matrix @ centre / (np.linalg.norm(matrix, axis=1) * np.linalg.norm(centre) + 1e-9)
    found = []
    for position in np.argsort(scores)[::-1]:
        record = index["records"][position]
        if wanted is not None and record["base"] not in wanted:
            continue
        if len(found) == count:
            break
        found.append({
            "base": record["base"],
            "name": paper_name(record["base"]),
            "authors": record["authors"],
            "title": record["title"],
            "score": round(float(scores[position]), 3),
        })
    return found


def save(path, cost, found):
    """Keep one run's papers in output/, since every run is paid for, and return the file written."""
    when = datetime.now()
    out = config.OUTPUT_DIR / f"similar_{path.stem}_{when.strftime('%Y%m%d_%H%M%S')}.json"
    record = {
        "input": path.name,
        "when": when.isoformat(timespec="seconds"),
        "pieces": cost["pieces"],
        "model": cost["model"],
        "results": found,
    }
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def run(options):
    """Find and keep the papers closest to a document.

    Args:
        options: "input_file", "count", "only_estimate", "as_json", "list_file" and "approved", as manage.py parses them.
    """
    path = Path(options["input_file"])
    if not path.is_file():
        raise SystemExit(f"No file at {options['input_file']}")
    every_piece = pieces_of(path.read_text(encoding="utf-8", errors="replace"))
    if not every_piece:
        raise SystemExit(f"{path.name} holds no text")
    pieces = spread_out(every_piece)
    cost = estimate(pieces)
    cost["pieces_total"] = len(every_piece)
    if options["only_estimate"]:
        print(json.dumps(cost))
        return
    costs.approve_spending(cost, options["approved"])
    as_json = options["as_json"]
    if not as_json:
        ui.header("Papers closest to a document")
        ui.info(f"{path.name}: {cost['pieces']} of {cost['pieces_total']} piece(s), spread through the text, about {cost['tokens']:,} tokens with {cost['model']}")
    wanted = None
    if options["list_file"]:
        wanted = set(list_bases(options["list_file"]))
    found = closest(pieces, options["count"], wanted)
    saved = save(path, cost, found)
    if as_json:
        print(json.dumps({"results": found, "pieces": cost["pieces"], "pieces_total": cost["pieces_total"], "saved": saved.name}))
        return
    ui.table(found, ["score", "name"])
    ui.ok(f"saved {saved}")
