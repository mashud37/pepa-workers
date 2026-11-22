"""Install a development wheel as a user's pip install would and open a window to try it in.
The developer sees what a user meets on this machine."""
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from bundle import manifest
from bundle.launch import DEFAULT_PROJECT

from . import bundle_cmd, ui

TRIAL_FOLDER = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "pepa-workers-trial"
TRIAL_ENVIRONMENT = TRIAL_FOLDER / "venv"
OLD_PROFILES = TRIAL_FOLDER / "old-profiles"
SETTINGS_FOLDER_NAME = "pepa-workers"
PEPA_VARIABLE_PREFIX = "PEPA"


def settings_folder():
    """Where the installed console keeps its keys, folders and options for this user."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / SETTINGS_FOLDER_NAME
    return Path.home() / ".config" / SETTINGS_FOLDER_NAME


def move_profile_aside():
    """Move the user's pepa settings and project folder out of the way, so the next start is a first one.

    Returns:
        the folder the old profile went to, or None when there was nothing to move.
    """
    present = [folder for folder in [settings_folder(), DEFAULT_PROJECT] if folder.exists()]
    if not present:
        return None
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M%S")
    destination = OLD_PROFILES / stamp
    destination.mkdir(parents=True)
    for folder in present:
        target = destination / ("settings" if folder == settings_folder() else "project")
        shutil.move(str(folder), str(target))
    return destination


def fresh_environment():
    """Make an empty virtual environment for the trial and return the python inside it."""
    if TRIAL_ENVIRONMENT.exists():
        try:
            shutil.rmtree(TRIAL_ENVIRONMENT)
        except PermissionError:
            raise SystemExit(
                "The trial is still running somewhere: close every window running pepa-console from it, then run try again."
            ) from None
    TRIAL_FOLDER.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "venv", str(TRIAL_ENVIRONMENT)], check=True)
    if os.name == "nt":
        return TRIAL_ENVIRONMENT / "Scripts" / "python.exe"
    return TRIAL_ENVIRONMENT / "bin" / "python"


def install_wheel(python_path, wheel):
    """Install the wheel and every dependency it names, showing pip's own progress.

    Raises:
        SystemExit: the install failed.
    """
    asked = [str(python_path), "-m", "pip", "install", "--disable-pip-version-check", str(wheel)]
    if subprocess.run(asked).returncode != 0:
        raise SystemExit(f"Could not install {wheel.name}.")


def user_environment():
    """This process's environment without any PEPA variable, as a new user's shell would have it."""
    environment = dict(os.environ)
    for name in list(environment):
        if name.upper().startswith(PEPA_VARIABLE_PREFIX):
            del environment[name]
    return environment


def open_trial_window(wheel):
    """Open a PowerShell window in the home folder with the trial environment's commands on the PATH."""
    scripts = TRIAL_ENVIRONMENT / "Scripts"
    greeting = f"{wheel.name} is installed as a user would have it. Type pepa-console to start."
    commands = f"$env:PATH = '{scripts};' + $env:PATH; Write-Host '{greeting}'"
    subprocess.Popen(
        ["powershell", "-NoExit", "-Command", commands],
        cwd=str(Path.home()),
        env=user_environment(),
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )


def run(fresh=False):
    """Build the development wheel, install it in a clean environment, and open a window to try it in."""
    if Path(sys.prefix).resolve() == TRIAL_ENVIRONMENT.resolve():
        raise SystemExit(
            "This window runs the trial's own Python, which try replaces. "
            "Run python manage.py try from an ordinary PowerShell window in projects/pepa-workers."
        )
    ui.step("Plan")
    ui.info("Step 1/4: Build the development wheel from the working tree")
    ui.info("Step 2/4: Move the old profile aside" if fresh else "Step 2/4: Keep the profile from the last trial")
    ui.info("Step 3/4: Install the wheel in a clean environment, as pip install pepa-workers would")
    ui.info("Step 4/4: Open a window to try it in")

    bundle_cmd.run(dev=True)
    wheels = list(manifest.DIST_FOLDER.glob("*.whl"))
    wheel = max(wheels, key=lambda path: path.stat().st_mtime)

    ui.step("Step 2/4: Profile")
    if fresh:
        moved_to = move_profile_aside()
        if moved_to:
            ui.ok(f"old profile moved to {moved_to}")
        else:
            ui.ok("no profile yet, the console starts as on a first install")
    else:
        ui.info(f"settings stay in {settings_folder()}, papers in {DEFAULT_PROJECT}")

    ui.step("Step 3/4: Install")
    ui.info(f"{wheel.name} into {TRIAL_ENVIRONMENT}")
    python_path = fresh_environment()
    install_wheel(python_path, wheel)
    ui.ok("installed")

    ui.step("Step 4/4: Try it")
    if os.name != "nt":
        ui.info(f"run: source {TRIAL_ENVIRONMENT / 'bin' / 'activate'} && pepa-console")
        return 0
    open_trial_window(wheel)
    ui.ok("a PowerShell window is open; type pepa-console there")
    return 0
