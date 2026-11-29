"""Try the working tree in a fresh Windows Sandbox through the workspace's sandbox-try tool, never on this machine."""
import subprocess
import sys
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parent.parent
SANDBOX_TRY = REPOSITORY.parent.parent / "workspace-tools" / "sandbox-try" / "manage.py"


def run():
    """Hand the trial to sandbox-try, which builds the development wheel and opens or reloads Windows Sandbox.

    Raises:
        SystemExit: the workspace tool is not there.
    """
    if not SANDBOX_TRY.exists():
        raise SystemExit(f"try needs the workspace tool {SANDBOX_TRY}, which is not here.")
    return subprocess.run([sys.executable, str(SANDBOX_TRY), "try", str(REPOSITORY)]).returncode
