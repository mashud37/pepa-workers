import os
import shutil
from pathlib import Path

import yaml

_ROOT = Path(__file__).parent.parent
_PROJECT = os.environ.get("PEPA_PROJECT")
DATA_ROOT = Path(_PROJECT) / "pepa-prep" if _PROJECT else _ROOT
INSTALLED = _ROOT.parent.name == "apps"
COMMAND = "pepa-prep" if INSTALLED else "python manage.py"
_CONFIG_PATH = DATA_ROOT / "config.yaml"

# The evaluation harness and its gold data live only in the source repository.
EVALUATION_SHIPPED = (_ROOT / "evaluate").is_dir()
# The chapter tools for books wait for the book pipeline, so they too live only in the source repository.
BOOK_TOOLS_SHIPPED = (_ROOT / "cli" / "split_cmd.py").is_file()

_DEFAULT: dict = {
    "input_folder": "./input",
    "output_folder": "./output",
    "scan_subfolders": False,
    "workers": 4,
    "split_books": False,
    "book_page_threshold": 100,
    "max_chapters": 80,
    "toc_headings": ["contents", "table of contents", "inhalt", "inhaltsverzeichnis"],
    "ocr_dpi": 300,
    "tesseract_cmd": "",
    "refine_snap_lines": 0,
    "refine_unit_slack": 1,
}


# Where the Windows installer puts Tesseract, which it does not add to PATH.
_WINDOWS_TESSERACT = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Tesseract-OCR" / "tesseract.exe"

# Folder settings an environment variable may override, so a launcher can point
# this app at the user's own folders without editing config.yaml.
_FOLDER_ENV = {
    "input_folder": "PEPAPREP_INPUT_DIR",
    "output_folder": "PEPAPREP_OUTPUT_DIR",
}

# Switches an environment variable may turn on or off without editing config.yaml: whether the
# input folder's sub-folders are searched too, and whether a PDF longer than book_page_threshold
# is split into chapters.
_SWITCH_ENV = {
    "scan_subfolders": "PEPAPREP_SUBFOLDERS",
    "split_books": "PEPAPREP_SPLIT_BOOKS",
}

# Run settings an environment variable may override, each a whole number.
_NUMBER_ENV = {
    "workers": "PEPAPREP_WORKERS",
    "ocr_dpi": "PEPAPREP_OCR_DPI",
    "book_page_threshold": "PEPAPREP_BOOK_PAGES",
    "max_chapters": "PEPAPREP_MAX_CHAPTERS",
}
_YES_WORDS = ("1", "true", "yes", "on")

# Folder settings written as relative paths are read from the data root, not from
# wherever the command happens to be started.
_FOLDER_KEYS = [
    "input_folder",
    "output_folder",
]


def load() -> dict:
    cfg = dict(_DEFAULT)
    if _CONFIG_PATH.exists():
        with _CONFIG_PATH.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        cfg.update(data)
    for key, env_var in _FOLDER_ENV.items():
        if os.environ.get(env_var):
            cfg[key] = os.environ[env_var]
    for key, env_var in _SWITCH_ENV.items():
        wanted = os.environ.get(env_var, "")
        if wanted:
            cfg[key] = wanted.lower() in _YES_WORDS
    for key, env_var in _NUMBER_ENV.items():
        if os.environ.get(env_var, "").isdigit():
            cfg[key] = int(os.environ[env_var])
    for key in _FOLDER_KEYS:
        folder = Path(cfg[key])
        if not folder.is_absolute():
            cfg[key] = str((DATA_ROOT / folder).resolve())
    return cfg


def save(cfg: dict) -> None:
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    with _CONFIG_PATH.open("w", encoding="utf-8") as f:
        yaml.dump(cfg, f, default_flow_style=False, allow_unicode=True)


def tesseract_path(cfg: dict) -> str:
    """The Tesseract program to run: the configured one, then the one on PATH, then the Windows default."""
    if cfg.get("tesseract_cmd"):
        return cfg["tesseract_cmd"]
    on_path = shutil.which("tesseract")
    if on_path:
        return on_path
    if _WINDOWS_TESSERACT.exists():
        return str(_WINDOWS_TESSERACT)
    return ""
