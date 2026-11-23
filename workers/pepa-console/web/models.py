"""Keep the model that writes for every worker, or for one, and hand it to each job as environment variables.
The Models page and every model gate read these.
"""
import json
import os
import urllib.error
import urllib.request

from web import keys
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
BLANK_GENERATION = {
    "route": "",
    "base_url": "",
    "model": "",
    "quality_model": "",
}
BLANK_EMBEDDING = {
    "provider": "",
    "base_url": "",
    "model": "",
}

# The providers the page offers; OpenAI and a server on this computer both speak OpenAI's chat format.
ROUTES = {
    "claude": {"label": "Anthropic", "backend": "anthropic", "detail": "Claude models, with a key"},
    "openai": {"label": "OpenAI", "backend": "openai-compatible", "detail": "GPT models, with a key"},
    "computer": {"label": "This computer", "backend": "openai-compatible", "detail": "Ollama, LM Studio, vLLM or llama.cpp"},
}

# Prices are list prices in US dollars per million tokens, input then output.
CLAUDE_MODELS = [
    {"value": "claude-haiku-4-5-20251001", "label": "Claude Haiku 4.5", "detail": "Fastest and cheapest · $1 per million words read in, $5 written, roughly"},
    {"value": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5", "detail": "Better writing · $2 per million words read in, $10 written, roughly"},
    {"value": "claude-opus-5-5", "label": "Claude Opus 5.5", "detail": "Strongest · $4 per million words read in, $20 written, roughly"},
]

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
            {"setting": "quality_model", "label": "Model for the writing", "help": "Writes the notes, the gap checks and the map.", "default": "claude-sonnet-5-5", "anthropic": "PEPAREVIEW_REVIEW_MODEL", "openai-compatible": "PEPAREVIEW_LLM_QUALITY_MODEL"},
        ],
    },
    "pepa-plan": {
        "backend": "PEPAPLAN_BACKEND",
        "base_url": "PEPAPLAN_LLM_BASE_URL",
        "slots": [
            {"setting": "model", "label": "Model for the many short steps", "help": "Notes what each paragraph does.", "default": "claude-haiku-4-5-20251001", "anthropic": "PEPAPLAN_ANTHROPIC_MODEL", "openai-compatible": "PEPAPLAN_LLM_MODEL"},
            {"setting": "quality_model", "label": "Model for the writing", "help": "Writes the structures and the outline.", "default": "claude-sonnet-5-5", "anthropic": "PEPAPLAN_REVIEW_MODEL", "openai-compatible": "PEPAPLAN_LLM_QUALITY_MODEL"},
        ],
    },
    "pepa-draft": {
        "backend": "PEPADRAFT_BACKEND",
        "base_url": "PEPADRAFT_LLM_BASE_URL",
        "slots": [
            {"setting": "model", "label": "Model", "help": "Writes each section of a sketch.", "default": "claude-opus-5-5", "anthropic": "PEPADRAFT_MODEL", "openai-compatible": "PEPADRAFT_LLM_MODEL"},
        ],
    },
}

# pepa-draft searches pepa-review's index, so both embed with the one choice made here.
EMBEDDING = {
    "pepa-review": {
        "provider": "PEPAREVIEW_EMBED_PROVIDER",
        "base_url": "PEPAREVIEW_EMBED_BASE_URL",
        "model": "PEPAREVIEW_EMBED_MODEL",
    },
    "pepa-draft": {
        "provider": "PEPADRAFT_EMBED_PROVIDER",
        "base_url": "PEPADRAFT_EMBED_BASE_URL",
        "model": "PEPADRAFT_EMBED_MODEL",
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
# The name a key typed on the Models page is stored under, by the variable it arrives in.
KEY_NAMES = {
    "ANTHROPIC_API_KEY": "claude",
    "PEPA_LLM_API_KEY": "openai",
    "GEMINI_API_KEY": "gemini",
    "PEPA_EMBED_API_KEY": "openai-embeddings",
}
EVERY_WORKER = "all"
# A run form's model fields are named with this prefix and the slot's setting, such as run_model|model.
RUN_FIELD_PREFIX = "run_model|"
WORKER_LABELS = {
    "pepa-sum": "Summaries",
    "pepa-review": "Notes, gap checks and the map",
    "pepa-plan": "Outlines",
    "pepa-draft": "Sketches",
}
EVERY_WORKER_SLOTS = [
    {"setting": "model", "label": "Model", "help": "Writes for every worker."},
]



# ---- The store ----

def store_file():
    """Where the model choices are kept: beside the key store, outside the workspace."""
    return SETTINGS["keys_file"].parent / MODELS_FILE_NAME


def route_of(saved):
    """The provider a saved choice belongs to, read from its address when it names none or one no longer offered."""
    if saved.get("route") in ROUTES:
        return saved["route"]
    if saved.get("backend") == "anthropic":
        return "claude"
    address = saved.get("base_url", "")
    if address.rstrip("/") == OPENAI_ADDRESS:
        return "openai"
    for host in LOCAL_HOSTS:
        if host in address:
            return "computer"
    return ""


def load_store():
    """Every choice made on the Models page, with a blank entry for anything not chosen yet."""
    data = {"generation": {}, "embedding": {}}
    if store_file().exists():
        data = json.loads(store_file().read_text(encoding="utf-8"))
    generation = {}
    for app_name in list(GENERATION) + [EVERY_WORKER]:
        saved = data.get("generation", {}).get(app_name, {})
        generation[app_name] = dict(BLANK_GENERATION)
        for setting in BLANK_GENERATION:
            generation[app_name][setting] = saved.get(setting, "")
        generation[app_name]["route"] = route_of(saved)
    embedding = dict(BLANK_EMBEDDING)
    embedding.update(data.get("embedding", {}))
    return {"generation": generation, "embedding": embedding}


def save_store(store):
    """Write the store through a temporary file, so a crash never leaves half a file behind."""
    path = store_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(store, indent=2), encoding="utf-8")
    os.replace(temporary, path)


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


def chosen_for(app_name, store):
    """The generation choice an app writes with: its own when it has one, else the one for every worker."""
    own = store["generation"][app_name]
    if own["route"]:
        return own
    return store["generation"][EVERY_WORKER]


def save_choices(form):
    """Check and store the Models page form, whose fields are named `app|setting` and `embedding|setting`.

    The choice for every worker is named `all|setting`; an app left without a route of its own uses it.

    Raises:
        ValueError: an unknown route, or a server choice without address or model.
    """
    store = {"generation": {}, "embedding": {}}
    choices = {EVERY_WORKER: {"slots": EVERY_WORKER_SLOTS}}
    choices.update(GENERATION)
    for app_name, app in choices.items():
        what = WORKER_LABELS.get(app_name, "Every worker")
        route = form.get(f"{app_name}|route", "").strip()
        if route and route not in ROUTES:
            raise ValueError(f"{what}: there is no provider called {route}.")
        field_kind = "claude" if route == "claude" else "server"
        chosen = dict(BLANK_GENERATION)
        chosen["route"] = route
        if route == "openai":
            chosen["base_url"] = OPENAI_ADDRESS
        if route == "computer":
            chosen["base_url"] = form.get(f"{app_name}|base_url", "").strip()
        for slot in app["slots"]:
            chosen[slot["setting"]] = form.get(f"{app_name}|{slot['setting']}|{field_kind}", "").strip()
        if route and route != "claude":
            check_server(chosen["base_url"], chosen["model"], what)
        store["generation"][app_name] = chosen

    for setting in BLANK_EMBEDDING:
        store["embedding"][setting] = form.get(f"embedding|{setting}", "").strip()
    provider = store["embedding"]["provider"]
    known = [choice["value"] for choice in EMBED_PROVIDERS]
    if provider and provider not in known:
        raise ValueError(f"There is no embedding provider called {provider}.")
    if provider == "openai":
        store["embedding"]["base_url"] = OPENAI_ADDRESS
    if provider in ("openai", "openai-compatible"):
        check_server(store["embedding"]["base_url"], store["embedding"]["model"], "Embeddings")
    save_store(store)


# ---- Listing a server's models ----

def server_key(app_name):
    """The key a server lookup sends for this app: the console's environment first, then the key store."""
    variable = "PEPA_EMBED_API_KEY" if app_name == "embedding" else "PEPA_LLM_API_KEY"
    if os.environ.get(variable):
        return os.environ[variable]
    store_app = app_name
    if app_name == "embedding":
        store_app = "pepa-review"
    if app_name == EVERY_WORKER:
        store_app = "pepa-sum"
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
        typed_key: a key pasted on the page but not saved yet, used before the stored one.

    Raises:
        ValueError: the address is not a web address, a key is missing, or the server refused or did not answer.
    """
    if route == "openai":
        base_url = OPENAI_ADDRESS
    if not base_url.startswith(("http://", "https://")):
        raise ValueError("Enter the server address first; it starts with http:// or https://.")
    key = typed_key or server_key(app_name)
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


# ---- One run's own model ----

def saved_address(store):
    """The address of the server on this computer saved on the Models page, or "" when none is."""
    for chosen in store["generation"].values():
        if chosen["route"] == "computer" and chosen["base_url"]:
            return chosen["base_url"]
    return ""


def offered_models(app_name):
    """Every model one run of this app can use, as {"provider|model": words}: Claude's with an Anthropic key,
    the OpenAI key's own models, and the models of a server on this computer."""
    offered = {}
    if has_key(app_name, KEY_FOR_ROUTE["claude"]):
        for model in CLAUDE_MODELS:
            offered["claude|" + model["value"]] = f"{model['label']} · {model['detail']}"
    if has_key(app_name, KEY_FOR_ROUTE["openai"]):
        try:
            for model_name in list_models(app_name, "openai", "", ""):
                offered["openai|" + model_name] = "OpenAI " + model_name
        except ValueError:
            pass
    address = saved_address(load_store())
    if address:
        try:
            for model_name in list_models(app_name, "computer", address, ""):
                offered["computer|" + model_name] = "This computer: " + model_name
        except ValueError:
            pass
    return offered


def run_model_fields(app_name, asked):
    """The model settings a run form shows for this app, one per slot, each set to what was asked for or else the Models page's choice."""
    chosen = chosen_for(app_name, load_store())
    route = chosen["route"] or "claude"
    offered = offered_models(app_name)
    fields = []
    for slot in GENERATION[app_name]["slots"]:
        saved = chosen[slot["setting"]] or chosen["model"]
        if route == "claude" and not chosen[slot["setting"]]:
            saved = slot["default"]
        saved = route + "|" + saved
        choices = dict(offered)
        if saved not in choices and offered:
            saved = list(offered)[0]
        if saved not in choices:
            choices[saved] = saved.partition("|")[2]
        name = RUN_FIELD_PREFIX + slot["setting"]
        fields.append({
            "variable": name,
            "label": slot["label"],
            "choices": choices,
            "default": saved,
            "value": asked.get(name, ""),
        })
    return fields


def run_model_environment(app_name, asked):
    """The variables that give one run the provider and models its form asked for; empty when it asked for none.

    Raises:
        ValueError: two models of one run from different providers, which one run cannot mix.
    """
    app = GENERATION[app_name]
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
        environment[app["base_url"]] = saved_address(load_store())
    return environment


# ---- What a job receives ----

def generation_variables(app_name, chosen):
    """The variables one app's generation choice sets: its backend, its address, and a model per slot."""
    app = GENERATION[app_name]
    backend = ROUTES[chosen["route"]]["backend"]
    wanted = {app["backend"]: backend}
    if backend == "openai-compatible":
        wanted[app["base_url"]] = chosen["base_url"]
    for slot in app["slots"]:
        if chosen[slot["setting"]]:
            wanted[slot[backend]] = chosen[slot["setting"]]
    return wanted


def environment_for(app_name):
    """The model variables a job of this app receives. A variable already set in the console's
    own environment wins, and an app left on its own settings receives nothing."""
    store = load_store()
    wanted = {}
    if app_name in GENERATION and chosen_for(app_name, store)["route"]:
        wanted.update(generation_variables(app_name, chosen_for(app_name, store)))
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


def has_key(app_name, variable):
    """Whether a job of this app receives a key in this variable, from the console's environment or the key store."""
    return bool(os.environ.get(variable)) or variable in keys.environment_for(app_name)


def missing_choice(app_name, needs):
    """What a step still lacks before it can run: "model", "key", "embedding", or "" when nothing.

    With no model chosen, an Anthropic key already given to the app still counts, as the apps write with Claude then.

    Args:
        needs: "generation" for a step that writes with a model, "embedding" for one that embeds.
    """
    store = load_store()
    if needs == "generation":
        route = chosen_for(app_name, store)["route"]
        if not route:
            usable = has_key(app_name, KEY_FOR_ROUTE["claude"]) or has_key(app_name, KEY_FOR_ROUTE["openai"]) or saved_address(store)
            return "" if usable else "model"
        variable = KEY_FOR_ROUTE[route]
    else:
        provider = store["embedding"]["provider"]
        if not provider:
            return "embedding"
        variable = KEY_FOR_EMBEDDING.get(provider, "")
    if not variable or has_key(app_name, variable):
        return ""
    return "key"


def key_saved(variable):
    """Whether a key for this variable reaches every app that reads it, so the page can say one is saved."""
    users = [app for app in keys.APPS if variable in app.keys]
    if not users:
        return False
    for app in users:
        if not has_key(app.name, variable):
            return False
    return True


def page_view():
    """Everything the Models page shows."""
    store = load_store()
    apps = []
    for app_name, app in GENERATION.items():
        apps.append({
            "name": app_name,
            "label": WORKER_LABELS[app_name],
            "chosen": store["generation"][app_name],
            "slots": app["slots"],
        })
    saved_keys = {}
    for variable in KEY_NAMES:
        saved_keys[variable] = key_saved(variable)
    return {
        "apps": apps,
        "every_worker": store["generation"][EVERY_WORKER],
        "own_choices": any(app["chosen"]["route"] for app in apps),
        "saved_keys": saved_keys,
        "routes": ROUTES,
        "claude_models": CLAUDE_MODELS,
        "addresses": ADDRESSES,
        "embedding": store["embedding"],
        "embed_providers": EMBED_PROVIDERS,
    }


def save_typed_keys(form):
    """Store each key typed on the Models page and give it to every app that reads its variable.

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
