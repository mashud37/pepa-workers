#!/usr/bin/env python3
"""Summarise academic PDFs into structured, comparable Markdown. No
arguments launches the interactive menu; any subcommand runs directly.
"""
import argparse
import io
import sys
from pathlib import Path

import config
from cli import batches, cleanup, install, menu, settings, show_config, summarize, ui


def _add_setting_commands(sub):
    st = sub.add_parser("settings", help="Choose backend + paragraph-rundown method; any flag saves without asking")
    st.add_argument("--backend", choices=list(config.BACKENDS), help="Model backend")
    st.add_argument("--para-method", choices=list(config.PARA_METHODS), help="Paragraph rundown method")
    st.add_argument("--on-existing", choices=list(config.ON_EXISTING_MODES), help="What to do with a paper already done")
    st.add_argument("--mode", choices=list(config.MODES), help="Run mode")
    st.add_argument("--speed", choices=list(config.SPEED_TIERS), help="Parallel speed tier")
    st.add_argument("--ocr", choices=list(config.OCR_MODES), help="Scanned-PDF OCR")

    cf = sub.add_parser("config", help="Print effective config and cost note")
    cf.add_argument("--json", action="store_true", help="Print the settings as one JSON line")


def main():
    parser = argparse.ArgumentParser(
        prog=config.COMMAND,
        description="Summarise PDFs in input/ into structured Markdown in output/.",
    )
    parser.add_argument("--no-input", action="store_true", help="Never ask a question: each one takes its default answer")
    sub = parser.add_subparsers(dest="command")

    s = sub.add_parser("summarize", help="Summarise every paper in the input folder")
    s.add_argument("-i", "--input", type=Path, help="Input folder of PDFs")
    s.add_argument("-o", "--output", type=Path, help="Output folder for documents")
    s.add_argument("-f", "--force", action="store_true", help="Redo papers already processed")
    s.add_argument("--mode", choices=["auto", "serial", "parallel", "batch"],
                   help="Execution mode (default: auto, chosen by estimated time)")
    s.add_argument("--estimate", action="store_true", help="Print the papers to do, the estimated cost and each mode's time as JSON, then stop")
    s.add_argument("--more", type=int, default=0, help="With --estimate, count this many papers more than the input folder holds")
    s.add_argument("--wait", action="store_true", help="In batch mode, wait for the batch and write its papers before stopping")
    s.add_argument("--approve-cost", nargs="?", type=float, const=float("inf"), default=None, metavar="DOLLARS", help="Spend without asking; with an amount, stop before spending if the estimate is higher")

    b = sub.add_parser("batches", help="Check batches sent to Anthropic or OpenAI and write the papers of those that ended")
    b.add_argument("--cancel", metavar="BATCH", help="Ask Anthropic to stop this batch; answered requests are still written")
    b.add_argument("--forget", metavar="BATCH", help="Remove a collected batch from the list")
    b.add_argument("--json", action="store_true", help="Print the batches as one JSON line")
    b.add_argument("--wait", action="store_true", help="Wait until every open batch has ended and its papers are written")

    c = sub.add_parser("clean", help="Delete failed outputs (sum_ files missing the template) + their pairs")
    c.add_argument("-o", "--output", type=Path, help="Output folder to clean")
    c.add_argument("-n", "--dry-run", action="store_true", help="List what would be deleted, delete nothing")
    c.add_argument("-f", "--force", action="store_true", help="Delete without confirmation")

    _add_setting_commands(sub)

    sub.add_parser("install", help="Create env.yaml, store API key, check dependencies")

    args = parser.parse_args()
    if args.no_input:
        sys.stdin = io.StringIO()
    if args.command is None:
        return menu.main()
    if args.command == "summarize" and args.estimate:
        return summarize.print_estimate(input_dir=args.input, output_dir=args.output,
                                        force=args.force, mode=args.mode, more=args.more)
    if args.command == "summarize":
        return summarize.run(vars(args))
    if args.command == "batches":
        return batches.run(cancel=args.cancel, forget=args.forget, as_json=args.json, wait_for_all=args.wait)
    if args.command == "clean":
        return cleanup.run(output_dir=args.output, dry_run=args.dry_run, force=args.force)
    if args.command == "settings":
        return settings.run({
            "BACKEND": args.backend,
            "PARA_METHOD": args.para_method,
            "ON_EXISTING": args.on_existing,
            "MODE": args.mode,
            "SPEED": args.speed,
            "OCR": args.ocr,
        })
    if args.command == "config":
        return show_config.run(as_json=args.json)
    if args.command == "install":
        return install.run()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n\n  Interrupted.", file=sys.stderr)
        sys.exit(0)
    except SystemExit as e:
        if isinstance(e.code, str):
            ui.error(e.code)
            sys.exit(1)
        raise
