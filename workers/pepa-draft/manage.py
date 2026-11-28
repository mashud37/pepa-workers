#!/usr/bin/env python3
import argparse
import io
import sys

import config
from cli import install, menu, ui


def _handle_draft(args):
    from cli import draft_cmd
    skip = set()
    if args.no_retrieval:
        skip.add("retrieval")
    if args.no_style:
        skip.add("style")
    draft_cmd.run({
        "review_file": args.review,
        "plan_file": args.plan,
        "sections_file": args.sections,
        "backend": args.backend,
        "skip": skip,
        "passages": args.passages,
        "style_samples": args.style_samples,
        "style_profile": args.style_profile,
        "accept_sections": args.accept_sections,
        "only_estimate": args.estimate,
        "output_name": args.output,
        "approved": args.approve_cost,
    })


def _handle_sections(args):
    from cli import sections_cmd
    sections_cmd.run(plan_file=args.plan, reset=args.reset)


def _handle_style(args):
    from cli import style_cmd
    style_cmd.run(action=args.action, file_path=args.file, profile=args.profile)


def _handle_config(args):
    from cli import config_cmd
    config_cmd.run(as_json=args.json)


def _handle_setup(args):
    from cli import setup_cmd
    setup_cmd.run({
        "llm_base_url": args.llm_base_url,
        "llm_model": args.llm_model,
        "ollama_base_url": args.ollama_base_url,
        "review_index": args.review_index,
    })


_HANDLERS = {
    "draft": _handle_draft,
    "sections": _handle_sections,
    "style": _handle_style,
    "config": _handle_config,
    "setup": _handle_setup,
    "install": lambda _: install.run(),
}


def main():
    parser = argparse.ArgumentParser(prog=config.COMMAND, description="pepa-draft (experimental): see how an outline reads in prose")
    parser.add_argument("--no-input", action="store_true", help="Never ask a question: each one takes its default answer")
    sub = parser.add_subparsers(dest="command")

    dr = sub.add_parser("draft", help="Sketch a paper in prose from an outline (experimental)")
    dr.add_argument("--review", default=None, metavar="FILE", help="Literature notes from pepa-review (default: the newest)")
    dr.add_argument("--plan", default=None, metavar="FILE", help="Outline from pepa-plan (default: the newest)")
    dr.add_argument("--sections", default=None, metavar="FILE", help="Section assignment file (default: the one saved beside the outline)")
    dr.add_argument("--backend", default=None, choices=("anthropic", "openai-compatible"), help="Which kind of model server writes the sketch")
    dr.add_argument("--no-retrieval", action="store_true", help="Read no passages from the literature (same as --passages 0)")
    dr.add_argument("--no-style", action="store_true", help="Read no samples of your own writing (same as --style-samples 0)")
    dr.add_argument("--passages", type=int, default=config.RETRIEVAL_K, metavar="N", help=f"Passages from the literature each section's call reads (default: {config.RETRIEVAL_K}; 0 reads none)")
    dr.add_argument("--style-samples", type=int, default=config.STYLE_K, metavar="N", help=f"Samples of your own writing each section's call reads (default: {config.STYLE_K}; 0 reads none)")
    dr.add_argument("--style-profile", default=None, metavar="PROFILE", help="Which set of your writing samples to match")
    dr.add_argument("--accept-sections", action="store_true", help="Sketch with the outline's sections as its move labels place them, without asking")
    dr.add_argument("-o", "--output", default=None, metavar="NAME", help="File name for the sketch in output/ (default: from the time)")
    dr.add_argument("--estimate", action="store_true", help="Print the estimated cost of the sketch as JSON, and stop")
    dr.add_argument("--approve-cost", nargs="?", type=float, const=float("inf"), default=None, metavar="DOLLARS", help="Spend without asking; with an amount, stop before spending if the estimate is higher")

    sc = sub.add_parser("sections", help="Assign outline paragraphs to sections")
    sc.add_argument("--plan", default=None, metavar="FILE", help="Outline whose sections to assign")
    sc.add_argument("--reset", action="store_true", help="Start again from the move-label defaults")

    st = sub.add_parser("style", help="Manage author writing samples for style matching")
    st.add_argument("action", nargs="?", choices=("add", "list", "remove", "build", "switch", "list-profiles"), help="What to do with your writing samples")
    st.add_argument("--file", default=None, metavar="FILE", help="Writing sample to add or remove")
    st.add_argument("--profile", default=None, metavar="PROFILE", help="Set of writing samples to use")

    cf = sub.add_parser("config", help="Show effective configuration")
    cf.add_argument("--json", action="store_true", help="Print the settings as one JSON line")

    su = sub.add_parser("setup", help="Configure API keys and paths; any flag saves without asking (keys only interactively or from the environment)")
    su.add_argument("--llm-base-url", default=None, metavar="URL", help="OpenAI-compatible server address")
    su.add_argument("--llm-model", default=None, metavar="NAME", help="OpenAI-compatible model name")
    su.add_argument("--ollama-base-url", default=None, metavar="URL", help="Ollama base URL for embeddings")
    su.add_argument("--review-index", default=None, metavar="FILE", help="Path to pepa-review index.json")
    sub.add_parser("install", help="Set up files and check dependencies")

    args = parser.parse_args()
    if args.no_input:
        sys.stdin = io.StringIO()
    if args.command is None:
        return menu.main()
    handler = _HANDLERS.get(args.command)
    if handler:
        return handler(args)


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
