#!/usr/bin/env python3
import argparse
import io
import sys

import config
from cli import install, menu, ui


def _add_biblio(sub):
    bi = sub.add_parser("biblio", help="Bibliography: fetch from OpenAlex, ingest, export, stats, network")
    bi.add_argument("subcmd", choices=["fetch", "ingest", "export", "stats", "network"], help="fetch | ingest | export | stats | network")
    bi.add_argument("--zotero", default=None, metavar="FILE", help="With fetch: a reference export (CSL JSON, BibTeX or RIS) whose DOIs are tried first")
    bi.add_argument("--zotero-local", action="store_true", help="With fetch: read the reference records from the running Zotero app instead of a file")
    bi.add_argument("--paid-search", action="store_true", help="With fetch: search OpenAlex by title, at a cost, for papers the free sources miss")
    bi.add_argument("--force", action="store_true", help="With fetch: look up papers already stored again")
    bi.add_argument("--estimate", action="store_true", help="With fetch: print the lookups and their cost as JSON, and stop")
    bi.add_argument("--works", default=None, metavar="FILE", help="Works metadata file (CSV or JSONL), required for ingest")
    bi.add_argument("--citations", default=None, metavar="FILE", help="Citations edge-list file (CSV or JSONL), optional for ingest")
    bi.add_argument("--graph-type", default="citation", choices=["citation", "coupling"], metavar="TYPE", help="citation (default) or coupling")
    bi.add_argument("--format", default="html", choices=["html", "graphml"], metavar="FMT", help="html (default) or graphml")
    bi.add_argument("--output", default=None, metavar="DIR", help="Output directory (default: output/)")


def _build_parser():
    parser = argparse.ArgumentParser(prog=config.COMMAND, description="pepa-review")
    parser.add_argument("--no-input", action="store_true", help="Never ask a question: each one takes its default answer")
    sub = parser.add_subparsers(dest="command")

    r = sub.add_parser("review", help="Gather notes on what the literature says about your points")
    r.add_argument("--input", default=None, metavar="FILE", help="Path to a file of your points (default: pick from input/ or editor)")
    r.add_argument("--auto", action="store_true", help="Auto-select works by similarity instead of prompting")
    r.add_argument("--list", default=None, metavar="FILE", help="Path to a stem list (e.g. exported from pepa-reader) to select works from")
    r.add_argument("--structure", default=None, choices=["follow", "synthesise"], help="Follow your points, or find the threads in the works (default: ask)")
    r.add_argument("-o", "--output", default=None, metavar="NAME", help="File name for the notes in output/ (default: from the points file and the time)")
    r.add_argument("--estimate", action="store_true", help="Print the cost as JSON, and stop")

    g = sub.add_parser("gaps", help="Find what a text does not yet engage in the corpus")
    g.add_argument("--input", default=None, metavar="FILE", help="Path to the text (default: pick from input/)")
    g.add_argument("--list", default=None, metavar="FILE", help="Check only against the papers in this literature list")
    g.add_argument("-o", "--output", default=None, metavar="NAME", help="File name for the report in output/ (default: from the text and the time)")
    g.add_argument("--estimate", action="store_true", help="Print the most the check can cost as JSON, and stop")

    e = sub.add_parser("explore", help="Interactive discovery over the corpus")
    e.add_argument("--query", default=None, metavar="QUERY", help="Initial query (default: interactive prompt)")

    ak = sub.add_parser("ask", help="Answer one question about the literature, kept in output/")
    ak.add_argument("--question", default="", metavar="TEXT", help="The question")
    ak.add_argument("--conversation", default=None, metavar="FILE", help="A conversation in output/ to follow up, or the name for a new one")
    ak.add_argument("--list", default=None, metavar="FILE", help="Answer only from the papers in this literature list")
    ak.add_argument("--estimate", action="store_true", help="Print the cost of one question as JSON, and stop")

    si = sub.add_parser("similar", help="Find the indexed papers closest to a document")
    si.add_argument("--input", required=True, metavar="FILE", help="A text or markdown file, such as a draft")
    si.add_argument("--estimate", action="store_true", help="Print the embedding tokens and their cost as JSON, and stop")
    si.add_argument("--json", action="store_true", help="Print the papers as JSON instead of a table")

    mp = sub.add_parser("map", help="Generate corpus thematic map")
    mp.add_argument("--threads", type=int, default=None, metavar="N", help="Target thread count for k-means fallback (default: auto)")
    mp.add_argument("--list", default=None, metavar="FILE", help="Map only the papers in this literature list")
    mp.add_argument("--estimate", action="store_true", help="Print the cost as JSON, and stop")

    tm = sub.add_parser("threadmap", help="Re-cluster one thread of a saved map in detail")
    tm.add_argument("--map", default=None, metavar="FILE", help="Corpus map file in output/ (default: pick interactively)")
    tm.add_argument("--thread", default=None, metavar="N|NAME|all", help="Thread number, name substring, or 'all' (default: pick interactively)")
    tm.add_argument("--estimate", action="store_true", help="Print the cost as JSON, and stop")

    ix = sub.add_parser("index", help="Build/refresh the embedding index")
    ix.add_argument("--force", action="store_true", help="Rebuild from scratch")
    ix.add_argument("--estimate", action="store_true", help="Print the papers to embed, the tokens and the cost as JSON, and stop")

    cf = sub.add_parser("config", help="Show effective configuration")
    cf.add_argument("--json", action="store_true", help="Print the settings as one JSON line")
    sub.add_parser("install", help="Set up files and check dependencies")

    _add_biblio(sub)
    return parser


def main():
    parser = _build_parser()
    args = parser.parse_args()
    if args.no_input:
        sys.stdin = io.StringIO()

    if args.command is None:
        return menu.main()
    if args.command == "review":
        from cli import review
        review.run({
            "outline_file": args.input,
            "auto": args.auto,
            "list_file": args.list,
            "structure": args.structure,
            "only_estimate": args.estimate,
            "output_name": args.output,
        })
    elif args.command == "gaps":
        from cli import gaps
        gaps.run({
            "input_file": args.input,
            "list_file": args.list,
            "only_estimate": args.estimate,
            "output_name": args.output,
        })
    elif args.command == "explore":
        from cli import explore
        explore.run(query=args.query)
    elif args.command == "ask":
        from cli import ask
        ask.run(args.question, conversation_name=args.conversation, list_file=args.list, only_estimate=args.estimate)
    elif args.command == "similar":
        from cli import similar
        similar.run(args.input, only_estimate=args.estimate, as_json=args.json)
    elif args.command == "map":
        from cli import map as map_cmd
        map_cmd.run(n_threads=args.threads, list_file=args.list, only_estimate=args.estimate)
    elif args.command == "threadmap":
        from cli import thread_map
        thread_map.run(map_file=args.map, thread=args.thread, only_estimate=args.estimate)
    elif args.command == "index":
        from cli import index_cmd
        index_cmd.run(force=args.force, only_estimate=args.estimate)
    elif args.command == "config":
        from cli import show_config
        show_config.run(as_json=args.json)
    elif args.command == "install":
        return install.run()
    elif args.command == "biblio":
        _biblio(args)


def _biblio(args):
    from cli import biblio_cmd
    biblio_cmd.run(args.subcmd, {
        "works_file": args.works,
        "citations_file": args.citations,
        "graph_type": args.graph_type,
        "fmt": args.format,
        "output_dir": args.output,
        "zotero": args.zotero,
        "zotero_local": args.zotero_local,
        "force": args.force,
        "only_estimate": args.estimate,
        "paid_search": args.paid_search,
    })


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
