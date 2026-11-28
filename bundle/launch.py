"""Run one bundled app's manage.py with its own folder on the import path and the console's chosen folders, models and keys.
Installed as each app's command.
"""
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

APPS_FOLDER = Path(__file__).resolve().parent / "apps"
DEFAULT_PROJECT = Path.home() / "pepa-workers"
CONSOLE = "pepa-console"


def app_to_run():
    """The app's name: the command that started it, or the word after `python -m pepa_workers`."""
    name = Path(sys.argv[0]).stem
    if name != "__main__":
        return name
    if len(sys.argv) < 2:
        apps = sorted(folder.name.removeprefix("pepa-") for folder in APPS_FOLDER.iterdir() if (folder / "manage.py").exists())
        raise SystemExit(f"Name an app to run, one of: {', '.join(apps)}. For a menu of every worker: pepa-console --cli")
    name = sys.argv.pop(1)
    if not name.startswith("pepa-"):
        name = "pepa-" + name
    return name


def console_choices(app_name):
    """The variables the console gives a job of this app, so its own command works on the same folders with the same keys; empty when the console cannot say."""
    console_folder = APPS_FOLDER / CONSOLE
    done = subprocess.run(
        [sys.executable, "manage.py", "environment", app_name],
        cwd=console_folder,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if done.returncode != 0:
        print(f"  ⚠ The console's folders and keys could not be read, so {app_name} uses its own: {done.stderr.strip()}", file=sys.stderr)
        return {}
    return json.loads(done.stdout)


def main():
    app_name = app_to_run()
    app_folder = APPS_FOLDER / app_name
    if not (app_folder / "manage.py").exists():
        raise SystemExit(f"This package does not hold {app_name}.")
    set_by_user = set(os.environ)
    if not os.environ.get("PEPA_PROJECT"):
        os.environ["PEPA_PROJECT"] = str(DEFAULT_PROJECT)
    if app_name != CONSOLE:
        for name, value in console_choices(app_name).items():
            if name not in set_by_user:
                os.environ[name] = value
    sys.path.insert(0, str(app_folder))
    runpy.run_path(str(app_folder / "manage.py"), run_name="__main__")


if __name__ == "__main__":
    main()
