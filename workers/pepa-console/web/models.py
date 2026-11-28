"""Keep the models offered to every run form, the last one each form used, and the embedding choice.
Every run form and job reads them without asking a server.
"""
import json
import os
import urllib.error
import urllib.request

from web import folders, keys, paths
from web.settings import SETTINGS

MODELS_FILE_NAME = "models.json"
LIST_TIMEOUT_SECONDS = 8
OPENAI_ADDRESS = os.environ.get("PEPA_OPENAI_ADDRESS", "https://api.openai.com/v1")
# OpenAI lists every model it serves; these words mark the ones that cannot write a summary.
OPENAI_NOT_FOR_WRITING = [
    "audio",
    "realtime",
    "transcribe",
    "tts",
    "image",
    "embedding",
    "moderation",
    "search",
    "whisper",
    "dall-e",
]
COMPUTER_CONTEXT_TOKENS = 32768
BLANK_EMBEDDING = {
    "provider": "",
    "base_url": "",
    "model": "",
}

# The providers a model can come from; OpenAI and a server on this computer both speak OpenAI's chat format.
ROUTES = {
    "claude": {"label": "Anthropic", "backend": "anthropic", "detail": "Claude models, with a key"},
    "openai": {"label": "OpenAI", "backend": "openai-compatible", "detail": "GPT models, with a key"},
    "computer": {"label": "This computer", "backend": "openai-compatible", "detail": "Ollama, LM Studio, vLLM or llama.cpp"},
}

# Prices are list prices in US dollars per million tokens, input then output.
CLAUDE_MODELS = [
    {"value": "claude-haiku-4-5-20251001", "label": "Claude Haiku 4.5", "detail": "Fastest and cheapest · $1 per million tokens read, $5 per million written"},
    {"value": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5", "detail": "Better writing · $2 per million tokens read, $10 per million written"},
    {"value": "claude-opus-5-5", "label": "Claude Opus 5.5", "detail": "Strongest · $4 per million tokens read, $20 per million written"},
]
CLAUDE_DETAILS = {model["value"]: model["detail"] for model in CLAUDE_MODELS}
# The most a model reads in one request, in tokens, by provider; a server on this computer takes the Models page's number.
CONTEXT_TOKENS = {
    "claude": 200000,
    "openai": 128000,
}

# Each app's one or two model slots: what the slot does, the app's own Claude default, and the
# variable the choice arrives in for Claude and for an OpenAI-compatible server.
GENERATION = {
    "pepa-sum": {
        "backend": "PEPA_BACKEND",
        "base_url": "PEPA_LLM_BASE_URL",
        "slots": [
            {"setting": "model", "label": "Model", "help": "Writes each paper's summary.", "default": "claude-haiku-4-5-20251001", "anthropic": "PEPA_ANTHROPIC_MODEL", "openai-compatible": "PEPA_LLM_MODEL"},
        ],
    },
    "pepa-review": {
        "backend": "PEPAREVIEW_BACKEND",
        "base_url": "PEPAREVIEW_LLM_BASE_URL",
        "slots": [
            {"setting": "model", "label": "Model for the many short steps", "help": "Sorts and labels papers, one small call each.", "default": "claude-haiku-4-5-20251001", "anthropic": "PEPAREVIEW_ANTHROPIC_MODEL", "openai-compatible": "PEPAREVIEW_LLM_MODEL"},
            {"setting": "quality_model", "label": "Model for the writing", "help": "Writes the answers, notes, checks and theme descriptions.", "default": "claude-sonnet-5-5", "anthropic": "PEPAREVIEW_REVIEW_MODEL", "openai-compatible": "PEPAREVIEW_LLM_QUALITY_MODEL"},
        ],
    },
    "pepa-plan": {
        "backend": "PEPAPLAN_BACKEND",
        "base_url": "PEPAPLAN_LLM_BASE_URL",
        "slots": [
            {"setting": "model", "label": "Model for the many short steps", "help": "Notes what each paragraph does.", "default": "claude-haiku-4-5-20251001", "anthropic": "PEPAPLAN_ANTHROPIC_MODEL", "openai-compatible": "PEPAPLAN_LLM_MODEL"},
            {"setting": "quality_model", "label": "Model for the writing", "help": "Writes the outline and the feedback.", "default": "claude-sonnet-5-5", "anthropic": "PEPAPLAN_REVIEW_MODEL", "openai-compatible": "PEPAPLAN_LLM_QUALITY_MODEL"},
        ],
    },
}
# The variable a worker reads the longest text a model on this computer takes from.
COMPUTER_CONTEXT_VARIABLES = {
    "pepa-sum": "PEPA_CONTEXT_TOKENS",
}

EMBEDDING = {
    "pepa-review": {
        "provider": "PEPAREVIEW_EMBED_PROVIDER",
        "base_url": "PEPAREVIEW_EMBED_BASE_URL",
        "model": "PEPAREVIEW_EMBED_MODEL",
    },
}
# Embeddings by "openai" reach the apps as an OpenAI-compatible provider at OpenAI's address.
EMBED_PROVIDERS = [
    {"value": "gemini", "label": "Gemini", "detail": "Google's embeddings, with a key"},
    {"value": "openai", "label": "OpenAI", "detail": "OpenAI's embeddings, with a key"},
    {"value": "openai-compatible", "label": "This computer", "detail": "Ollama, LM Studio, vLLM or llama.cpp"},
]

# Addresses offered for a server on this computer; any other address works the same way.
ADDRESSES = {
    "computer": [
        {"value": "http://localhost:11434/v1", "label": "Ollama"},
        {"value": "http://localhost:1234/v1", "label": "LM Studio"},
        {"value": "http://localhost:8000/v1", "label": "vLLM"},
        {"value": "http://localhost:8080/v1", "label": "llama.cpp server"},
    ],
}
LOCAL_HOSTS = [
    "localhost",
    "127.0.0.1",
]

KEY_FOR_ROUTE = {
    "claude": "ANTHROPIC_API_KEY",
    "openai": "PEPA_LLM_API_KEY",
    "computer": "",
}
KEY_FOR_EMBEDDING = {
    "gemini": "GEMINI_API_KEY",
    "openai": "PEPA_EMBED_API_KEY",
    "openai-compatible": "",
}
# The name a key typed into a form is stored under, by the variable it arrives in.
KEY_NAMES = {
    "ANTHROPIC_API_KEY": "claude",
    "PEPA_LLM_API_KEY": "openai",
    "GEMINI_API_KEY": "gemini",
    "PEPA_EMBED_API_KEY": "openai-embeddings",
    "OPENALEX_API_KEY": "openalex",
}
# A run form's model fields are named with this prefix and the slot's setting, such as run_model|model.
RUN_FIELD_PREFIX = "run_model|"
# A model in the offered list is written "provider|model", such as "claude|claude-haiku-4-5-20251001".
OFFER_FIELD = "offer"


# ---- The store ----

def store_file():
    """Where the model choices are kept: beside the key store, outside the workspace."""
    return SETTINGS["keys_file"].parent / MODELS_FILE_NAME


def offered_from_old(data):
    """The offered list for a store written before there was one: Claude's models with a key, and each model chosen per worker."""
    offered = []
    if any_key(KEY_FOR_ROUTE["claude"]):
        for model in CLAUDE_MODELS:
            offered.append("claude|" + model["value"])
    address = ""
    for chosen in data.get("generation", {}).values():
        route = chosen.get("route", "")
        if route not in ("openai", "computer"):
            continue
        if route == "computer":
            address = address or chosen.get("base_url", "")
        for setting in ("model", "quality_model"):
            wanted = route + "|" + chosen.get(setting, "")
            if chosen.get(setting) and wanted not in offered:
                offered.append(wanted)
    return {"offered": offered, "address": address}


def load_store():
    """Every choice made on the Models page and in run forms, with blanks for anything not chosen yet."""
    data = {}
    if store_file().exists():
        data = json.loads(store_file().read_text(encoding="utf-8"))
    if "offered" not in data:
        data.update(offered_from_old(data))
    embedding = dict(BLANK_EMBEDDING)
    embedding.update(data.get("embedding", {}))
    return {
        "offered": data.get("offered", []),
        "address": data.get("address", ""),
        "computer_context": int(data.get("computer_context") or COMPUTER_CONTEXT_TOKENS),
        "last": data.get("last", {}),
        "embedding": embedding,
    }


def save_store(store):
    """Write the store through a temporary file, so a crash never leaves half a file behind."""
    paths.write_json(store_file(), store)


# ---- Saving the page ----

def check_server(base_url, model, what):
    """Refuse an OpenAI-compatible choice without a web address and a model name.

    Raises:
        ValueError: the address is missing or not a web address, or the model is missing.
    """
    if not base_url.startswith(("http://", "https://")):
        raise ValueError(f"{what}: the server address must start with http:// or https://.")
    if not model:
        raise ValueError(f"{what}: name the model the server should use.")


def save_choices(form):
    """Check and store the Models page: the ticked models, the address and context of a server on this computer, and the embedding choice.

    Raises:
        ValueError: an unknown provider, a server address that is no web address, or a context that is no number.
    """
    store = load_store()
    offered = []
    for value in form.getlist(OFFER_FIELD):
        route, _, model = value.partition("|")
        if route in ROUTES and model and value not in offered:
            offered.append(value)
    address = form.get("address", "").strip()
    if address and not address.startswith(("http://", "https://")):
        raise ValueError("This computer: the server address must start with http:// or https://.")
    context = form.get("computer_context", "").strip() or str(COMPUTER_CONTEXT_TOKENS)
    if not context.isdigit() or int(context) < 2048:
        raise ValueError("This computer: give the longest text its model reads as a whole number of tokens, 2048 or more.")
    store["offered"] = offered
    store["address"] = address
    store["computer_context"] = int(context)

    embedding = {}
    for setting in BLANK_EMBEDDING:
        embedding[setting] = form.get(f"embedding|{setting}", "").strip()
    known = [choice["value"] for choice in EMBED_PROVIDERS]
    if embedding["provider"] and embedding["provider"] not in known:
        raise ValueError(f"There is no embedding provider called {embedding['provider']}.")
    if embedding["provider"] == "openai":
        embedding["base_url"] = OPENAI_ADDRESS
    if embedding["provider"] in ("openai", "openai-compatible"):
        check_server(embedding["base_url"], embedding["model"], "Embeddings")
    store["embedding"] = embedding
    save_store(store)


def save_typed_keys(form):
    """Store each key typed into a form and give it to every app that reads its variable.

    Returns:
        how many keys were saved.
    """
    saved = 0
    for variable, name in KEY_NAMES.items():
        for value in form.getlist(f"key|{variable}"):
            if value.strip():
                keys.use_everywhere(name, variable, value.strip())
                saved += 1
                break
    return saved


# ---- Listing a server's models ----

def server_key(app_name):
    """The key a server lookup sends: the console's environment first, then the key store."""
    variable = "PEPA_EMBED_API_KEY" if app_name == "embedding" else "PEPA_LLM_API_KEY"
    if os.environ.get(variable):
        return os.environ[variable]
    store_app = "pepa-review" if app_name == "embedding" else "pepa-sum"
    return keys.environment_for(store_app).get(variable, "")


def writes_text(name):
    """True when an OpenAI model name is not one of its audio, image, embedding or search models."""
    for word in OPENAI_NOT_FOR_WRITING:
        if word in name:
            return False
    return True


def list_models(app_name, route, base_url, typed_key):
    """The model names a provider offers this key, asked from its /models address; for OpenAI, only those that write text.

    Args:
        app_name: "embedding" for the embedding card, anything else for writing models.
        typed_key: a key pasted on the page but not saved yet, used before the stored one.

    Raises:
        ValueError: the address is not a web address, a key is missing, or the server refused or did not answer.
    """
    if route == "openai":
        base_url = OPENAI_ADDRESS
    if not base_url.startswith(("http://", "https://")):
        raise ValueError("Enter the server address first; it starts with http:// or https://.")
    key = typed_key
    if route == "openai" and not key:
        key = server_key(app_name)
    if route == "openai" and not key:
        raise ValueError("Paste your OpenAI key first; the list shows the models that key can use.")
    headers = {}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(base_url.rstrip("/") + "/models", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=LIST_TIMEOUT_SECONDS) as reply:
            data = json.loads(reply.read())
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise ValueError("The key was refused. Check it and paste it again.")
        raise ValueError(f"The server answered with error {error.code}.")
    except (urllib.error.URLError, OSError, ValueError):
        raise ValueError("No answer from that address. Is the server running?")
    names = [entry.get("id", "") for entry in data.get("data", [])]
    if route == "openai":
        names = [name for name in names if writes_text(name)]
    return sorted(name for name in names if name)


# ---- The models a run can use ----

def any_key(variable):
    """Whether any app receives a key in this variable, from the console's environment or the key store."""
    for app in keys.APPS:
        if variable in app.keys and has_key(app.name, variable):
            return True
    return False


def has_key(app_name, variable):
    """Whether a job of this app receives a key in this variable, from the console's environment or the key store."""
    return bool(os.environ.get(variable)) or variable in keys.environment_for(app_name)


def model_words(value):
    """A model in the offered list in words, without its provider, such as "Claude Haiku 4.5"."""
    route, _, model = value.partition("|")
    if route == "claude":
        for known in CLAUDE_MODELS:
            if known["value"] == model:
                return known["label"]
    return model


def usable_offers(app_name, store):
    """The offered models this app can run with now: a provider with its key, or this computer with its address."""
    usable = []
    for value in store["offered"]:
        route = value.partition("|")[0]
        if route == "computer" and not store["address"]:
            continue
        if KEY_FOR_ROUTE.get(route) and not has_key(app_name, KEY_FOR_ROUTE[route]):
            continue
        usable.append(value)
    return usable


def usual_choice(app_name, slot, store):
    """A slot's usual model: the one its last run used, else the app's own Claude default, else the first offered."""
    usable = usable_offers(app_name, store)
    last = store["last"].get(f"{app_name}|{slot['setting']}", "")
    if last in usable:
        return last
    if "claude|" + slot["default"] in usable:
        return "claude|" + slot["default"]
    if usable:
        return usable[0]
    return ""


def offer_groups(values):
    """Offered models grouped by provider, in the providers' order, for a grouped menu."""
    groups = []
    for route, info in ROUTES.items():
        options = []
        for value in values:
            if value.partition("|")[0] != route:
                continue
            detail = ""
            if route == "claude":
                detail = CLAUDE_DETAILS.get(value.partition("|")[2], "")
            options.append({"value": value, "label": model_words(value), "detail": detail})
        if options:
            groups.append({"label": info["label"], "options": options})
    return groups


def run_model_fields(app_name, asked, only=None):
    """The shared model field of a run form, one per slot, grouped by provider and set to what was asked, else the usual choice.

    Args:
        only: the slot settings the run uses, such as ["quality_model"], or None for every slot.
            A run that uses one slot shows it as plain "Model".
    """
    store = load_store()
    usable = usable_offers(app_name, store)
    fields = []
    for slot in GENERATION[app_name]["slots"]:
        if only is not None and slot["setting"] not in only:
            continue
        name = RUN_FIELD_PREFIX + slot["setting"]
        label = slot["label"]
        if only is not None and len(only) == 1:
            label = "Model"
        hint = slot["help"]
        left_out = [model_words(value) for value in store["offered"] if value not in usable]
        if left_out:
            hint += f" Left out for want of a key or a computer address: {', '.join(left_out)}. Add it in Settings, under Models."
        if not usable:
            hint = "No model is offered yet. Tick the models to offer in Settings, under Models."
        fields.append({
            "variable": name,
            "label": label,
            "groups": offer_groups(usable),
            "choices": {value: model_words(value) for value in usable},
            "default": usual_choice(app_name, slot, store),
            "value": asked.get(name, ""),
            "hint": hint,
        })
    return fields


def run_model_environment(app_name, asked):
    """The variables that give one run the provider and models its form asked for; empty when it asked for none.

    Raises:
        ValueError: two models of one run from different providers, which one run cannot mix.
    """
    app = GENERATION[app_name]
    store = load_store()
    environment = {}
    run_provider = ""
    for slot in app["slots"]:
        route, _, model = asked.get(RUN_FIELD_PREFIX + slot["setting"], "").strip().partition("|")
        if route not in ROUTES or not model:
            continue
        if run_provider and route != run_provider:
            raise ValueError("Both models of one run must come from the same provider. Pick two from one of them.")
        run_provider = route
        backend = ROUTES[route]["backend"]
        environment[app["backend"]] = backend
        environment[slot[backend]] = model
    if run_provider == "openai":
        environment[app["base_url"]] = OPENAI_ADDRESS
    if run_provider == "computer":
        environment[app["base_url"]] = store["address"]
    if app_name in COMPUTER_CONTEXT_VARIABLES:
        environment[COMPUTER_CONTEXT_VARIABLES[app_name]] = str(store["computer_context"])
    return environment


def start_environment(app_name, form):
    """The variables for a run being started from its form, remembering its models as the usual choice of the next form.

    Raises:
        ValueError: two models of one run from different providers.
    """
    environment = run_model_environment(app_name, form)
    with paths.WRITE_LOCK:
        store = load_store()
        for slot in GENERATION[app_name]["slots"]:
            chosen = form.get(RUN_FIELD_PREFIX + slot["setting"], "")
            if chosen:
                store["last"][f"{app_name}|{slot['setting']}"] = chosen
        save_store(store)
    return environment


def usual_asked(app_name):
    """A run form's model fields as they stand before the user changes them: each slot's usual choice, from one provider."""
    store = load_store()
    asked = {}
    provider = ""
    first_choice = ""
    for slot in GENERATION[app_name]["slots"]:
        chosen = usual_choice(app_name, slot, store)
        if not provider:
            provider = chosen.partition("|")[0]
            first_choice = chosen
        if chosen.partition("|")[0] != provider:
            chosen = first_choice
        asked[RUN_FIELD_PREFIX + slot["setting"]] = chosen
    return asked


def context_limit(app_name, asked):
    """The most the writing model a form asks for reads in one request, in tokens (0 when no model is chosen), and its name in words."""
    slots = GENERATION[app_name]["slots"]
    value = asked.get(RUN_FIELD_PREFIX + slots[-1]["setting"], "") or usual_asked(app_name)[RUN_FIELD_PREFIX + slots[-1]["setting"]]
    route = value.partition("|")[0]
    limit = 0
    if route == "computer":
        limit = load_store()["computer_context"]
    if route in CONTEXT_TOKENS:
        limit = CONTEXT_TOKENS[route]
    return {"tokens": limit, "model": model_words(value), "route": route}


# ---- What a job receives ----

def keys_for_their_servers(app_name, environment):
    """The environment with each stored OpenAI key left out when the run's server is not OpenAI's, so the key
    never travels to a server on this computer or to an address typed in by hand. A key set in the console's
    own environment is the user's choice and stays."""
    kept = dict(environment)
    checks = []
    if app_name in GENERATION:
        checks.append({"address": GENERATION[app_name]["base_url"], "key": "PEPA_LLM_API_KEY"})
    if app_name in EMBEDDING:
        checks.append({"address": EMBEDDING[app_name]["base_url"], "key": "PEPA_EMBED_API_KEY"})
    for check in checks:
        address = kept.get(check["address"]) or os.environ.get(check["address"], "")
        at_openai = address.rstrip("/") == OPENAI_ADDRESS.rstrip("/")
        if address and not at_openai and not os.environ.get(check["key"]):
            kept.pop(check["key"], None)
    return kept


def environment_for(app_name):
    """The model variables a job of this app receives when its form named none: each slot's usual choice, and the
    embedding choice. A variable already set in the console's own environment wins."""
    store = load_store()
    wanted = {}
    if app_name in GENERATION:
        wanted.update(run_model_environment(app_name, usual_asked(app_name)))
    if app_name in EMBEDDING and store["embedding"]["provider"]:
        for setting, value in store["embedding"].items():
            if value:
                wanted[EMBEDDING[app_name][setting]] = value
        if store["embedding"]["provider"] == "openai":
            wanted[EMBEDDING[app_name]["provider"]] = "openai-compatible"
    environment = {}
    for variable, value in wanted.items():
        if value and not os.environ.get(variable):
            environment[variable] = value
    return environment


def missing_choice(app_name, needs):
    """What a step still lacks before it can run: "model", "key", "embedding", or "" when nothing.

    Args:
        needs: "generation" for a step that writes with a model, "embedding" for one that embeds.
    """
    store = load_store()
    if needs == "generation":
        if usable_offers(app_name, store):
            return ""
        if store["offered"]:
            return "key"
        return "model"
    provider = store["embedding"]["provider"]
    if not provider:
        return "embedding"
    variable = KEY_FOR_EMBEDDING.get(provider, "")
    if not variable or has_key(app_name, variable):
        return ""
    return "key"


def missing_step(needs_embedding):
    """What a pepa-review step still lacks: "index", "embedding", "model" or "key", or "" when it can run.

    Args:
        needs_embedding: True for a step that embeds a question or a text as it runs.
    """
    if not folders.index_built(folders.REVIEW_INDEX):
        return "index"
    if needs_embedding:
        missing = missing_choice("pepa-review", "embedding")
        if missing:
            return missing
    return missing_choice("pepa-review", "generation")


def embedding_words():
    """The embedding service in words, such as "Gemini", or "" when none is chosen."""
    embedding = load_store()["embedding"]
    for provider in EMBED_PROVIDERS:
        if provider["value"] == embedding["provider"]:
            return provider["label"]
    return ""


def uses_words(needs):
    """What a run form says it uses, in words: a language model, the embedding model, or nothing, and whether anything leaves this computer.

    Args:
        needs: a list holding "generation" and or "embedding", or empty for a run that uses no model.
    """
    parts = []
    if "generation" in needs:
        parts.append("Uses the language model you pick below; a model with a key is billed to it, and the papers it reads are sent to it")
    if "embedding" in needs:
        words = embedding_words() or "none chosen yet"
        parts.append(f"Uses the embedding model ({words})")
    if not parts:
        return "Uses no model; nothing leaves this computer."
    return ". ".join(parts) + "."


def page_view():
    """Everything the Models page shows, read from the store and the key store, with no server asked."""
    store = load_store()
    offered = store["offered"]
    claude = []
    for model in CLAUDE_MODELS:
        value = "claude|" + model["value"]
        claude.append({"value": value, "label": model["label"], "detail": model["detail"], "ticked": value in offered})
    saved_keys = {}
    for variable in KEY_NAMES:
        saved_keys[variable] = ""
        if any_key(variable):
            saved_keys[variable] = "stored"
        if os.environ.get(variable):
            saved_keys[variable] = "environment"
    return {
        "claude": claude,
        "openai": [value for value in offered if value.startswith("openai|")],
        "computer": [value for value in offered if value.startswith("computer|")],
        "address": store["address"],
        "computer_context": store["computer_context"],
        "saved_keys": saved_keys,
        "addresses": ADDRESSES,
        "embedding": store["embedding"],
        "embed_providers": EMBED_PROVIDERS,
    }
