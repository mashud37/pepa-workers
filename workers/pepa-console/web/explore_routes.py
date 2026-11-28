"""Serve the Search and Map pages, and the helpers the Ask pages share.
Each run shows its cost first, runs as a job, and is kept.
"""
from pathlib import Path

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for

from web import (
    connections,
    estimates,
    explore,
    folders,
    jobs,
    lists,
    maps,
    models,
    options,
)

bp = Blueprint("explore", __name__)
# Each page's name, by the part of its address after /explore/; /explore itself is Search.
TAB_NAMES = {
    "map": "Map",
    "ask": "Ask",
    "notes": "Ask",
    "lists": "Lists",
}
SEARCH_MODES = {
    "words": {"label": "Words", "detail": "Finds papers that contain the words you type, anywhere in their full text. Best for a name, a term or a phrase.", "covers": "Looks in every prepared paper."},
    "meaning": {"label": "Meaning", "detail": "Finds papers about what you describe, even when they use other words. Best for a topic or a question.", "covers": "Looks in summarised papers only."},
    "document": {"label": "A whole document", "detail": "Finds the papers closest to a text of yours, such as a draft or an abstract. Best for seeing what your library holds on it.", "covers": "Looks in summarised papers only."},
}
SIMILAR_COVERS = "Summarised papers only, found by meaning: the papers closest to the briefs of the papers you ticked."
NO_BRIEFS = "None of these papers is summarised yet, so there is no brief to compare."
USUAL_COUNT = 20
FEWEST_SHOWN = 5
MOST_SHOWN = 200
FEWEST_THEMES = 2
MOST_THEMES = 60
THEMES_HINT = "Leave it blank and it chooses: between {fewest} and {most} themes for the whole library (set in Settings), 2 to 12 for a list"
CITATIONS_NEEDED = "Needs citations looked up (Library, Look up citations)"


# ---- Helpers ----

def shown_run(command_name):
    """The newest run of a pepa-review command its page still shows, with the address of its log, or None."""
    job = jobs.shown_job("pepa-review", command_name)
    if job is None:
        return None
    return {"run": job, "log_url": url_for("console.job_log", job_id=job["id"])}


def back_label(back):
    """The name of the Search, Map or Ask page a paper page was opened from, or "" when it was opened from elsewhere."""
    if not back.startswith("/explore"):
        return ""
    parts = back.split("?")[0].split("/")
    if len(parts) < 3:
        return "Search"
    return TAB_NAMES.get(parts[2], "Search")


def wanted_list():
    """The literature list a page or form asks for, checked, or "" for the whole library."""
    name = request.values.get("list", "")
    if not name:
        return ""
    try:
        lists.list_path(name)
    except ValueError:
        abort(404)
    return name


# ---- Search ----

def embedding_missing():
    """What a search by meaning still lacks: "index", "embedding" or "key", or "" when it can run."""
    if not folders.index_built(folders.REVIEW_INDEX):
        return "index"
    return models.missing_choice("pepa-review", "embedding")


def wanted_count():
    """How many papers a search by meaning shows: the form's number, kept between FEWEST_SHOWN and MOST_SHOWN, else the usual."""
    asked = request.values.get("count", "").strip()
    if not asked.isdigit():
        return USUAL_COUNT
    return min(MOST_SHOWN, max(FEWEST_SHOWN, int(asked)))


def checked_within():
    """The list a search looks in, by name, or "" for the whole library; a list that does not exist is a page not found."""
    name = request.values.get("within", "")
    if not name:
        return ""
    try:
        exists = lists.list_path(name).is_file()
    except ValueError:
        exists = False
    if not exists:
        abort(404)
    return name


def words_view():
    """What Search shows for a search by words: the form's boxes and one page of pepa-read's results."""
    wanted = explore.wanted_search(request.args)
    asked = {name: text for name, text in wanted.items() if text}
    view = {
        "q": wanted["q"],
        "wanted": wanted,
        "asked": asked,
        "advanced": any(name not in ("q", "within") for name in asked),
        "fields": explore.SEARCH_FIELDS,
        "indexed": folders.index_built(folders.SEARCH_INDEX),
        "found": None,
    }
    if not asked or not view["indexed"]:
        return view
    page = request.args.get("page", "1")
    found = explore.search(wanted, int(page) if page.isdigit() else 1)
    if found["failed"]:
        view["found"] = {"no_reply": found["why"] + " Plain words work best."}
        return view
    heading = connections.paper_count(found["total"]) + " found"
    if found["pages"] > 1:
        heading += f", page {found['page']} of {found['pages']}"
    view["found"] = {"papers": found["results"], "heading": heading, "page": found["page"], "pages": found["pages"]}
    return view


def asked_on_console_page():
    """True when the user opened this page from the console or typed its address, not when another site or a
    picture inside a page asked for it; a browser that does not say counts as the user."""
    site = request.headers.get("Sec-Fetch-Site", "none")
    kind = request.headers.get("Sec-Fetch-Dest", "document")
    if site == "none":
        return kind == "document"
    return site == "same-origin" and kind in ["document", "empty"]


def meaning_view(count):
    """What Search shows for a search by meaning: the papers whose briefs come closest to the words asked.
    The search embeds the words on a paid key, so it runs only when asked on a console page."""
    q = request.args.get("q", "").strip()
    view = {"q": q, "missing": embedding_missing(), "found": None}
    if not q or view["missing"] or not asked_on_console_page():
        return view
    found = explore.closest_papers(explore.search_file(q, q), count, [], request.args.get("within", ""))
    if "papers" in found:
        found["heading"] = f"The {connections.paper_count(len(found['papers']))} closest in meaning to: {q}"
    view["found"] = found
    return view


def similar_view(count):
    """What Search shows for Find similar: the papers closest to the ticked papers' briefs, the ticked papers left out."""
    stems = request.args.getlist("stem")
    names = [connections.named(stem)["name"] for stem in stems]
    view = {"q": "", "stems": stems, "like": names, "missing": embedding_missing(), "found": None}
    if not stems or view["missing"] or not asked_on_console_page():
        return view
    briefs = explore.briefs_text(stems)
    if not briefs["stems"]:
        view["found"] = {"no_reply": NO_BRIEFS}
        return view
    path = explore.search_file("Papers like " + names[0], briefs["text"])
    found = explore.closest_papers(path, count, stems + briefs["stems"], request.args.get("within", ""))
    if "papers" in found:
        found["heading"] = connections.paper_count(len(found["papers"])) + " like these"
    view["found"] = found
    return view


def document_view():
    """What Search shows for a whole document: a kept find, a saved text with its cost, or the paste form and earlier finds."""
    view = {"q": request.args.get("q", ""), "missing": embedding_missing(), "found": None, "text": "", "estimate": None, "earlier": []}
    if request.args.get("find"):
        kept = explore.kept_find(request.args["find"])
        if kept is None:
            abort(404)
        kept["heading"] = f"Papers closest to {kept['input']}, found {kept['when']}"
        view["found"] = kept
        return view
    path = explore.saved_text(request.args.get("text", ""))
    if path is not None and not view["missing"]:
        view["text"] = path.name
        view["estimate"] = explore.document_estimate(path)
        return view
    view["earlier"] = explore.earlier_finds()
    return view


@bp.route("/explore")
def explore_page():
    by = request.args.get("by", "words")
    if by not in SEARCH_MODES and by != "similar":
        by = "words"
    count = wanted_count()
    view = {
        "by": by,
        "modes": SEARCH_MODES,
        "missing": "",
        "lists": lists.all_lists(),
        "within": checked_within(),
        "count_field": {"variable": "count", "label": "Papers shown", "default": USUAL_COUNT, "value": count, "low": FEWEST_SHOWN, "high": MOST_SHOWN, "unit": "papers"},
    }
    if by == "similar":
        view["similar_covers"] = SIMILAR_COVERS
    if by == "words":
        view.update(words_view())
    elif by == "meaning":
        view.update(meaning_view(count))
    elif by == "similar":
        view.update(similar_view(count))
    else:
        view.update(document_view())
    return render_template("explore.html", **view)


def find_papers_for(path, approve=""):
    """Find the papers closest to a saved text and show them; on a failure, show the text's cost page with the reason.

    Args:
        approve: the value of --approve-cost the search runs with, or "" to let pepa-review decide.
    """
    within = checked_within()
    if approve:
        found = explore.closest_papers(path, wanted_count(), [], within, approve)
    else:
        found = explore.closest_papers(path, wanted_count(), [], within)
    if "no_reply" in found:
        flash(found["no_reply"])
        return redirect(url_for("explore.explore_page", by="document", text=path.name, count=wanted_count(), within=within))
    return redirect(url_for("explore.explore_page", by="document", find=found["saved"]))


@bp.route("/explore/text", methods=["POST"])
def text_save():
    try:
        name = explore.save_text(request.files.get("file"), request.form.get("pasted", ""))
    except ValueError as error:
        flash(str(error))
        return redirect(url_for("explore.explore_page", by="document"))
    path = explore.saved_text(name)
    if explore.asks_first(explore.document_estimate(path)):
        return redirect(url_for("explore.explore_page", by="document", text=name, count=wanted_count(), within=checked_within()))
    return find_papers_for(path)


@bp.route("/explore/find", methods=["POST"])
def text_find():
    path = explore.saved_text(request.form.get("text", ""))
    if path is None:
        abort(404)
    back = url_for("explore.explore_page", by="document", text=path.name, count=wanted_count(), within=checked_within())
    try:
        approve = estimates.approve_flag(request.form.get("approve", ""))
    except ValueError as error:
        flash(str(error))
        return redirect(back)
    if not approve:
        flash("Finding papers: " + jobs.NO_APPROVED_COST)
        return redirect(back)
    return find_papers_for(path, approve)


# ---- Map ----

def map_fields(asked):
    """The Make a map form's own fields, set to what was asked, else their usual values."""
    papers = {"": "The whole library"}
    for each in lists.all_lists():
        papers[each["name"]] = f"{each['name']} ({connections.paper_count(each['count'])})"
    group_hint = ""
    if not maps.has_citation_links():
        group_hint = CITATIONS_NEEDED
    settings = options.environment_for("pepa-review")
    themes_hint = THEMES_HINT.format(fewest=settings.get("PEPAREVIEW_MAP_MIN_THEMES", "6"), most=settings.get("PEPAREVIEW_MAP_MAX_THEMES", "40"))
    return [
        {"variable": "list", "label": "Papers", "choices": papers, "default": "", "value": asked.get("list", "")},
        {"variable": "group_by", "label": "Group papers by", "choices": maps.GROUP_CHOICES, "default": "themes", "value": asked.get("group_by", ""), "hint": group_hint},
        {"variable": "threads", "label": "How many themes", "default": "", "value": asked.get("threads", ""), "low": FEWEST_THEMES, "high": MOST_THEMES, "hint": themes_hint},
    ]


def map_request(form):
    """The values a map run takes from its form, and what it maps in words.

    Raises:
        ValueError: an unknown list or grouping, or a theme count that is not a whole number.
    """
    values = {}
    covers = "the whole library"
    list_name = form.get("list", "")
    if list_name:
        path = lists.list_path(list_name)
        if not path.is_file():
            raise ValueError(f"There is no list called {list_name}.")
        values["--list"] = str(path)
        covers = list_name
    group_by = form.get("group_by", "themes")
    if group_by not in maps.GROUP_CHOICES:
        raise ValueError("Choose what to group the papers by.")
    values["--group-by"] = group_by
    threads = form.get("threads", "").strip()
    if threads and not threads.isdigit():
        raise ValueError("How many themes must be a whole number, or blank.")
    if threads:
        values["--threads"] = threads
    return {"values": values, "covers": covers}


def estimate_reply(command_name, values, form):
    """The cost line's JSON for one run of a pepa-review map command: its words, and whether they warn."""
    flags = []
    for flag, value in values.items():
        flags = flags + [flag, value]
    try:
        estimate = estimates.estimate("pepa-review", command_name, flags, models.run_model_environment("pepa-review", form))
    except ValueError as error:
        return jsonify({"words": str(error), "warn": True})
    if "no_reply" in estimate:
        return jsonify({"words": estimate["no_reply"], "warn": True})
    words = f"{connections.paper_count(estimate.get('papers', 0))}, one model call for each theme found. {estimate['words']}"
    return jsonify({"words": words, "warn": False, "dollars": estimate["dollars"]})


@bp.route("/explore/map")
def map_page():
    every_map = maps.all_maps()
    chosen = request.args.get("map") or maps.default_map()
    field_map = maps.load_map(chosen) if chosen else None
    if chosen and field_map is None:
        abort(404)
    grouping = ""
    if field_map:
        grouping = maps.GROUPING_WORDS.get(field_map.get("group_by", "themes"), "")
    return render_template(
        "map.html",
        maps=every_map,
        field_map=field_map,
        grouping=grouping,
        cards=maps.theme_cards(field_map) if field_map else [],
        drawing=maps.drawing(field_map) if field_map else None,
        outliers=maps.named_papers(field_map.get("outliers", [])) if field_map else [],
        parent=maps.parent_map(field_map) if field_map else "",
        lists=lists.all_lists(),
        shown=shown_run("map"),
        missing=models.missing_step(False),
        uses=models.uses_words(["generation"]),
        map_fields=map_fields(request.args),
        run_models=models.run_model_fields("pepa-review", request.args),
    )


@bp.route("/explore/map/default", methods=["POST"])
def map_default():
    name = request.form.get("map", "")
    wanted = request.form.get("wanted") == "yes"
    try:
        maps.set_default_map(name, wanted)
    except ValueError as error:
        flash(str(error))
        return redirect(url_for("explore.map_page"))
    if wanted:
        flash("This map now opens first, on the Map page and wherever a theme is chosen.")
    else:
        flash("No default map: the newest map of everything opens first.")
    return redirect(url_for("explore.map_page", map=Path(name).name))


@bp.route("/explore/map/place", methods=["POST"])
def map_place():
    field_map = maps.load_map(request.form.get("map", ""))
    if field_map is None:
        abort(404)
    page = url_for("explore.map_page", map=field_map["file"])
    try:
        jobs.start_job("pepa-review", "place", {"--map": field_map["file"]}, None, {"label": "Draw the map: " + field_map["title"], "result_url": page})
    except ValueError as error:
        flash(str(error))
    return redirect(page)


@bp.route("/explore/map/estimate", methods=["POST"])
def map_estimate():
    try:
        asked = map_request(request.form)
    except ValueError as error:
        return jsonify({"words": str(error), "warn": True})
    return estimate_reply("map", asked["values"], request.form)


@bp.route("/explore/map", methods=["POST"])
def map_make():
    try:
        asked = map_request(request.form)
        values = estimates.approved_values(asked["values"], request.form)
        environment = models.start_environment("pepa-review", request.form)
        about = {"label": "Map: " + asked["covers"], "result_url": url_for("explore.map_page")}
        jobs.start_job("pepa-review", "map", values, environment, about)
    except ValueError as error:
        flash(str(error))
    return redirect(url_for("explore.map_page"))


# ---- A theme ----

def find_theme(values):
    """The map and theme a theme page's address or form names, or None when there is no such theme."""
    field_map = maps.load_map(values.get("map", ""))
    theme_id = values.get("theme", "")
    if field_map is None or not theme_id.isdigit():
        return None
    theme = maps.theme_view(field_map, int(theme_id))
    if theme is None:
        return None
    return {"map": field_map, "theme": theme}


def theme_or_404():
    """The map and theme a theme page's address names, or a 404 page."""
    found = find_theme(request.values)
    if found is None:
        abort(404)
    return found


@bp.route("/explore/map/theme")
def theme_page():
    found = theme_or_404()
    return render_template(
        "theme.html",
        field_map=found["map"],
        theme=found["theme"],
        lists=lists.all_lists(),
        shown=shown_run("threadmap"),
        missing=models.missing_step(False),
        uses=models.uses_words(["generation"]),
        run_models=models.run_model_fields("pepa-review", request.args),
    )


@bp.route("/explore/map/theme/estimate", methods=["POST"])
def theme_estimate():
    found = find_theme(request.form)
    if found is None:
        return jsonify({"words": "This theme is not on the map any more.", "warn": True})
    values = {"--map": found["map"]["file"], "--thread": str(found["theme"]["id"])}
    return estimate_reply("threadmap", values, request.form)


@bp.route("/explore/map/theme", methods=["POST"])
def theme_detail_make():
    found = theme_or_404()
    theme = found["theme"]
    values = {"--map": found["map"]["file"], "--thread": str(theme["id"])}
    page = url_for("explore.theme_page", map=found["map"]["file"], theme=theme["id"])
    try:
        values = estimates.approved_values(values, request.form)
        environment = models.start_environment("pepa-review", request.form)
        jobs.start_job("pepa-review", "threadmap", values, environment, {"label": "Map a theme: " + theme["name"], "result_url": page})
    except ValueError as error:
        flash(str(error))
    return redirect(page)
