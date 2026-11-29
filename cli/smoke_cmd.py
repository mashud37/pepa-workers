"""Smoke-test the newest wheel: in Windows Sandbox on this machine, in a fresh environment on GitHub's own machine during a release."""
import configparser
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from bundle import manifest

from . import ui

TEST_ENVIRONMENT = Path(tempfile.gettempdir()) / "pepa-workers-testenv"
HELP_SECONDS = 180
SANDBOX_TRY = manifest.ROOT.parent.parent / "workspace-tools" / "sandbox-try" / "manage.py"
ENTRY_POINTS_FILE = ".dist-info/entry_points.txt"


def newest_wheel():
    """The wheel a smoke test runs against.

    Raises:
        SystemExit: nothing has been built yet.
    """
    wheels = sorted(manifest.DIST_FOLDER.glob("*.whl"))
    if not wheels:
        raise SystemExit("No wheel in dist. Build one first: python manage.py bundle --dev")
    return wheels[-1]


def wheel_commands(wheel):
    """The commands a wheel installs, read from its own list of entry points, so a release wheel is tested on
    the apps it ships and a development wheel on every app."""
    with zipfile.ZipFile(wheel) as packed:
        listed = [name for name in packed.namelist() if name.endswith(ENTRY_POINTS_FILE)]
        if not listed:
            raise SystemExit(f"{wheel.name} lists no commands.")
        text = packed.read(listed[0]).decode("utf-8")
    entry_points = configparser.ConfigParser()
    entry_points.read_string(text)
    return sorted(entry_points["console_scripts"])


def fresh_environment():
    """Make an empty virtual environment for the test and return the python inside it."""
    if TEST_ENVIRONMENT.exists():
        shutil.rmtree(TEST_ENVIRONMENT)
    subprocess.run([sys.executable, "-m", "venv", str(TEST_ENVIRONMENT)], check=True)
    if os.name == "nt":
        return TEST_ENVIRONMENT / "Scripts" / "python.exe"
    return TEST_ENVIRONMENT / "bin" / "python"


def install_wheel(python_path, wheel):
    """Install the wheel and every dependency it names into the test environment.

    Raises:
        SystemExit: the install failed.
    """
    asked = [str(python_path), "-m", "pip", "install", "--quiet", str(wheel)]
    if subprocess.run(asked).returncode != 0:
        raise SystemExit(f"Could not install {wheel.name}.")


def command_path(name):
    """Where one app's command lands inside the test environment."""
    if os.name == "nt":
        return TEST_ENVIRONMENT / "Scripts" / f"{name}.exe"
    return TEST_ENVIRONMENT / "bin" / name


def help_row(name):
    """Run one app's command with --help and report how it ended."""
    path = command_path(name)
    if not path.exists():
        return {"app": name, "command": "missing", "exit": "", "first line": ""}
    try:
        ran = subprocess.run([str(path), "--help"], capture_output=True, text=True, timeout=HELP_SECONDS)
    except subprocess.TimeoutExpired:
        return {"app": name, "command": "hung", "exit": "", "first line": ""}
    printed = (ran.stdout + ran.stderr).strip().splitlines()
    return {
        "app": name,
        "command": "ran" if ran.returncode == 0 else "failed",
        "exit": ran.returncode,
        "first line": printed[0][:60] if printed else "",
    }


def run_here():
    """Install the newest wheel in a fresh environment and run --help once for every command it installs."""
    wheel = newest_wheel()
    names = wheel_commands(wheel)

    ui.step("Plan")
    ui.info("Step 1/2: Install the wheel in a fresh environment")
    ui.info(f"Step 2/2: Run --help for {len(names)} app(s)")

    ui.step("Step 1/2: Install")
    ui.info(wheel.name)
    python_path = fresh_environment()
    install_wheel(python_path, wheel)
    ui.ok(f"installed into {TEST_ENVIRONMENT}")

    ui.step(f"Step 2/2: Commands  [{len(names)} app(s)]")
    rows = []
    for number, name in enumerate(names, 1):
        ui.info(f"[{number}/{len(names)}] {name} --help")
        rows.append(help_row(name))
    ui.table(rows, ["app", "command", "exit", "first line"])

    failed = [row for row in rows if row["command"] != "ran"]
    if failed:
        ui.error(f"{len(failed)} of {len(rows)} command(s) did not run")
        return 1
    ui.ok(f"{len(rows)} command(s) ran")
    return 0


def run():
    """Smoke-test the newest wheel in Windows Sandbox, or here when this is GitHub's own machine running a release.

    Raises:
        SystemExit: off GitHub, the workspace tool sandbox-try is not there.
    """
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return run_here()
    if not SANDBOX_TRY.exists():
        raise SystemExit(f"test needs the workspace tool {SANDBOX_TRY}, which is not here.")
    command = [sys.executable, str(SANDBOX_TRY), "smoke", str(manifest.ROOT), "--wheel", str(newest_wheel())]
    return subprocess.run(command).returncode
