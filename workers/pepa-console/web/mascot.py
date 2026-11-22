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
        "Mark chapters splits a book where you say.",
        "Look up citations finds each paper's DOI for free: in the paper, in Zotero, or on Crossref.",
    ],
    "apps": [
        "Every worker works on its own. Open one to see all it can do.",
        "Each worker's page has a Settings card for how it runs.",
    ],
    "explore": [
        "Advanced search looks in one part of the briefs, such as their methods.",
        "Plain words search the whole text too.",
    ],
    "explore/map": [
        "A map sorts your papers into themes. Open a theme for its papers and its neighbours.",
        "A theme of six or more papers can be mapped in detail.",
        "Map a list to see how just its papers fall into themes.",
    ],
    "explore/ask": [
        "Follow-up questions keep the same papers.",
        "Ask about a list and I answer only from its papers.",
        "Every conversation is kept here to reopen.",
    ],
    "explore/document": [
        "Give me any text of yours and I find the papers closest to it.",
        "Every find is kept, so you can reopen it later.",
    ],
    "explore/reviews": [
        "Follow my points keeps your order. Otherwise I find the threads in the papers.",
        "The papers the notes drew on are listed beside them.",
        "Export references gives a file Zotero can import.",
        "Notes are for thinking with. Copy what helps, or take them to Word.",
    ],
    "explore/citations": [
        "Looking papers up by DOI and on Crossref is free. Run it from the Library.",
        "Connect Zotero in Settings and I read your DOIs straight from it.",
        "Each paper page shows how it was found.",
    ],
    "explore/lists": [
        "Map a list, ask about it or gather notes on it from its page.",
        "Export references gives a file for your reference manager.",
    ],
    "draft": [
        "Ideas is for trying things out. Nothing here has to be right the first time.",
        "An outline can lean on notes from Explore.",
    ],
    "draft/outline": [
        "Describe the idea loosely. The outline shows the argument it could make.",
        "An outline can lean on notes from Explore.",
        "Open an outline to revise it, or to sketch it in prose.",
    ],
    "draft/draft": [
        "A sketch needs an outline and some notes from Explore.",
        "A sketch is for seeing how an idea reads. Pull it apart freely.",
    ],
    "draft/feedback": [
        "Feedback reads how your argument builds, part by part.",
        "Give me an outline, a sketch or any text of your own.",
    ],
    "draft/gaps": [
        "Check against a list or a theme to keep to one debate.",
        "The papers a check names can go straight into a list.",
    ],
    "draft/read": [
        "Made from shows what this came from. Next is what it can become.",
        "Every output is kept, so you can come back to it.",
        "Copy one part, or take the whole text to Word.",
    ],
    "draft/structures": [
        "Each bar is how much of a paper that move usually takes.",
        "Open a part to see how its paragraphs usually run.",
        "A structure shows how your field tends to argue. An outline can lean on one.",
    ],
    "paper": [
        "The cards beside the paper show its themes, related papers and citations.",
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
        "One choice here writes for every worker. Choose per worker only when one should differ.",
        "A model on this computer needs no key and keeps every item on this computer.",
        "Show models asks the server which models it has.",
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
