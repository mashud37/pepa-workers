"""Register the pepa-* child apps, their commands, form fields, and key variables.
The console shells out to each app's `manage.py` and never imports a child.
"""
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# The package installs every app into a folder named apps; the repository keeps them in workers.
INSTALLED = ROOT.name == "apps"

KIND_SYMBOL = {
    "safe": "·",
    "heavy": "▶",
    "destructive": "▶",
    "interactive": "✗",
    "terminal": "✗",
    "service": "◆",
}

# The field each paid command takes for the cost it may spend without asking.
APPROVE_COST = {"name": "--approve-cost", "type": "dollars", "help": "Spend up to this many dollars without asking"}

MODES = (
    "auto",
    "serial",
    "parallel",
    "batch",
)


@dataclass(frozen=True)
class Command:
    name: str
    kind: str
    help: str
    no_input: bool = False
    default_flags: tuple[str, ...] = ()
    fields: tuple[dict, ...] = ()


@dataclass(frozen=True)
class App:
    name: str
    blurb: str
    commands: list[Command]
    keys: tuple[str, ...] = ()

    @property
    def path(self) -> Path:
        return ROOT / self.name


APPS: list[App] = [
    App("pepa-prep", "Turns PDFs into clean text, on this computer", [
        Command("extract", "heavy", "Prepare every PDF in its folder of PDFs to prepare", fields=(
            {"name": "--file", "type": "text", "help": "Only the PDF with this file name"},
            {"name": "--force", "type": "bool", "help": "Prepare again, replacing earlier output"},
        )),
        Command("validate", "safe", "Check how well books were split into chapters, changing nothing", default_flags=("-n",)),
        Command("refine", "safe", "Find chapter boundaries that look wrong; tick the box below to repair them", fields=(
            {"name": "--apply", "type": "bool", "help": "Repair them instead of only listing them"},
            {"name": "--book", "type": "text", "help": "Only books whose file name contains this"},
        )),
        Command("install", "safe", "Check that everything it needs is installed"),
    ]),
    App("pepa-sum", "Summarises each paper: a summary, a paragraph-by-paragraph account, and checked quotes", [
        Command("config", "safe", "Show the settings it runs with and what a run costs"),
        Command("summarize", "heavy", "Summarise every paper in its folder of papers to summarise", fields=(
            {"name": "--input", "type": "folder", "help": "Folder of papers, if not its usual one"},
            {"name": "--output", "type": "folder", "help": "Folder for the summaries, if not its usual one"},
            {"name": "--force", "type": "bool", "help": "Summarise again the papers already summarised"},
            {"name": "--mode", "type": "choice", "choices": MODES, "help": "How to run: auto picks the fastest"},
            APPROVE_COST,
            {"name": "--wait", "type": "bool", "help": "In batch mode, wait for the batch and write its papers"},
        )),
        Command("batches", "safe", "Check batches sent to Anthropic or OpenAI and write the papers of those that ended", fields=(
            {"name": "--cancel", "type": "text", "help": "Batch to stop; papers already answered are still written"},
            {"name": "--forget", "type": "text", "help": "Collected batch to remove from the list"},
            {"name": "--wait", "type": "bool", "help": "Wait until every open batch has ended and its papers are written"},
        )),
        Command("clean", "safe", "List summaries that came out broken, deleting nothing", default_flags=("-n",), fields=(
            {"name": "--output", "type": "folder", "help": "Folder to check, if not its usual one"},
        )),
        Command("install", "safe", "Set up its settings file and key, and check what it needs is installed"),
    ], keys=("ANTHROPIC_API_KEY", "PEPA_LLM_API_KEY")),
    App("pepa-read", "Searches the prepared texts and summaries, and keeps your lists", [
        Command("index", "safe", "Build or refresh the search index", fields=(
            {"name": "--force", "type": "bool", "help": "Index every file again, even unchanged ones"},
        )),
        Command("search", "safe", "Search once and show the results here", fields=(
            {"name": "query", "type": "text", "help": "Free text, for example: brand personality author:aaker"},
            {"name": "--author", "type": "text", "help": "Only papers by this author"},
            {"name": "--limit", "type": "int", "help": "How many results to show (usually 20)"},
        )),
        Command("serve", "service", "Open its own search page in the browser", default_flags=("--no-browser",), fields=(
            {"name": "--port", "type": "int", "help": "Port the page uses (usually 5151)"},
        )),
        Command("open", "safe", "Open a document in the program your computer uses for it", fields=(
            {"name": "id", "type": "int", "help": "The document's number, from a search result"},
            {"name": "--which", "type": "choice", "choices": ("text", "sum"), "help": "The prepared text or the summary"},
        )),
        Command("lists", "safe", "Show every list and how many papers it holds"),
        Command("list-show", "safe", "Show the papers in a list", fields=(
            {"name": "name", "type": "text", "help": "List name"},
        )),
        Command("list-export", "safe", "Export the file names of a list's papers", fields=(
            {"name": "name", "type": "text", "help": "List name"},
            {"name": "--output", "type": "file", "help": "Write them to this file instead of showing them here"},
        )),
        Command("list-delete", "destructive", "Delete a list", default_flags=("--yes",), fields=(
            {"name": "name", "type": "text", "help": "List name"},
        )),
        Command("install", "safe", "Check that everything it needs is installed and its folders exist"),
    ]),
    App("pepa-review", "Finds papers by meaning, maps them into themes, answers questions, gathers notes and checks texts for missing papers", [
        Command("config", "safe", "Show the settings it runs with (it counts your papers first, so it takes a while)"),
        Command("index", "heavy", "Build or update the index that finds papers by meaning", fields=(
            {"name": "--force", "type": "bool", "help": "Build it again from scratch"},
            APPROVE_COST,
        )),
        Command("review", "heavy", "Gather notes on what your papers say about your points", no_input=True, fields=(
            {"name": "--input", "type": "file", "help": "File of your points"},
            {"name": "--auto", "type": "bool", "help": "Pick the closest papers itself instead of asking"},
            {"name": "--list", "type": "file", "help": "A list's file, to use only its papers"},
            {"name": "--structure", "type": "choice", "choices": ("follow", "synthesise"), "help": "Follow your points, or find the sections in the papers"},
            {"name": "--read", "type": "text", "help": "What is read of each paper: brief, rundown, quotes, text"},
            {"name": "--candidates", "type": "int", "help": "Papers to consider (usually 40)"},
            {"name": "--sections", "type": "int", "help": "Number of sections when it finds them in the papers"},
            {"name": "--cite", "type": "choice", "choices": ("author-year", "author-year-title", "numbered"), "help": "How papers are cited"},
            {"name": "--output", "type": "text", "help": "File name for the notes"},
            APPROVE_COST,
        )),
        Command("ask", "heavy", "Answer one question about your papers", no_input=True, fields=(
            {"name": "--question", "type": "text", "help": "The question"},
            {"name": "--conversation", "type": "file", "help": "An earlier conversation to follow up"},
            {"name": "--list", "type": "file", "help": "Answer only from this list's papers"},
            {"name": "--papers", "type": "file", "help": "Answer from exactly these papers, one name per line"},
            {"name": "--closest", "type": "int", "help": "From the whole library, how many of the closest papers (usually 40)"},
            {"name": "--read", "type": "text", "help": "What is read of each paper: brief, rundown, quotes, text"},
            {"name": "--passages", "type": "int", "help": "Read only this many passages of each paper closest to the question"},
            {"name": "--length", "type": "text", "help": "Answer length: short, medium, long, or a number of words"},
            {"name": "--cite", "type": "choice", "choices": ("author-year", "author-year-title", "numbered"), "help": "How papers are cited"},
            {"name": "--follow-ups", "type": "choice", "choices": ("on", "off"), "help": "Suggest follow-up questions"},
            {"name": "--turns", "type": "text", "help": "Earlier turns included: a number, or all"},
            APPROVE_COST,
        )),
        Command("gaps", "heavy", "Find papers in your library that a text does not yet engage", no_input=True, fields=(
            {"name": "--input", "type": "file", "help": "Text file"},
            {"name": "--list", "type": "file", "help": "Check only against this list's papers"},
            {"name": "--per-section", "type": "int", "help": "Papers considered per section (usually 8)"},
            {"name": "--read", "type": "text", "help": "What is read of each paper: brief, rundown, quotes, text"},
            {"name": "--output", "type": "text", "help": "File name for the report"},
            APPROVE_COST,
        )),
        Command("similar", "heavy", "Find the papers closest to a text", fields=(
            {"name": "--input", "type": "file", "help": "A text file, such as a draft"},
            {"name": "--count", "type": "int", "help": "Papers shown (usually 20)"},
            APPROVE_COST,
        )),
        Command("map", "heavy", "Map all papers into themes", fields=(
            {"name": "--threads", "type": "int", "help": "How many themes to aim for (it chooses when blank)"},
            {"name": "--list", "type": "file", "help": "Map only this list's papers"},
            {"name": "--group-by", "type": "choice", "choices": ("themes", "citations", "both"), "help": "Group papers by themes, citations, or both"},
            APPROVE_COST,
        )),
        Command("place", "heavy", "Add the drawing to a saved map that has none; no model is called", fields=(
            {"name": "--map", "type": "file", "help": "The saved map"},
        )),
        Command("threadmap", "heavy", "Map one theme of a saved map in detail", fields=(
            {"name": "--map", "type": "file", "help": "The saved map"},
            {"name": "--thread", "type": "text", "help": "The theme's number, part of its name, or all"},
            APPROVE_COST,
        )),
        Command("biblio", "heavy", "Citations: look papers up on OpenAlex, or work with the citation data", fields=(
            {"name": "subcmd", "type": "choice", "choices": ("fetch", "ingest", "export", "stats", "network"), "help": "What to do"},
            {"name": "--zotero", "type": "file", "help": "When looking up: a reference export (CSL JSON, BibTeX or RIS) whose DOIs are tried first"},
            {"name": "--zotero-local", "type": "bool", "help": "When looking up: read the references from the running Zotero app instead of a file"},
            {"name": "--force", "type": "bool", "help": "When looking up: look up stored papers again"},
            {"name": "--paid-search", "type": "bool", "help": "When looking up: search OpenAlex by title, at a cost, for papers the free sources miss"},
            {"name": "--sources", "type": "text", "help": "When looking up: where to look, in order: zotero, own_doi, crossref, openalex_doi, opencitations, paid_search"},
            {"name": "--details", "type": "choice", "choices": ("zotero-openalex", "zotero", "openalex"), "help": "When looking up: where title, authors, year and journal come from"},
            {"name": "--links", "type": "choice", "choices": ("on", "off"), "help": "When looking up: fetch who cites whom from the ticked places that give it, OpenAlex and OpenCitations"},
            {"name": "--works", "type": "file", "help": "File of works to read in"},
            {"name": "--citations", "type": "file", "help": "File of who cites whom, if you have one"},
            {"name": "--graph-type", "type": "choice", "choices": ("citation", "coupling"), "help": "Kind of network"},
            {"name": "--format", "type": "choice", "choices": ("html", "graphml"), "help": "File format for the network"},
            APPROVE_COST,
        )),
        Command("explore", "terminal", "Explore your papers in a back-and-forth in its own window"),
        Command("install", "safe", "Set up its files and check what it needs is installed"),
    ], keys=("ANTHROPIC_API_KEY", "PEPA_LLM_API_KEY", "GEMINI_API_KEY", "PEPA_EMBED_API_KEY", "OPENALEX_API_KEY")),
    App("pepa-plan", "Outlines an idea paragraph by paragraph, and gives feedback on how a text builds its argument", [
        Command("config", "safe", "Show the settings it runs with"),
        Command("template", "safe", "List the outline templates", default_flags=("--list",)),
        Command("outline", "heavy", "Outline an idea paragraph by paragraph", no_input=True, fields=(
            {"name": "--input", "type": "file", "help": "File with your idea"},
            {"name": "--literature", "type": "file", "help": "File of notes from Ask"},
            {"name": "--template", "type": "file", "help": "Outline template to follow"},
            {"name": "--skeleton-id", "type": "text", "help": "Learned structure to follow"},
            {"name": "--feedback", "type": "text", "help": "What to change in the earlier outline"},
            {"name": "--no-skeleton", "type": "bool", "help": "Let the model choose the structure"},
            {"name": "--revise", "type": "file", "help": "An earlier outline to rewrite with those changes"},
            {"name": "--output", "type": "text", "help": "File name for the outline"},
            APPROVE_COST,
        )),
        Command("review", "heavy", "Feedback on how an idea or draft builds its argument", no_input=True, fields=(
            {"name": "--input", "type": "file", "help": "File with the idea or draft"},
            {"name": "--output", "type": "text", "help": "File name for the feedback"},
            APPROVE_COST,
        )),
        Command("install", "safe", "Set up its files and check what it needs is installed"),
    ], keys=("ANTHROPIC_API_KEY", "PEPA_LLM_API_KEY")),
    App("pepa-host", "A model server of your own on Google Cloud or Azure, for any worker to use", [
        Command("deploy", "heavy", "Put a model server on Google Cloud or Azure; it asks for the project, then for a yes", fields=(
            {"name": "--host", "type": "choice", "choices": ("gcloud", "azure"), "help": "Where the server runs"},
            {"name": "--server", "type": "choice", "choices": ("small", "large"), "help": "Small runs on an ordinary processor, large on a graphics card"},
        )),
        Command("list", "safe", "List the deployed servers"),
        Command("remove", "heavy", "Delete a deployed server; it asks you to type its name", fields=(
            {"name": "name", "type": "text", "help": "The server's name, as list shows it"},
        )),
        Command("install", "safe", "Check which cloud services are ready to use"),
    ]),
]


def get_app(name: str) -> App | None:
    for app in APPS:
        if app.name == name:
            return app
    return None


def get_command(app_name: str, command: str) -> Command | None:
    app = get_app(app_name)
    if not app:
        return None
    for candidate in app.commands:
        if candidate.name == command:
            return candidate
    return None
