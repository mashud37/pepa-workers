"""Keep the run settings chosen on each app's page and hand them to its jobs as environment variables.
A blank setting is not sent; the app reads its own file.
"""
import json
import os

from web.settings import SETTINGS

OPTIONS_FILE_NAME = "options.json"

# Each app's settings: the environment variable it arrives in, its label, and either its choices,
# each value with the words shown for it, or the lowest and highest number it accepts. A setting
# with a "default" sends that value when nothing was chosen, so a console run never stops to ask.
OPTIONS = {
    "pepa-prep": [
        {"variable": "PEPAPREP_OCR_DPI", "label": "Sharpness for reading scanned pages, in dots per inch: higher reads small print better but takes longer", "default": "300", "low": 72, "high": 600},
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
        {"variable": "PEPA_CONTEXT_TOKENS", "label": "Longest paper a model on this computer reads whole, in tokens (a token is about three quarters of a word)", "default": "32768", "low": 16384, "high": 2000000},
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
        },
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
    path = store_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(store, indent=2), encoding="utf-8")
    os.replace(temporary, path)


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


def save_choices(app_name, form):
    """Check and store one app's settings card; a blank field leaves that setting to the app's own file.

    Raises:
        ValueError: the app has no settings, or a value the setting does not accept.
    """
    if app_name not in OPTIONS:
        raise ValueError(f"{app_name} has no settings here.")
    chosen = {}
    for option in OPTIONS[app_name]:
        value = form.get(option["variable"], "").strip()
        if value:
            chosen[option["variable"]] = checked_value(option, value)
    store = load_store()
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


def asked_environment(app_name, asked):
    """The settings a form being filled in asks for, checked, as the variables one job receives.

    Raises:
        ValueError: a value the setting does not accept.
    """
    environment = {}
    for option in OPTIONS.get(app_name, []):
        value = asked.get(option["variable"], "").strip()
        if value:
            environment[option["variable"]] = checked_value(option, value)
    return environment


def asked_view(app_name, asked):
    """The settings card with each value taken from a form being filled in, else from the stored choice."""
    fields = card_view(app_name)
    for field in fields:
        if asked.get(field["variable"]):
            field["value"] = asked[field["variable"]]
    return fields


def card_view(app_name):
    """The settings card on an app's page: each setting with the value chosen, or none for an app without settings."""
    chosen = load_store().get(app_name, {})
    fields = []
    for option in OPTIONS.get(app_name, []):
        field = dict(option)
        field["value"] = chosen.get(option["variable"], "")
        fields.append(field)
    return fields
