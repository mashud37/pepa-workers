"""Show every worker in one terminal menu and open the chosen worker's own menu with the console's folders, models and keys.
`pepa-console --cli` starts it.
"""
import subprocess
import sys

from cli import ui
from registry import APPS
from runner import job_environment

CONSOLE = "pepa-console"


def open_worker(app):
    """Run one worker's own menu in its folder, as its own command would, and come back when it closes."""
    ui.info(f"Opening {app.name}; an empty line closes its menu and brings you back here.")
    subprocess.run([sys.executable, "manage.py"], cwd=app.path, env=job_environment(app.name))


def show():
    """The menu of workers, shown again after each one closes, until an empty line closes it."""
    workers = [app for app in APPS if app.name != CONSOLE and app.path.exists()]
    ui.header("pepa-workers")
    ui.info("Each worker is also its own command, such as pepa-sum. The web console is pepa-console.")
    while True:
        choice = ui.menu("Choose a worker", [(app.name, app.blurb) for app in workers])
        if choice is None:
            return 0
        ui.run_action(open_worker, workers[choice])
