#!/usr/bin/env python3
"""Orchestrate the pepa-* child apps from one place. No arguments opens the web console, --cli a terminal menu of every worker.
"""
import argparse
import json
import sys
from pathlib import Path

from cli import ui
from registry import APPS, KIND_SYMBOL, get_command

INSTALLED = Path(__file__).resolve().parent.parent.name == "apps"
COMMAND = "pepa-console" if INSTALLED else "python manage.py"


def cmd_status(as_json: bool = False) -> int:
    if as_json:
        apps = []
        for app in APPS:
            commands = [{"name": c.name, "kind": c.kind, "help": c.help} for c in app.commands]
            apps.append({"name": app.name, "blurb": app.blurb, "path": str(app.path), "commands": commands})
        print(json.dumps({"apps": apps}))
        return 0
    for app in APPS:
        print(f"{app.name}  :  {app.blurb}")
        for c in app.commands:
            mark = KIND_SYMBOL[c.kind]
            flags = " ".join(c.default_flags)
            tail = f"  ({flags})" if flags else ""
            print(f"  {mark} {c.name:<14} {c.kind:<11} {c.help}{tail}")
        print()
    return 0


def cmd_config(as_json: bool = False) -> int:
    from registry import ROOT
    interactive = 0
    for app in APPS:
        for command in app.commands:
            if command.kind in ("interactive", "terminal"):
                interactive += 1
    if as_json:
        print(json.dumps({"root": str(ROOT), "apps": len(APPS), "commands": sum(len(a.commands) for a in APPS), "interactive": interactive}))
        return 0
    print(f"root         {ROOT}")
    print(f"apps         {len(APPS)}")
    print(f"commands     {sum(len(a.commands) for a in APPS)}")
    print(f"interactive  {interactive} (run in a terminal)")
    return 0


def cmd_install() -> int:
    ui.step("Checking pepa-console")
    missing = []
    for module in ("flask",):
        try:
            __import__(module)
            ui.ok(f"{module} is installed")
        except ImportError:
            missing.append(module)
    if missing:
        ui.error(f"{', '.join(missing)} missing, run: pip install -r requirements.txt")
        return 1
    for a in APPS:
        found = a.path.exists()
        (ui.ok if found else ui.warn)(f"{a.name} {'found' if found else 'not found'}")
    return 0


def cmd_cli() -> int:
    if not sys.stdin.isatty():
        raise SystemExit(f"The menu of workers needs a terminal; run a worker's own command instead, see: {COMMAND} status")
    from cli.workers_menu import show
    return show()


def cmd_environment(app_name: str) -> int:
    """Print, as JSON, the variables the console gives a job of this app; each app's own command reads them."""
    from registry import get_app
    if get_app(app_name) is None:
        raise SystemExit(f"unknown app: {app_name}, see: {COMMAND} status")
    from runner import chosen_environment
    from web import models
    print(json.dumps(models.keys_for_their_servers(app_name, chosen_environment(app_name))))
    return 0


def cmd_run(app: str, command: str, extra: list[str]) -> int:
    if get_command(app, command) is None:
        raise SystemExit(f"unknown command: {app} {command}, see: {COMMAND} status")
    from runner import run_blocking
    return run_blocking(app, command, extra)


def main() -> int:
    parser = argparse.ArgumentParser(prog=COMMAND, description="Orchestrate the pepa-* child apps.")
    parser.add_argument("--cli", action="store_true", help="Show every worker in one terminal menu and open the one you choose")
    sub = parser.add_subparsers(dest="command")

    r = sub.add_parser("run", help="Run a child command headlessly and stream its output")
    r.add_argument("app", help="Child app, e.g. pepa-sum")
    r.add_argument("cmd", help="Subcommand, e.g. config")
    r.add_argument("extra", nargs=argparse.REMAINDER, help="Extra flags passed to the child")

    w = sub.add_parser("web", help="Open the web console in the browser (the default)")
    w.add_argument("--port", type=int, default=None, metavar="N", help="Port (default: 5190)")
    w.add_argument("--no-browser", action="store_true", help="Do not open a browser tab")

    st = sub.add_parser("status", help="List apps and their commands")
    st.add_argument("--json", action="store_true", help="Print the apps and commands as one JSON line")
    cf = sub.add_parser("config", help="Show effective configuration")
    cf.add_argument("--json", action="store_true", help="Print the configuration as one JSON line")
    sub.add_parser("install", help="Check dependencies and discover apps")
    en = sub.add_parser("environment", help="Print as JSON the folders, models, settings and keys chosen here for one app, keys included")
    en.add_argument("app", help="Child app, e.g. pepa-sum")

    args = parser.parse_args()

    if args.cli:
        return cmd_cli()
    if args.command is None:
        from web.app import run as run_web
        run_web(None, open_browser=True)
        return 0
    if args.command == "web":
        from web.app import run as run_web
        run_web(args.port, open_browser=not args.no_browser)
        return 0
    if args.command == "status":
        return cmd_status(as_json=args.json)
    if args.command == "config":
        return cmd_config(as_json=args.json)
    if args.command == "install":
        return cmd_install()
    if args.command == "run":
        return cmd_run(args.app, args.cmd, args.extra)
    if args.command == "environment":
        return cmd_environment(args.app)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main() or 0)
    except KeyboardInterrupt:
        print("\n\n  Interrupted.", file=sys.stderr)
        sys.exit(0)
    except SystemExit as e:
        if isinstance(e.code, str):
            ui.error(e.code)
            sys.exit(1)
        raise
