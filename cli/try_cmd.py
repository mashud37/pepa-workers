"""Try the working tree in a fresh Windows Sandbox through the workspace's sandbox-try tool, never on this machine."""
import subprocess
import sys
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parent.parent
SANDBOX_TRY = REPOSITORY.parent.parent / "workspace-tools" / "sandbox-try" / "manage.py"


def run(release=None):
    """Hand the trial to sandbox-try: the working tree's build, or a release from PyPI when one is asked for (empty means the newest).

    Raises:
        SystemExit: the workspace tool is not there.
    """
    if not SANDBOX_TRY.exists():
        raise SystemExit(f"try needs the workspace tool {SANDBOX_TRY}, which is not here.")
    command = [sys.executable, str(SANDBOX_TRY), "try", str(REPOSITORY)]
    if release is not None:
        command.extend(["--release", release] if release else ["--release"])
    return subprocess.run(command).returncode
