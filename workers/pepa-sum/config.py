"""Resolve effective configuration (I/O paths, LLM backend, run settings)
with precedence: environment variable, then env.yaml, then a built-in
default.
"""
import json
import os
from pathlib import Path
from urllib.parse import urlparse

import yaml

ROOT = Path(__file__).resolve().parent
PROJECT = os.environ.get("PEPA_PROJECT")
DATA_ROOT = Path(PROJECT) / "pepa-sum" if PROJECT else ROOT
INSTALLED = ROOT.parent.name == "apps"
COMMAND = "pepa-sum" if INSTALLED else "python manage.py"
OWN_INPUT_DIR = DATA_ROOT / "input"
PREPARED_TEXT_DIR = DATA_ROOT.parent / "pepa-prep" / "output" / "text"
OWN_INPUT_FILES = []
if OWN_INPUT_DIR.is_dir():
    OWN_INPUT_FILES = [path for path in OWN_INPUT_DIR.iterdir() if not path.name.startswith(".")]
DEFAULT_INPUT_DIR = OWN_INPUT_DIR
if PREPARED_TEXT_DIR.is_dir() and not OWN_INPUT_FILES:
    DEFAULT_INPUT_DIR = PREPARED_TEXT_DIR
INPUT_DIR = Path(os.environ.get("PEPA_INPUT_DIR", str(DEFAULT_INPUT_DIR)))
OUTPUT_DIR = Path(os.environ.get("PEPA_OUTPUT_DIR", str(DATA_ROOT / "output")))
DATA_DIR = DATA_ROOT / "data"
ENV_FILE = DATA_ROOT / "env.yaml"
ENV_EXAMPLE = ROOT / "env.yaml.example"

# env.yaml key -> overriding environment variable
_ENV_OVERRIDE = {
    "BACKEND": "PEPA_BACKEND",
    "PARA_METHOD": "PEPA_PARA_METHOD",
    "ON_EXISTING": "PEPA_ON_EXISTING",
    "SUBFOLDERS": "PEPA_SUBFOLDERS",
    "ANTHROPIC_API_KEY": "ANTHROPIC_API_KEY",
    "ANTHROPIC_MODEL": "PEPA_ANTHROPIC_MODEL",
    "LLM_BASE_URL": "PEPA_LLM_BASE_URL",
    "LLM_MODEL": "PEPA_LLM_MODEL",
    "LLM_API_KEY": "PEPA_LLM_API_KEY",
    "CONTEXT_TOKENS": "PEPA_CONTEXT_TOKENS",
    "MAX_WORKERS": "PEPA_MAX_WORKERS",
    "PAPER_WORKERS": "PEPA_PAPER_WORKERS",
    "MAX_CONCURRENCY": "PEPA_MAX_CONCURRENCY",
    "MODE": "PEPA_MODE",
    "SPEED": "PEPA_SPEED",
    "LOCAL_WORKERS": "PEPA_LOCAL_WORKERS",
    "LOCAL_BATCH": "PEPA_LOCAL_BATCH",
    "OCR": "PEPA_OCR",
    "OCR_DPI": "PEPA_OCR_DPI",
}

# env.yaml key -> built-in default for the plain settings, resolved by load().
DEFAULTS = {
    "BACKEND": "anthropic",
    "PARA_METHOD": "llm",
    "ON_EXISTING": "ask",
    "SUBFOLDERS": "off",
    "ANTHROPIC_API_KEY": None,
    "ANTHROPIC_MODEL": "claude-haiku-4-5-20251001",
    "LLM_BASE_URL": None,
    "LLM_MODEL": None,
    "LLM_API_KEY": None,
    "MODE": "auto",
}

# Run-mode auto-selection. `auto` estimates wall-clock for each mode and picks
# the fastest; batch additionally bills at 50%, so it wins on large volumes.
# These are coarse planning constants (tune to your tier/machine); they only
# steer mode choice, never the actual work. Calibrated to observed runs:
# ~1h for 1000 papers in batch, ~1h20m in parallel at the `balanced` tier (the
# parallel rate scales with the speed tier: see SPEED_TIERS / est_parallel_pph).
EST_LOCAL_SECONDS = 4.0        # local read + spaCy signals + BM25, per paper (CPU)
EST_LLM_SECONDS = 50.0         # a paper's LLM calls, summed, run one after another
EST_LLM_SECONDS_HERE = 480.0   # the same calls to a mid-size model on this computer's processor
THIS_COMPUTER = ("localhost", "127.0.0.1")
EST_BATCH_PPH = 6000           # papers/hour once a batch is running
EST_BATCH_FLOOR_MINUTES = 55   # batch latency floor (most batches finish within ~1h)

# USD per million tokens (input, output) at the standard rate, for cost estimates only.
# Verify against Anthropic's and OpenAI's price pages; these are not billing figures.
_PRICES_PER_MTOK = {
    "claude-haiku-4-5": (1.0, 5.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-opus-4-8": (5.0, 25.0),
    "gpt-6.2-astra": (8.0, 40.0),
    "gpt-6.2-sol": (2.0, 10.0),
    "gpt-6.1-sol": (2.0, 10.0),
    "gpt-6.1-terra": (1.0, 5.0),
    "gpt-6-astra": (10.0, 50.0),
    "gpt-6-sol": (2.0, 10.0),
    "gpt-6-luna": (0.1, 0.5),
    "gpt-5.6-sol": (4.0, 20.0),
    "gpt-5.6-terra": (2.0, 12.0),
    "gpt-5.6-luna": (0.2, 1.2),
    "gpt-5.5-pro": (30.0, 180.0),
    "gpt-5.5": (5.0, 30.0),
    "gpt-5.4-pro": (30.0, 180.0),
    "gpt-5.4-mini": (0.75, 4.5),
    "gpt-5.4-nano": (0.2, 1.25),
    "gpt-5.4": (2.5, 15.0),
    "gpt-5.2-pro": (21.0, 168.0),
    "gpt-5.2": (1.75, 14.0),
    "gpt-5.1": (1.25, 10.0),
    "gpt-5-pro": (15.0, 120.0),
    "gpt-5-mini": (0.25, 2.0),
    "gpt-5-nano": (0.05, 0.4),
    "gpt-5": (1.25, 10.0),
    "gpt-4.1-mini": (0.4, 1.6),
    "gpt-4.1": (2.0, 8.0),
    "gpt-4o-mini": (0.15, 0.6),
    "gpt-4o": (2.5, 10.0),
    "o3-pro": (20.0, 80.0),
    "o3": (2.0, 8.0),
}

# Characters per token on paper text, by model: Opus 4.8 and the 5.x models use a
# tokenizer that splits the same text into about 40% more tokens.
_CHARS_PER_TOKEN_BY_MODEL = {
    "claude-haiku-4-5": 4.1,
    "claude-sonnet-4-6": 4.1,
    "claude-opus-4-8": 2.9,
    "claude-sonnet-5-5": 2.9,
    "claude-opus-5-5": 2.9,
}

# The median prepared paper: the cost estimate counts a PDF, or a paper still to be prepared,
# as this one, and takes a text file's body to be the same share of its text.
TYPICAL_TEXT_CHARS = 49_000
TYPICAL_BODY_CHARS = 46_000
# Characters each request adds around the paper's own text: the brief's instructions and
# key-phrase hints, and one rundown part's instructions and paragraph labels.
BRIEF_PROMPT_CHARS = 4_000
RUNDOWN_PART_CHARS = 700
# Characters the model writes back: one brief, and one sentence per paragraph.
BRIEF_ANSWER_CHARS = 8_700
SENTENCE_CHARS = 195
# Output tokens a model that thinks spends thinking on one request at the usual level.
THINKING_TOKENS_PER_REQUEST = 2_400

BACKENDS = (
    "anthropic",
    "openai-compatible",
)
PARA_METHODS = ("llm", "extractive")
# OCR policy for scanned pages. `auto` only OCRs a document that is mostly image
# (so a born-digital paper's odd figure page never triggers a slow tesseract
# pass); `off` never OCRs (scanned papers yield little text and are skipped, the
# fast path); `force` OCRs every sparse page as before.
OCR_MODES = ("auto", "off", "force")
# What to do with a paper whose three documents all already exist.
ON_EXISTING_MODES = ("ask", "skip", "overwrite")
# How the run is executed. `auto` picks serial/parallel/batch by estimated time;
# `batch` uses the Anthropic Message Batches API, so it needs the anthropic backend.
MODES = ("auto", "serial", "parallel", "batch")

# Speed tiers for the parallel path: one dial that moves the API throughput
# (papers in flight, total live LLM calls, per-paper rundown fan-out). Each tier
# only sets *defaults*: an explicit PAPER_WORKERS / MAX_CONCURRENCY / ... (env
# var or env.yaml) still overrides it. The local reading pool is sized to the
# machine's cores (see local_workers), independent of the tier. `pph` is the
# realistic sustained papers/hour used to estimate the parallel wall-clock for
# auto mode selection (calibrated to observed runs, ~750/h at balanced); turbo
# leans on rate-limit headroom, eco stays gentle on the tier.
SPEED_TIERS = ("eco", "balanced", "turbo")
_SPEED = {
    "eco":      {"paper": 3,  "conc": 8,  "rundown": 3, "pph": 380},
    "balanced": {"paper": 6,  "conc": 16, "rundown": 4, "pph": 750},
    "turbo":    {"paper": 12, "conc": 28, "rundown": 6, "pph": 1200},
}
_THROUGHPUT = {
    "PAPER_WORKERS": {"tier": "paper", "low": 1, "high": 16},
    "MAX_CONCURRENCY": {"tier": "conc", "low": 1, "high": 32},
    "MAX_WORKERS": {"tier": "rundown", "low": 1, "high": 8},
}

# Characters of paper text sent to the LLM. Anthropic models have a 200k-token
# context; this caps only the body text, so it must stay well under the ceiling
# to leave room for the signals block, system prompt, and the output reservation
# (~200k tokens ≈ 800k chars, but dense academic text runs ~3.5 chars/token, so
# 600k keeps the full-text path safely under the limit). Past it we fall back to
# opening + retrieved passages.
_TEXT_BUDGET_ANTHROPIC = 600_000

# An openai-compatible model's context window varies by model and server, so the
# budget follows CONTEXT_TOKENS, less room for the signals, system prompt and answer.
CONTEXT_TOKENS_DEFAULT = 32_768
CONTEXT_RESERVE_TOKENS = 8_000
CHARS_PER_TOKEN = 3.5

# ---- Tuning, read from environment variables ----
# The console's Settings page sends these; a variable left unset keeps its default here.

TUNING_DEFAULTS = {
    "PEPA_RUNDOWN_PARAGRAPHS": 15,
    "PEPA_QUOTES": 12,
    "PEPA_PARAGRAPH_MIN_CHARS": 400,
    "PEPA_PARAGRAPH_MAX_CHARS": 1500,
    "PEPA_MIN_TEXT_CHARS": 5000,
    "PEPA_ASK_ABOVE_DOLLARS": 10,
    "PEPA_THINKING": "usual",
    "PEPA_MAX_TOKENS_BRIEF": 4000,
    "PEPA_MAX_TOKENS_RUNDOWN_PARAGRAPH": 60,
    "PEPA_MAX_TOKENS_THINKING": 16000,
}

# The lowest and highest whole number each numeric setting accepts.
TUNING_RANGES = {
    "PEPA_RUNDOWN_PARAGRAPHS": (1, 60),
    "PEPA_QUOTES": (1, 50),
    "PEPA_PARAGRAPH_MIN_CHARS": (50, 3000),
    "PEPA_PARAGRAPH_MAX_CHARS": (200, 6000),
    "PEPA_MIN_TEXT_CHARS": (0, 100_000),
    "PEPA_ASK_ABOVE_DOLLARS": (0, 10_000),
    "PEPA_MAX_TOKENS_BRIEF": (1000, 32_000),
    "PEPA_MAX_TOKENS_RUNDOWN_PARAGRAPH": (20, 400),
    "PEPA_MAX_TOKENS_THINKING": (1000, 64_000),
}

# What each thinking level asks of a model that thinks: the effort sent to Claude and to OpenAI
# (empty sends none, so the model keeps its own default; "least" sends the least the model takes),
# how many times the thinking room it gets, and how much thinking the cost estimate counts against
# the usual level. A Claude model that accepts it is told not to think at `off` instead.
THINKING_LEVELS = {
    "off": {"claude_effort": "low", "openai_effort": "least", "room": 1, "estimate": 0.5},
    "usual": {"claude_effort": "medium", "openai_effort": "", "room": 1, "estimate": 1},
    "more": {"claude_effort": "high", "openai_effort": "high", "room": 2, "estimate": 2},
}
# A rundown part's output ceiling is its paragraphs' allowance plus this much.
RUNDOWN_PART_EXTRA_TOKENS = 200

# One local reading process peaked at 755 MB on a 220,000-character paper, so each gets 800 MB.
MEMORY_PER_LOCAL_WORKER_MB = 800
# Local processes when the free memory cannot be read.
FALLBACK_LOCAL_WORKERS = 8

def text_budget():
    if load("BACKEND") == "openai-compatible":
        room = context_tokens() - CONTEXT_RESERVE_TOKENS
        return int(room * CHARS_PER_TOKEN)
    return _TEXT_BUDGET_ANTHROPIC


def context_tokens():
    """The openai-compatible model's context window in tokens, as set in CONTEXT_TOKENS."""
    return _clamped_int("CONTEXT_TOKENS", CONTEXT_TOKENS_DEFAULT, 16_384, 2_000_000)


def model_name():
    """The model the configured backend generates with."""
    if load("BACKEND") == "openai-compatible":
        return load("LLM_MODEL")
    return load("ANTHROPIC_MODEL")


def model_on_this_computer():
    """Whether the model runs on this computer, which answers one call at a time and far slower than a hosted API."""
    if load("BACKEND") != "openai-compatible":
        return False
    host = urlparse(load("LLM_BASE_URL") or "").hostname or ""
    return host in THIS_COMPUTER


def llm_seconds_per_paper():
    """Roughly how long a paper's model calls take, one after another."""
    if model_on_this_computer():
        return EST_LLM_SECONDS_HERE
    return EST_LLM_SECONDS


def llm_connection():
    """The server address, key and model the openai-compatible backend uses."""
    base_url = load("LLM_BASE_URL")
    model = load("LLM_MODEL")
    if not base_url or not model:
        raise SystemExit(
            "The openai-compatible backend needs LLM_BASE_URL and LLM_MODEL in env.yaml, "
            "or the PEPA_LLM_BASE_URL and PEPA_LLM_MODEL variables."
        )
    return {"base_url": base_url, "api_key": load("LLM_API_KEY"), "model": model}


def excluded_names():
    """The file names the user set aside, read from the list the console names in PEPA_EXCLUDE_FILE."""
    listed = os.environ.get("PEPA_EXCLUDE_FILE", "")
    if not listed or not Path(listed).exists():
        return set()
    return set(json.loads(Path(listed).read_text(encoding="utf-8")))


def only_names():
    """The only file names to work on, read from the list the console names in PEPA_ONLY_FILE, or None for all."""
    listed = os.environ.get("PEPA_ONLY_FILE", "")
    if not listed or not Path(listed).exists():
        return None
    return set(json.loads(Path(listed).read_text(encoding="utf-8")))


def _file_values():
    if ENV_FILE.exists():
        return yaml.safe_load(ENV_FILE.read_text(encoding="utf-8")) or {}
    return {}


def get(key, default=None):
    env = _ENV_OVERRIDE.get(key)
    if env and os.environ.get(env):
        return os.environ[env]
    val = _file_values().get(key)
    return val if val not in (None, "") else default


def load(key):
    """Effective value for a plain env.yaml setting: env var, then env.yaml,
    then the built-in default in DEFAULTS."""
    return get(key, DEFAULTS[key])


def ocr_mode():
    """How to handle scanned pages: auto | off | force. See OCR_MODES. `auto`
    keeps born-digital papers fast by only OCR-ing genuinely scanned documents.

    Tolerates YAML's boolean coercion: an unquoted `off`/`no`/`false` in env.yaml
    is parsed as Python False (and `on`/`yes`/`true` as True), so `OCR: off` would
    otherwise silently fall back to the default. Map those back to real modes."""
    raw = get("OCR", "auto")
    if raw is False:
        return "off"
    if raw is True:
        return "auto"
    val = str(raw).lower()
    return val if val in OCR_MODES else "auto"


def scan_subfolders():
    """Whether papers inside the input folder's own folders are summarised too.

    Tolerates YAML's boolean coercion the way ocr_mode does: an unquoted
    `on`/`off` in env.yaml arrives as Python True/False, not as a word."""
    raw = get("SUBFOLDERS", "off")
    if raw is True or raw is False:
        return raw
    return str(raw).lower() in ("1", "true", "yes", "on")


def ocr_dpi():
    """Rasterisation DPI for OCR. Lower is much faster and usually still legible
    for body text; raise it only if OCR output is poor."""
    return _clamped_int("OCR_DPI", 200, 72, 400)


def _is_dated_name(model, listed):
    """True when a model's name is a listed name with a release date after it, such as
    claude-haiku-4-5-20251001 or gpt-4o-2024-08-06."""
    if not model.startswith(listed + "-"):
        return False
    date = model[len(listed) + 1:].replace("-", "")
    return date.isdigit() and len(date) == 8


def price_per_mtok(model=None):
    """(input, output) USD per million tokens for the model, or None if its
    price isn't known: the caller then reports tokens without a dollar figure.
    Only the listed name itself or that name with a release date counts, so a
    model never borrows the price of another whose name it starts with."""
    model = model or model_name()
    for key, price in _PRICES_PER_MTOK.items():
        if model == key or _is_dated_name(model, key):
            return price
    return None


def chars_per_token(model=None):
    """Characters per token for the model's tokenizer; the older tokenizer's ratio when unknown."""
    model = model or model_name()
    for key, ratio in _CHARS_PER_TOKEN_BY_MODEL.items():
        if model.startswith(key):
            return ratio
    return 4.1


def _clamped_int(key, default, lo, hi):
    try:
        n = int(get(key, default))
    except (TypeError, ValueError):
        n = default
    return max(lo, min(n, hi))


def speed():
    """Parallel-path speed tier: eco | balanced | turbo. One dial behind the
    throughput knobs (papers in flight, live LLM calls, rundown fan-out, local
    pool). Anything set explicitly still overrides the tier's default."""
    val = (get("SPEED", "balanced") or "balanced").lower()
    return val if val in SPEED_TIERS else "balanced"


def _tier():
    return _SPEED[speed()]


def est_parallel_pph():
    """Realistic sustained papers/hour in parallel for the current speed tier,
    used only to estimate the parallel wall-clock for auto mode selection."""
    return _tier()["pph"]


def throughput(key):
    """PAPER_WORKERS (papers at once), MAX_CONCURRENCY (LLM calls in flight, the real rate-limit
    guard) or MAX_WORKERS (rundown calls per paper): the setting, else the speed tier's default."""
    limits = _THROUGHPUT[key]
    return _clamped_int(key, _tier()[limits["tier"]], limits["low"], limits["high"])


def free_memory_mb():
    """The memory this computer has free right now, in megabytes, or None where it cannot be read."""
    if os.name == "nt":
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("length", ctypes.c_ulong),
                ("load", ctypes.c_ulong),
                ("total_physical", ctypes.c_ulonglong),
                ("free_physical", ctypes.c_ulonglong),
                ("total_page_file", ctypes.c_ulonglong),
                ("free_page_file", ctypes.c_ulonglong),
                ("total_virtual", ctypes.c_ulonglong),
                ("free_virtual", ctypes.c_ulonglong),
                ("free_extended_virtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return status.free_physical // 2**20
    try:
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 2**20
    except (ValueError, OSError, AttributeError):
        return None


def local_workers():
    """Processes for the local reading stage (PDF text, spaCy, BM25): one per core, as many as the free memory holds.

    Each process loads its own spaCy model and holds one paper's text, so memory, not cores, is
    usually the limit. LOCAL_WORKERS overrides the count."""
    cores = os.cpu_count() or 4
    free = free_memory_mb()
    if free is None:
        default = min(cores, FALLBACK_LOCAL_WORKERS)
    else:
        default = max(1, min(cores, free // MEMORY_PER_LOCAL_WORKER_MB))
    return _clamped_int("LOCAL_WORKERS", default, 1, 64)


def local_batch():
    """Look-ahead window for parallel mode: how many papers the local reading
    pool may run *ahead* of the LLM pool. Extraction for the next papers proceeds
    on the CPU while the current papers' LLM calls wait on the network, but at
    most this many extracted papers are held in memory at once, so peak memory
    stays bounded instead of holding every paper's text. Defaults to keeping the
    paper pool comfortably fed."""
    default = max(throughput('PAPER_WORKERS') * 4, 24)
    return _clamped_int("LOCAL_BATCH", default, 4, 2000)


def set_values(updates):
    """Persist non-secret settings into env.yaml, preserving everything else. A
    value of None removes that key, so a setting can hand control back to a
    computed default (e.g. a speed tier reclaiming the throughput knobs)."""
    data = _file_values()
    for key, val in updates.items():
        if val is None:
            data.pop(key, None)
        else:
            data[key] = val
    ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
    ENV_FILE.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def read_tuning():
    """Every tuning setting from its environment variable, else its default, stopping on a value it cannot use."""
    tuning = dict(TUNING_DEFAULTS)
    for name in TUNING_DEFAULTS:
        given = os.environ.get(name, "").strip()
        if given:
            tuning[name] = given
    if tuning["PEPA_THINKING"] not in THINKING_LEVELS:
        choices = ", ".join(THINKING_LEVELS)
        raise SystemExit(f"PEPA_THINKING must be one of {choices}, not '{tuning['PEPA_THINKING']}'.")
    for name, (low, high) in TUNING_RANGES.items():
        try:
            value = int(tuning[name])
        except ValueError:
            raise SystemExit(f"{name} must be a whole number, not '{tuning[name]}'.")
        if value < low or value > high:
            raise SystemExit(f"{name} must be from {low} to {high}, not {value}.")
        tuning[name] = value
    if tuning["PEPA_PARAGRAPH_MIN_CHARS"] >= tuning["PEPA_PARAGRAPH_MAX_CHARS"]:
        raise SystemExit("PEPA_PARAGRAPH_MIN_CHARS must be smaller than PEPA_PARAGRAPH_MAX_CHARS.")
    return tuning


def thinking_level():
    """What the chosen thinking level asks of a model that thinks; see THINKING_LEVELS."""
    return THINKING_LEVELS[TUNING["PEPA_THINKING"]]


def thinking_room():
    """Output tokens a model that thinks may spend thinking on one request, on top of its answer."""
    return TUNING["PEPA_MAX_TOKENS_THINKING"] * thinking_level()["room"]


# ---- Read the tuning once, at import ----

TUNING = read_tuning()
