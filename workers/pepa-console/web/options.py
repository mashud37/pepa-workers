"""Keep the run settings chosen on each app's page and hand them to its jobs as environment variables.
A blank setting is not sent; the app reads its own file.
"""
import json
import os

from web import paths
from web.settings import SETTINGS

OPTIONS_FILE_NAME = "options.json"
THINKING_CHOICES = {
    "off": "As little as the model allows",
    "usual": "The model's usual amount",
    "more": "More, for harder work",
}
THINKING_HINT = "Only for models that think; a model on this computer never does"

# Each app's settings: the environment variable it arrives in, its label, and either its choices,
# each value with the words shown for it, or the lowest and highest number it accepts. A setting
# with a "default" sends that value when nothing was chosen, so a console run never stops to ask.
OPTIONS = {
    "pepa-prep": [
        {"variable": "PEPAPREP_OCR_DPI", "label": "Sharpness for scanned pages, in dots per inch", "hint": "Higher reads small print better but takes longer", "default": "300", "low": 72, "high": 600},
        {"variable": "PEPAPREP_WORKERS", "label": "PDFs prepared at once", "default": "4", "low": 1, "high": 16},
    ],
    "pepa-sum": [
        {
            "variable": "PEPA_MODE",
            "label": "How to run",
            "default": "auto",
            "choices": {
                "auto": "Auto: the fastest for this many items",
                "serial": "One item at a time",
                "parallel": "Several items at once",
                "batch": "Batch: about half price, can take hours",
            },
        },
        {
            "variable": "PEPA_PARA_METHOD",
            "label": "Paragraph by paragraph",
            "default": "llm",
            "choices": {
                "llm": "Summed up by the model, billed to your key",
                "extractive": "Its key sentences, taken from the paper at no cost",
            },
        },
        {
            "variable": "PEPA_SPEED",
            "label": "Requests sent to the model at once",
            "default": "balanced",
            "choices": {
                "eco": "Few: for a new key, whose limits are low",
                "balanced": "Some: suits most keys",
                "turbo": "Many: finishes soonest, for a key with high limits",
            },
        },
        {"variable": "PEPA_RUNDOWN_PARAGRAPHS", "label": "Paragraphs sent to the model per rundown request", "default": "15", "low": 1, "high": 60, "place": "settings"},
        {"variable": "PEPA_QUOTES", "label": "Quotes kept per paper", "default": "12", "low": 1, "high": 50, "place": "settings"},
        {"variable": "PEPA_PARAGRAPH_MIN_CHARS", "label": "Shortest paragraph, in characters", "hint": "Shorter ones are joined to the next", "default": "400", "low": 50, "high": 3000, "place": "settings"},
        {"variable": "PEPA_PARAGRAPH_MAX_CHARS", "label": "Longest paragraph, in characters", "hint": "Longer ones are split", "default": "1500", "low": 200, "high": 6000, "place": "settings"},
        {"variable": "PEPA_MIN_TEXT_CHARS", "label": "Shortest text summarised, in characters", "default": "5000", "low": 0, "high": 100000, "place": "settings"},
        {"variable": "PEPA_ASK_ABOVE_DOLLARS", "label": "Ask before spending more than this many dollars", "default": "10", "low": 0, "high": 10000, "place": "settings"},
        {"variable": "PEPA_THINKING", "label": "How much the model thinks", "default": "usual", "choices": THINKING_CHOICES, "hint": THINKING_HINT, "place": "settings"},
        {"variable": "PEPA_MAX_TOKENS_BRIEF", "label": "Longest brief the model may write, in tokens", "default": "4000", "low": 1000, "high": 32000, "place": "settings"},
        {"variable": "PEPA_MAX_TOKENS_RUNDOWN_PARAGRAPH", "label": "Longest rundown sentence per paragraph, in tokens", "default": "60", "low": 20, "high": 400, "place": "settings"},
        {"variable": "PEPA_MAX_TOKENS_THINKING", "label": "Room for the model's thinking per request, in tokens", "default": "16000", "low": 1000, "high": 64000, "place": "settings"},
    ],
    "pepa-review": [
        {
            "variable": "PEPAREVIEW_USE_BIBLIO",
            "label": "Citations found by Look up citations",
            "default": "yes",
            "choices": {
                "yes": "Build notes around the most cited papers",
                "no": "Leave citations out of the notes",
            },
            "place": "settings",
        },
        {"variable": "PEPAREVIEW_ASK_ABOVE_DOLLARS", "label": "Ask before spending more than this many dollars", "default": "10", "low": 0, "high": 10000, "place": "settings"},
        {"variable": "PEPAREVIEW_THINKING", "label": "How much the model thinks", "default": "usual", "choices": THINKING_CHOICES, "hint": THINKING_HINT, "place": "settings"},
        {"variable": "PEPAREVIEW_MAX_TOKENS_ANSWER", "label": "Longest answer to a question, in tokens", "default": "2000", "low": 500, "high": 8000, "place": "settings"},
        {"variable": "PEPAREVIEW_MAX_TOKENS_NOTES", "label": "Longest notes written in one pass, in tokens", "default": "12000", "low": 2000, "high": 32000, "place": "settings"},
        {"variable": "PEPAREVIEW_MAX_TOKENS_PLAN", "label": "Longest section plan for notes, in tokens", "default": "1500", "low": 500, "high": 4000, "place": "settings"},
        {"variable": "PEPAREVIEW_MAX_TOKENS_SECTION", "label": "Longest single section of notes, in tokens", "default": "2200", "low": 500, "high": 8000, "place": "settings"},
        {"variable": "PEPAREVIEW_MAX_TOKENS_GAPS", "label": "Longest suggestions of missing papers for one section, in tokens", "default": "1200", "low": 300, "high": 4000, "place": "settings"},
        {"variable": "PEPAREVIEW_MAX_TOKENS_THEME", "label": "Longest description of one map theme, in tokens", "default": "1400", "low": 500, "high": 4000, "place": "settings"},
        {
            "variable": "PEPAREVIEW_TITLE_MATCH",
            "label": "How close a title must be to match",
            "hint": "When looking up citations, a title this close counts as the same paper",
            "default": "usual",
            "choices": {
                "strict": "Strict: nearly all the words",
                "usual": "Most of the words",
                "loose": "Loose: over half the words",
            },
            "place": "settings",
        },
        {"variable": "PEPAREVIEW_CROSSREF_CANDIDATES", "label": "Crossref results compared per title", "hint": "When looking up citations", "default": "3", "low": 1, "high": 20, "place": "settings"},
        {"variable": "PEPAREVIEW_GAPS_SECTION_CHARS", "label": "Most read of each section, in characters", "hint": "Of your text, when checking it", "default": "3000", "low": 500, "high": 20000, "place": "settings"},
        {"variable": "PEPAREVIEW_GAPS_BRIEF_CHARS", "label": "Most read of each brief, in characters", "hint": "Of each paper, when checking a text", "default": "400", "low": 100, "high": 5000, "place": "settings"},
        {"variable": "PEPAREVIEW_GAPS_PARAGRAPHS", "label": "Paragraphs per section", "hint": "When a text has no headings", "default": "4", "low": 1, "high": 20, "place": "settings"},
        {"variable": "PEPAREVIEW_PIECE_CHARS", "label": "Piece size, in characters", "hint": "When searching by a whole document", "default": "5000", "low": 1000, "high": 20000, "place": "settings"},
        {"variable": "PEPAREVIEW_MAP_WEIGHT_MEANING", "label": "Map: weight of meaning, per cent", "default": "60", "low": 0, "high": 100, "place": "settings"},
        {"variable": "PEPAREVIEW_MAP_WEIGHT_TITLE", "label": "Map: weight of title words, per cent", "default": "20", "low": 0, "high": 100, "place": "settings"},
        {"variable": "PEPAREVIEW_MAP_WEIGHT_LITERATURE", "label": "Map: weight of shared literature, per cent", "hint": "The literature each paper draws on", "default": "20", "low": 0, "high": 100, "place": "settings"},
        {"variable": "PEPAREVIEW_MAP_WEIGHT_CITATIONS", "label": "Map: weight of who cites whom, per cent", "hint": "When grouping by both", "default": "15", "low": 0, "high": 100, "place": "settings"},
        {"variable": "PEPAREVIEW_MAP_MIN_THEMES", "label": "Map: fewest themes it looks for", "default": "6", "low": 2, "high": 30, "place": "settings"},
        {"variable": "PEPAREVIEW_MAP_MAX_THEMES", "label": "Map: most themes it looks for", "default": "40", "low": 5, "high": 100, "place": "settings"},
        {"variable": "PEPAREVIEW_MAP_SMALLEST", "label": "Map: fewest papers to split", "hint": "A list or theme needs this many papers to be split into themes", "default": "6", "low": 3, "high": 50, "place": "settings"},
    ],
    "pepa-plan": [
        {
            "variable": "PEPAPLAN_MODE",
            "label": "How to run",
            "default": "auto",
            "choices": {
                "auto": "Auto: the fastest for this many items",
                "serial": "One at a time",
                "parallel": "Several at once",
                "batch": "Batch: about half price, can take hours",
            },
        },
        {"variable": "PEPAPLAN_CONCURRENCY", "label": "Requests sent to the model at once", "default": "8", "low": 1, "high": 32},
        {"variable": "PEPAPLAN_ASK_ABOVE_DOLLARS", "label": "Ask before spending more than this many dollars", "default": "10", "low": 0, "high": 10000, "place": "settings"},
        {"variable": "PEPAPLAN_THINKING", "label": "How much the model thinks", "default": "usual", "choices": THINKING_CHOICES, "hint": THINKING_HINT, "place": "settings"},
        {"variable": "PEPAPLAN_MAX_TOKENS_PER_SENTENCE", "label": "Room per sentence, in tokens", "hint": "When labelling what each paragraph does", "default": "16", "low": 8, "high": 64, "place": "settings"},
        {"variable": "PEPAPLAN_MAX_TOKENS_OUTLINE", "label": "Longest outline, in tokens", "default": "4000", "low": 1000, "high": 32000, "place": "settings"},
        {"variable": "PEPAPLAN_MAX_TOKENS_FEEDBACK", "label": "Longest feedback on a text's argument, in tokens", "default": "4000", "low": 1000, "high": 32000, "place": "settings"},
    ],
}


# ---- The store ----

def store_file():
    """Where the run settings are kept: beside the key store, outside the workspace."""
    return SETTINGS["keys_file"].parent / OPTIONS_FILE_NAME


def load_store():
    """Every value chosen so far, as {app: {variable: value}}; a setting never chosen is absent."""
    if not store_file().exists():
        return {}
    return json.loads(store_file().read_text(encoding="utf-8"))


def save_store(store):
    """Write the store through a temporary file, so a crash never leaves half a file behind."""
    paths.write_json(store_file(), store)


# ---- Saving one app's card ----

def checked_value(option, value):
    """The value as it is stored, after checking it is one the setting accepts.

    Raises:
        ValueError: a value outside the setting's choices or range.
    """
    if "choices" in option:
        if value not in option["choices"]:
            raise ValueError(f"{option['label']}: choose one of {', '.join(option['choices'])}.")
        return value
    if not value.isdigit() or not option["low"] <= int(value) <= option["high"]:
        raise ValueError(f"{option['label']}: give a whole number from {option['low']} to {option['high']}.")
    return value


def in_place(option, place):
    """Whether a setting belongs where it is being shown: "run" for the run dialog, "settings" for the worker's Settings, or None for both."""
    return place is None or option.get("place", "run") == place


def save_choices(app_name, form, place=None):
    """Check and store the settings of one app shown in one place; a blank field goes back to the usual value.

    Raises:
        ValueError: the app has no settings, or a value the setting does not accept.
    """
    if app_name not in OPTIONS:
        raise ValueError(f"{app_name} has no settings here.")
    store = load_store()
    chosen = dict(store.get(app_name, {}))
    for option in OPTIONS[app_name]:
        if not in_place(option, place):
            continue
        value = form.get(option["variable"], "").strip()
        chosen.pop(option["variable"], None)
        if value:
            chosen[option["variable"]] = checked_value(option, value)
    store[app_name] = chosen
    save_store(store)


# ---- What a job receives ----

def environment_for(app_name):
    """The settings a job of this app receives. A variable already set in the console's own environment wins."""
    chosen = load_store().get(app_name, {})
    environment = {}
    for option in OPTIONS.get(app_name, []):
        value = chosen.get(option["variable"], option.get("default", ""))
        if value and not os.environ.get(option["variable"]):
            environment[option["variable"]] = value
    return environment


def card_view(app_name, place=None):
    """An app's settings shown in one place, each with the value chosen, grouped in the order they are listed."""
    chosen = load_store().get(app_name, {})
    fields = []
    for option in OPTIONS.get(app_name, []):
        if not in_place(option, place):
            continue
        field = dict(option)
        field["value"] = chosen.get(option["variable"], "")
        fields.append(field)
    return fields
