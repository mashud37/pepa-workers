"""Draw the pepa and kopi mascots as pixel-art SVG from character grids, and hold pepa's tips.
Every page shows pepa in its corner, where it gives these tips.
"""
from markupsafe import Markup

PEPA = [
    "..oooooooo......",
    "..owwwwwwoo.....",
    "..owbbbbwofo....",
    "..owwwwwwoffo...",
    "..owwwwwwooooo..",
    "..owwwwwwwwwso..",
    "..owbbbbbbwwso..",
    "..owwwwwwwwwso..",
    "..owwEwwwwEwso..",
    "..owwewwwwewso..",
    "..owpwwwwwwpso..",
    "..owwwwoowwwso..",
    "..owwwwwwwwwso..",
    "..oooooooooooo..",
    "....o......o....",
    "...oo......oo...",
]

KOPI = [
    ".....gggggggg...",
    ".....gvvvvvvgg..",
    ".....gvllllvghg.",
    ".oooooooooovggg.",
    ".owwwwwwwsovvvg.",
    ".owrrrrwwsollvg.",
    ".owwwwwwwsovvvg.",
    ".owbbbbbwsollvg.",
    ".owwEwwEwsovvvg.",
    ".owwewwewsovvvg.",
    ".owpwwwwpsogggg.",
    ".owwwoowwso.....",
    ".owwwwwwwso.....",
    ".oooooooooo.....",
    "...o....o.......",
    "..oo....oo......",
]

COLOURS = {
    "o": "#1f1f1f",
    "w": "#ffffff",
    "s": "#e3eaf5",
    "f": "#c9d6ea",
    "b": "#0b57d0",
    "r": "#d93025",
    "p": "#f6b8b3",
    "e": "#1f1f1f",
    "E": "#1f1f1f",
    "g": "#80868b",
    "v": "#f8f9fa",
    "l": "#bdc1c6",
    "h": "#dadce0",
}

PARTS = {
    "b": "ink",
    "r": "ink",
    "e": "eye",
    "E": "eye",
    "g": "twin",
    "v": "twin",
    "l": "twin",
    "h": "twin",
}

MASCOTS = {
    "pepa": PEPA,
    "kopi": KOPI,
}

# What pepa says when clicked, by the first part of the page's address.
TIPS = {
    "": [
        "Press Process items and I read everything new. Items already done are skipped.",
        "Each number opens what is behind it.",
        "Copy PDFs in, or link a folder you already keep them in.",
        "Tick items to process only those, or to skip them in a stage.",
        "Process items can run just one of your lists.",
        "The filters above the list combine. Clear filters brings everything back.",
        "Click a year bar to see only those years, or type a range under it.",
        "Look up citations asks only the places you tick, in your order. Zotero first keeps it on this computer.",
        "Click a column's name to sort by it, Cited by included.",
    ],
    "apps": [
        "Every worker works on its own. Open one to see all it can do.",
        "Each worker's page has a Settings card for how it runs.",
    ],
    "explore": [
        "Search by words looks in every prepared paper. By meaning finds papers on the same idea in other words.",
        "Paste a whole text of yours and I find the papers closest to it.",
        "Tick results to ask about them, add them to a list, or find more like them.",
        "Shift-click ticks every paper between two ticks.",
    ],
    "explore/map": [
        "A map sorts your papers into themes. Open a theme for its papers and its neighbours.",
        "Group by citations to see who cites whom in your library.",
        "Map a list to see how just its papers fall into themes.",
    ],
    "explore/ask": [
        "Tick what I read of each paper: the brief, the rundown, the quotes or the whole text.",
        "Name the papers and I read every one of them. Only the whole library is searched.",
        "Chat with one paper or a few: type part of a name and press Add.",
        "Ask the literature takes the whole library, one list, or one theme from a map.",
        "Work on your own text gives notes on your points, an outline, or a check of a draft.",
        "Every chat is kept here to reopen and go on, with another model if you like.",
    ],
    "explore/notes": [
        "The papers the notes drew on are listed with them.",
        "Make an outline from this lets an outline lean on these notes.",
    ],
    "explore/lists": [
        "Map a list, ask about it or get notes on it from its page.",
        "Export references gives a file for your reference manager.",
    ],
    "develop": [
        "This is for trying things out. Nothing here has to be right the first time.",
    ],
    "develop/outline": [
        "Describe the idea loosely. The outline shows the argument it could make.",
        "An outline can lean on an earlier answer or notes.",
        "Open an outline to change it; the new outline is kept beside the first.",
    ],
    "develop/check": [
        "Check the argument, the papers your text misses, or both, in one report.",
        "Check against a list to keep to one debate.",
    ],
    "develop/read": [
        "Made from shows what this came from.",
        "Every output is kept, so you can come back to it.",
        "Copy one part, or take the whole text to Word.",
    ],
    "paper": [
        "Ask about this paper right here. I read the parts you tick.",
        "Add this paper to a list to explore it with others.",
    ],
    "jobs": [
        "Every run keeps its log here, finished or not.",
    ],
    "folders": [
        "Link the folder your reference manager uses. I only read from it.",
        "Each worker's own folders are made the first time it runs.",
    ],
    "models": [
        "Tick the models to offer here. Every form then lets you pick one of them.",
        "A model on this computer needs no key and keeps every item on this computer.",
        "Show models asks the provider which models your key can use.",
        "Keys are kept on this computer, outside your project folder.",
    ],
    "references": [
        "Connect Zotero and I read your DOIs straight from it, never changing anything.",
        "No Zotero? An export file works too.",
    ],
    "guide": [
        "Each worker has its own page in the guide.",
    ],
}
GREETING = "Hello! Click me for a tip."


def pixel(column, row, colour):
    """One square of the drawing; its column lets the stylesheet stagger an animation."""
    return f'<rect x="{column}" y="{row}" width="1" height="1" fill="{colour}" style="--i:{column}"/>'


def svg(name, scale):
    """The named mascot as inline SVG, with each part grouped so the stylesheet can animate it.

    An upper eye pixel ("E") also gets a white lid on top, which the blink animation shows.

    Args:
        scale: screen pixels per drawing pixel.
    """
    grid = MASCOTS[name]
    groups = {"twin": [], "body": [], "ink": [], "eye": [], "lid": []}
    for row, line in enumerate(grid):
        for column, character in enumerate(line):
            if character == ".":
                continue
            part = PARTS.get(character, "body")
            groups[part].append(pixel(column, row, COLOURS[character]))
            if part == "eye":
                groups["body"].append(pixel(column, row, COLOURS["w"]))
            if character == "E":
                groups["lid"].append(pixel(column, row, COLOURS["w"]))

    drawing = []
    for part, rects in groups.items():
        drawing.append(f'<g class="{part}">{"".join(rects)}</g>')
    cells = len(grid)
    size = cells * scale
    opening = f'<svg class="mascot mascot-{name}" viewBox="0 0 {cells} {cells}" width="{size}" height="{size}" shape-rendering="crispEdges" role="img" aria-label="{name}">'
    return Markup(opening + '<g class="figure">' + "".join(drawing) + "</g></svg>")
