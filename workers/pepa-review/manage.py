#!/usr/bin/env python3
import argparse
import io
import sys

import config
from cli import install, menu, ui

READ_HELP = "What is read of each paper, a comma list of brief, rundown, quotes and text (default: brief)"
CITE_STYLES = [
    "author-year",
    "author-year-title",
    "numbered",
]
CITE_HELP = "Cite as (Alaimo & Kallinikos 2017), with the short title added, or as [1] with a numbered source list (default: author-year)"


def _add_biblio(sub):
    bi = sub.add_parser("biblio", help="Bibliography: look up citations (Zotero, Crossref, OpenAlex), ingest, export, stats, network")
    bi.add_argument("subcmd", choices=["fetch", "ingest", "export", "stats", "network"], help="What to do: fetch looks papers up; ingest, export, stats and network work on the stored data")
    bi.add_argument("--zotero", default=None, metavar="FILE", help="With fetch: a Zotero export (CSL JSON, BibTeX or RIS) read as the zotero source")
    bi.add_argument("--zotero-local", action="store_true", help="With fetch: read the zotero source from the running Zotero app instead of a file")
    bi.add_argument("--sources", default=None, metavar="LIST", help="With fetch: the sources to ask, in order, comma separated, from zotero, own_doi, crossref, openalex_doi, opencitations, paid_search (default: own_doi,zotero,crossref,openalex_doi)")
    bi.add_argument("--details", default="zotero-openalex", choices=["zotero", "openalex", "zotero-openalex"], help="With fetch: where title, authors, year and journal come from (default: zotero-openalex, Zotero when it has the paper, else OpenAlex)")
    bi.add_argument("--links", default="on", choices=["on", "off"], help="With fetch: fetch who cites whom from the listed sources that give it, openalex_doi, paid_search and opencitations (default: on)")
    bi.add_argument("--paid-search", action="store_true", help="With fetch and no --sources: add a paid OpenAlex title search for papers the free sources miss")
    bi.add_argument("--force", action="store_true", help="With fetch: look up papers already stored again")
    bi.add_argument("--estimate", action="store_true", help="With fetch: print the lookups and their cost as JSON, and stop")
    bi.add_argument("--approve-cost", nargs="?", type=float, const=float("inf"), default=None, metavar="DOLLARS", help="Spend without asking; with an amount, stop before spending if the estimate is higher")
    bi.add_argument("--works", default=None, metavar="FILE", help="Works metadata file (CSV or JSONL), required for ingest")
    bi.add_argument("--citations", default=None, metavar="FILE", help="Citations edge-list file (CSV or JSONL), optional for ingest")
    bi.add_argument("--graph-type", default="citation", choices=["citation", "coupling"], metavar="TYPE", help="citation (default) or coupling")
    bi.add_argument("--format", default="html", choices=["html", "graphml"], metavar="FMT", help="html (default) or graphml")
    bi.add_argument("--output", default=None, metavar="DIR", help="Output directory (default: output/)")


def _add_review_and_gaps(sub):
    r = sub.add_parser("review", help="Gather notes on what the literature says about your points")
    r.add_argument("--input", default=None, metavar="FILE", help="Path to a file of your points (default: pick from input/ or editor)")
    r.add_argument("--auto", action="store_true", help="Auto-select works by similarity instead of prompting")
    r.add_argument("--list", default=None, metavar="FILE", help="Path to a stem list (e.g. exported from pepa-read or the console): every paper in it is used")
    r.add_argument("--structure", default=None, choices=["follow", "synthesise"], help="Follow your points, or find the threads in the works (default: ask)")
    r.add_argument("--read", default="brief", metavar="PARTS", help=READ_HELP)
    r.add_argument("--candidates", type=int, default=config.REVIEW_CANDIDATE_K, metavar="N", help=f"Papers found by meaning when choosing without a list (default: {config.REVIEW_CANDIDATE_K})")
    r.add_argument("--sections", type=int, default=None, metavar="N", help=f"Sections when finding the threads (default: {config.REVIEW_SECTIONS_MIN} to {config.REVIEW_SECTIONS_MAX})")
    r.add_argument("--cite", default="author-year", choices=CITE_STYLES, help=CITE_HELP)
    r.add_argument("-o", "--output", default=None, metavar="NAME", help="File name for the notes in output/ (default: from the points file and the time)")
    r.add_argument("--estimate", action="store_true", help="Print the cost as JSON, and stop")
    r.add_argument("--approve-cost", nargs="?", type=float, const=float("inf"), default=None, metavar="DOLLARS", help="Spend without asking; with an amount, stop before spending if the estimate is higher")

    g = sub.add_parser("gaps", help="Find what a text does not yet engage in the corpus")
    g.add_argument("--input", default=None, metavar="FILE", help="Path to the text (default: pick from input/)")
    g.add_argument("--list", default=None, metavar="FILE", help="Check only against the papers in this literature list")
    g.add_argument("--per-section", type=int, default=config.GAPS_PER_SECTION, metavar="N", help=f"Candidate papers weighed for each section (default: {config.GAPS_PER_SECTION})")
    g.add_argument("--read", default="brief", metavar="PARTS", help=READ_HELP)
    g.add_argument("-o", "--output", default=None, metavar="NAME", help="File name for the report in output/ (default: from the text and the time)")
    g.add_argument("--estimate", action="store_true", help="Print the estimated cost of the check as JSON, and stop")
    g.add_argument("--approve-cost", nargs="?", type=float, const=float("inf"), default=None, metavar="DOLLARS", help="Spend without asking; with an amount, stop before spending if the estimate is higher")


def _add_ask(sub):
    ak = sub.add_parser("ask", help="Answer one question about the literature, kept in output/")
    ak.add_argument("--question", default="", metavar="TEXT", help="The question")
    ak.add_argument("--conversation", default=None, metavar="FILE", help="A conversation in output/ to follow up, or the name for a new one")
    ak.add_argument("--papers", default=None, metavar="FILE", help="Answer from every paper in this list file, one stem per line; replaces a conversation's papers")
    ak.add_argument("--list", default=None, metavar="FILE", help="The same as --papers")
    ak.add_argument("--closest", type=int, default=config.ASK_CLOSEST, metavar="N", help=f"Without a list: answer from the N papers in the library closest to the question (default: {config.ASK_CLOSEST})")
    ak.add_argument("--read", default="brief", metavar="PARTS", help=READ_HELP)
    ak.add_argument("--passages", type=int, default=0, metavar="N", help="Of each paper's rundown and text, read only the N passages sharing most words with the question (default: 0, all)")
    ak.add_argument("--length", default="medium", metavar="LENGTH", help="short (150 words), medium (400), long (800) or a number of words (default: medium)")
    ak.add_argument("--cite", default="author-year", choices=CITE_STYLES, help=CITE_HELP)
    ak.add_argument("--follow-ups", default="on", choices=["on", "off"], help="End the answer with suggested follow-up questions (default: on)")
    ak.add_argument("--turns", default="all", metavar="N|all", help="Earlier questions and answers of the conversation to include (default: all)")
    ak.add_argument("--estimate", action="store_true", help="Print the cost of one question as JSON, and stop")
    ak.add_argument("--approve-cost", nargs="?", type=float, const=float("inf"), default=None, metavar="DOLLARS", help="Spend without asking; with an amount, stop before spending if the estimate is higher")


def _build_parser():
    parser = argparse.ArgumentParser(prog=config.COMMAND, description="pepa-review")
    parser.add_argument("--no-input", action="store_true", help="Never ask a question: each one takes its default answer")
    sub = parser.add_subparsers(dest="command")

    _add_review_and_gaps(sub)

    e = sub.add_parser("explore", help="Interactive discovery over the corpus")
    e.add_argument("--query", default=None, metavar="QUERY", help="Initial query (default: interactive prompt)")
    e.add_argument("--approve-cost", nargs="?", type=float, const=float("inf"), default=None, metavar="DOLLARS", help="Spend without asking; with an amount, stop before any answer estimated above it")

    _add_ask(sub)

    si = sub.add_parser("similar", help="Find the indexed papers closest to a document")
    si.add_argument("--input", required=True, metavar="FILE", help="A text or markdown file, such as a draft")
    si.add_argument("--count", type=int, default=config.SIMILAR_COUNT, metavar="N", help=f"Papers to show (default: {config.SIMILAR_COUNT})")
    si.add_argument("--estimate", action="store_true", help="Print the embedding tokens and their cost as JSON, and stop")
    si.add_argument("--approve-cost", nargs="?", type=float, const=float("inf"), default=None, metavar="DOLLARS", help="Spend without asking; with an amount, stop before spending if the estimate is higher")
    si.add_argument("--json", action="store_true", help="Print the papers as JSON instead of a table")
    si.add_argument("--papers", default=None, metavar="FILE", help="Look only among the papers in this list file, one stem per line")

    mp = sub.add_parser("map", help="Generate corpus thematic map")
    mp.add_argument("--threads", type=int, default=None, metavar="N", help="How many themes to find (default: chosen from the papers)")
    mp.add_argument("--list", default=None, metavar="FILE", help="Map only the papers in this literature list")
    mp.add_argument("--group-by", default="themes", choices=["themes", "citations", "both"], help="Group by themes, by who cites whom (from looked-up citations), or by both (default: themes)")
    mp.add_argument("--estimate", action="store_true", help="Print the cost as JSON, and stop")
    mp.add_argument("--approve-cost", nargs="?", type=float, const=float("inf"), default=None, metavar="DOLLARS", help="Spend without asking; with an amount, stop before spending if the estimate is higher")

    pl = sub.add_parser("place", help="Add the drawing to a saved map that has none, without a model call")
    pl.add_argument("--map", required=True, metavar="FILE", help="Map file in output/")

    tm = sub.add_parser("threadmap", help="Re-cluster one thread of a saved map in detail")
    tm.add_argument("--map", default=None, metavar="FILE", help="Corpus map file in output/ (default: pick interactively)")
    tm.add_argument("--thread", default=None, metavar="N|NAME|all", help="Thread number, name substring, or 'all' (default: pick interactively)")
    tm.add_argument("--estimate", action="store_true", help="Print the cost as JSON, and stop")
    tm.add_argument("--approve-cost", nargs="?", type=float, const=float("inf"), default=None, metavar="DOLLARS", help="Spend without asking; with an amount, stop before spending if the estimate is higher")

    ix = sub.add_parser("index", help="Build/refresh the embedding index")
    ix.add_argument("--force", action="store_true", help="Rebuild from scratch")
    ix.add_argument("--estimate", action="store_true", help="Print the papers to embed, the tokens and the cost as JSON, and stop")
    ix.add_argument("--approve-cost", nargs="?", type=float, const=float("inf"), default=None, metavar="DOLLARS", help="Spend without asking; with an amount, stop before spending if the estimate is higher")

    cf = sub.add_parser("config", help="Show effective configuration")
    cf.add_argument("--json", action="store_true", help="Print the settings as one JSON line")
    sub.add_parser("install", help="Set up files and check dependencies")

    _add_biblio(sub)
    return parser


def _ask(args):
    from cli import ask
    ask.run({
        "question": args.question,
        "conversation": args.conversation,
        "papers": args.papers or args.list,
        "closest": args.closest,
        "read": args.read,
        "passages": args.passages,
        "length": args.length,
        "cite": args.cite,
        "follow_ups": args.follow_ups,
        "turns": args.turns,
        "only_estimate": args.estimate,
        "approved": args.approve_cost,
    })


def _similar(args):
    from cli import similar
    similar.run({
        "input_file": args.input,
        "count": args.count,
        "only_estimate": args.estimate,
        "as_json": args.json,
        "list_file": args.papers,
        "approved": args.approve_cost,
    })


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
            "read": args.read,
            "candidates": args.candidates,
            "sections": args.sections,
            "cite": args.cite,
            "only_estimate": args.estimate,
            "output_name": args.output,
            "approved": args.approve_cost,
        })
    elif args.command == "gaps":
        from cli import gaps
        gaps.run({
            "input_file": args.input,
            "list_file": args.list,
            "per_section": args.per_section,
            "read": args.read,
            "only_estimate": args.estimate,
            "output_name": args.output,
            "approved": args.approve_cost,
        })
    elif args.command == "explore":
        from cli import explore
        explore.run(query=args.query, approved=args.approve_cost)
    elif args.command == "ask":
        _ask(args)
    elif args.command == "similar":
        _similar(args)
    elif args.command == "map":
        from cli import map as map_cmd
        map_cmd.run(n_threads=args.threads, list_file=args.list, only_estimate=args.estimate, group_by=args.group_by, approved=args.approve_cost)
    elif args.command == "place":
        from cli import place
        place.run(map_file=args.map)
    elif args.command == "threadmap":
        from cli import thread_map
        thread_map.run(map_file=args.map, thread=args.thread, only_estimate=args.estimate, approved=args.approve_cost)
    elif args.command == "index":
        from cli import index_cmd
        index_cmd.run(force=args.force, only_estimate=args.estimate, approved=args.approve_cost)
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
        "sources": args.sources,
        "details": args.details,
        "links": args.links,
        "approved": args.approve_cost,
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
