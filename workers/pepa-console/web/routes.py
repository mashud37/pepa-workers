"""Serve the web console's pages and form actions. Each handler reads the registry, folders,
jobs, or key store, then renders a template, answers with JSON, or redirects.
"""
import time
from pathlib import Path

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from registry import get_app, get_command
from web import (
    batches,
    citations,
    connections,
    documents,
    estimates,
    folders,
    jobs,
    kept,
    keys,
    lists,
    mascot,
    models,
    options,
    papers,
    paths,
    undo,
)
from web.settings import SETTINGS

MISSING_NOTE = {
    "model": "Choose a model first.",
    "key": "Add the model's key first.",
    "embedding": "Choose an embedding model first.",
}
SET_ASIDE_ACTIONS = {
    "skip-prep": {"apps": ["pepa-prep"], "wanted": True, "message": "{items} will be skipped when preparing."},
    "skip-sum": {"apps": ["pepa-sum"], "wanted": True, "message": "{items} will be skipped when summarising."},
    "skip-cite": {"apps": ["pepa-review"], "wanted": True, "message": "{items} will be skipped when looking up citations."},
    "include": {"apps": ["pepa-prep", "pepa-sum", "pepa-review"], "wanted": False, "message": "Back in every stage: {items}."},
}
# The Library's stages in the order a run takes them. An estimated stage shows its cost before it runs and posts the cost
# it may spend in its "limit" field.
# A stage with "card" shows its app's run settings in the run dialog; the citation lookup has a form of its own.
# A stage with "ticked" starts ticked; the citation lookup can send titles away, so it waits to be asked.
# A stage with "again" offers, for one run, to redo the items it has already done.
PIPELINE_STEPS = [
    {"app": "pepa-prep", "command": "extract", "label": "Prepare PDFs", "needs": "", "estimated": False, "card": True, "ticked": True, "again": {"label": "Items already prepared", "redo": "Prepare them again"}},
    {"app": "pepa-sum", "command": "summarize", "label": "Summarise", "needs": "generation", "estimated": True, "limit": "limit pepa-sum", "card": True, "ticked": False, "again": {"label": "Items already summarised", "redo": "Summarise them again"}},
    {"app": "pepa-read", "command": "index", "label": "Update search index", "needs": "", "estimated": False, "card": False, "ticked": True},
    {"app": "pepa-review", "command": "index", "label": "Update review index", "needs": "embedding", "estimated": True, "limit": "limit pepa-review index", "card": False, "ticked": False, "again": {"label": "Papers already in the index", "redo": "Build the index again from scratch"}},
    {"app": "pepa-review", "command": "biblio", "label": "Look up citations", "needs": "", "estimated": True, "limit": "limit pepa-review biblio", "card": False, "ticked": False},
]

# The run that waits for batches at Anthropic or OpenAI, started when the Library opens and a batch is still open.
BATCH_WAIT_STEP = {"app": "pepa-sum", "command": "batches", "label": "Collect summaries from a batch", "values": {"--wait": "on"}}

# The stages that can work on only the papers ticked in the Library.
ONLY_APPS = [
    "pepa-prep",
    "pepa-sum",
    "pepa-review",
]

LEFT_OUT_NAMED = 10

PDF_APPS = [
    "pepa-prep",
]

TEXT_SUFFIXES = [
    ".md",
    ".txt",
    ".jsonl",
    ".tsv",
    ".csv",
    ".log",
    ".yaml",
]

SHOWN_AS_IS = [
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
]

# Any other file, such as a saved web page, may carry its own script; it runs walled off from the console.
WALLED_POLICY = "sandbox allow-scripts"

bp = Blueprint("console", __name__)


# ---- Helpers ----

def find_app(name):
    """The registered app with this name, or a 404 page."""
    app = get_app(name)
    if app is None:
        abort(404)
    return app


def copy_step(results, back_to):
    """Count one request's copies toward the browser's batch, sent one file per request;
    after the last file, flash what was added and name every file left out, then send the browser back.

    Args:
        results: a copy_into result per folder, or a string saying why nothing was copied there.
    """
    number = int(request.form.get("file_number", "1"))
    count = int(request.form.get("file_count", "1"))
    tally = {"folders": {}, "left_out": [], "more_left_out": 0, "notes": []}
    if number > 1:
        tally = session.get("copy_tally", tally)
    for result in results:
        if isinstance(result, str):
            if result not in tally["notes"]:
                tally["notes"].append(result)
            continue
        copied = tally["folders"].get(result["folder"], 0)
        tally["folders"][result["folder"]] = copied + len(result["copied"])
        for file in result["left_out"]:
            if len(tally["left_out"]) < LEFT_OUT_NAMED:
                tally["left_out"].append(f"{file['name']} ({file['why']})")
            else:
                tally["more_left_out"] += 1
    if number < count:
        session["copy_tally"] = tally
        return jsonify({"ok": True})
    session.pop("copy_tally", None)
    lines = []
    for folder, copied in tally["folders"].items():
        lines.append(f"Added {copied} of {count} file(s) to {folder}.")
    if tally["left_out"]:
        named = "; ".join(tally["left_out"])
        if tally["more_left_out"]:
            named += f"; and {tally['more_left_out']} more"
        lines.append(f"Not added: {named}.")
    flash(" ".join(lines + tally["notes"]))
    return redirect(back_to)


def folder_message(app_name, slot):
    """What was saved, and how many items sit in sub-folders the app is not reading."""
    if not paths.can_scan_subfolders(app_name, slot):
        return "Saved."
    count = folders.paper_counts(app_name, slot)
    here = folders.counted(count["here"], count["capped"])
    deeper = folders.counted(count["deeper"], count["capped"])
    items = f"{here} items"
    if count["here"] == 1:
        items = "1 item"
    if not count["deeper"]:
        return f"Saved. {items} in that folder."
    if paths.scans_subfolders(app_name, slot):
        return f"Saved. {items} there and {deeper} in sub-folders, all of them read."
    return f"Saved. {items} there and {deeper} in sub-folders, which stay unread until you turn on Scan sub-folders."


def item_count(count):
    """A count of library items in words, such as "1 item" or "17 items"."""
    if count == 1:
        return "1 item"
    return f"{count:,} items"


def back_to(default):
    """The page a form or address asks to return to, or the given page when it asks for nothing sensible."""
    wanted = request.values.get("back", "")
    if wanted.startswith("/") and not wanted.startswith("//") and "\\" not in wanted:
        return wanted
    return default


def run_panel(record, log_url):
    """The live run panel for a job or pipeline run, as HTML the page puts in place."""
    return jsonify({"panel": render_template("_run.html", run=record, log_url=log_url)})


def log_position():
    """The `after` query value as a number, or a 400 page when it is not one."""
    after = request.args.get("after", "0")
    if not after.isdigit():
        abort(400)
    return int(after)


def item_names(lines):
    """The paper name of every item a log's new lines announce, by the file name the worker reports, for the run panel."""
    names = {}
    for line in lines:
        if not line.startswith(jobs.ITEM_PREFIX):
            continue
        parts = line[len(jobs.ITEM_PREFIX):].split(" | ")
        if len(parts) > 1 and parts[0] != "total" and parts[1] not in names:
            names[parts[1]] = connections.name_of_file(parts[1])
    return names


def live_log(log, whole_run_stop=""):
    """A log as JSON, with the paper names of its items and the addresses for answering and stopping the job it is waiting on.

    Args:
        whole_run_stop: for a Library run, the address that stops the whole run, so Stop also shows between two steps.
    """
    if log is None:
        abort(404)
    extra = {
        "input_url": None,
        "cancel_url": None,
        "running": jobs.running_count(),
        "names": item_names(log["lines"]),
    }
    if log["job"] is not None:
        extra["input_url"] = url_for("console.job_input", job_id=log["job"])
        extra["cancel_url"] = url_for("console.job_cancel", job_id=log["job"])
    if whole_run_stop and log["status"] == "running":
        extra["cancel_url"] = whole_run_stop
    return jsonify(log | extra)


# ---- Icon ----

@bp.route("/favicon.svg")
def favicon():
    drawing = str(mascot.svg("pepa", 2)).replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
    return Response(drawing, mimetype="image/svg+xml")


# ---- Library ----

@bp.route("/")
def library():
    filters = papers.read_filters(request.args)
    page = request.args.get("page", "1")
    sort = request.args.get("sort", "title")
    if sort.lstrip("-") not in papers.SORT_COLUMNS:
        sort = "title"
    resume_batch_wait()
    summary = folders.pipeline_summary()
    nothing_yet = summary["item_count"] == 0 and summary["summarised"] == 0
    return render_template(
        "library.html",
        summary=summary,
        steps=pipeline_steps(),
        chain=jobs.shown_chain(),
        first_run=nothing_yet,
        missing_notes=MISSING_NOTE,
        open_step=request.args.get("run", ""),
        listing=papers.paper_rows(filters, int(page) if page.isdigit() else 1, sort),
        sort=sort,
        own_pdfs=paths.own_pdf_folder(),
        filters=filters,
        query={name: value for name, value in filters.items() if value},
        filter_words=papers.filter_words(filters),
        book_pages=papers.book_pages(),
        lists=lists.all_lists(),
    )


def resume_batch_wait():
    """Start the run that waits for the open batches, when one is still open and nothing is running."""
    if batches.waiting_stems() and jobs.running_count() == 0:
        jobs.start_chain([BATCH_WAIT_STEP])


@bp.route("/library/names")
def library_names():
    filters = papers.read_filters(request.args)
    names = [Path(item["relative"]).name for item in papers.matching_items(filters)]
    return jsonify({"names": names})


def pipeline_steps():
    """The Library's stages, each with what it still lacks before it can run and its settings."""
    steps = []
    for step in PIPELINE_STEPS:
        missing = ""
        if step["needs"]:
            missing = models.missing_choice(step["app"], step["needs"])
        settings = []
        if step["card"]:
            settings = options.card_view(step["app"], "run")
        if step["command"] == "biblio":
            settings = citations.lookup_fields()
        if step.get("again"):
            settings = [again_field(step)] + settings
        if step["needs"] == "generation":
            settings = models.run_model_fields(step["app"], {}) + settings
        steps.append({**step, "missing": missing, "settings": settings})
    return steps


def again_field(step):
    """The setting, first in a stage's Settings, that redoes for one run the items the stage has already done."""
    return {
        "variable": f"again {step['app']}",
        "label": step["again"]["label"],
        "default": "skip",
        "value": "",
        "choices": {"skip": "Skip them", "redo": step["again"]["redo"]},
    }


@bp.route("/papers")
def papers_page():  # lint-style: ignore MD001
    return redirect(url_for("console.library", **request.args) + "#papers")


@bp.route("/library/estimate", methods=["POST"])
def library_estimate():
    """What the ticked paid stages would cost, by stage, each counting the papers the stages before it add."""
    ticked = request.form.getlist("step")
    only = request.form.getlist("only")
    found = {}
    if "pepa-sum summarize" in ticked:
        sum_more = 0
        if "pepa-prep extract" in ticked:
            sum_more = folders.unprepared_count(only)
        flags = ["--more", str(sum_more)]
        if request.form.get("again pepa-sum") == "redo":
            flags.append("--force")
        environment = models.run_model_environment("pepa-sum", request.form)
        found["pepa-sum summarize"] = stage_estimate("pepa-sum", "summarize", flags, environment, only)
        found["pepa-sum summarize"]["more"] = sum_more
    if "pepa-review index" in ticked:
        flags = []
        if request.form.get("again pepa-review") == "redo":
            flags.append("--force")
        found["pepa-review index"] = stage_estimate("pepa-review", "index", flags, {}, only)
        if "no_reply" not in found["pepa-review index"]:
            found["pepa-review index"].update(estimates.index_words(found["pepa-review index"]))
    if "pepa-review biblio" in ticked:
        found["pepa-review biblio"] = citations_estimate(request.form, only)
    for estimate in found.values():
        if "no_reply" in estimate:
            return jsonify({"error": estimate["no_reply"]}), 500
    return jsonify(found)


def stage_estimate(app_name, command_name, flags, environment, only):
    """A worker's --estimate for one Library stage, on the papers and with the variables a real run of the stage gets."""
    extra = dict(environment)
    only_file = None
    if only:
        only_file = paths.only_list_for(app_name, only, f"estimate{time.monotonic_ns()}")
        extra["PEPA_ONLY_FILE"] = str(only_file)
    reply = jobs.json_reply(app_name, command_name, flags + ["--estimate"], extra)
    if only_file is not None:
        only_file.unlink(missing_ok=True)
    return reply


def citations_estimate(form, only):
    """What Look up citations would look up and cost, from the places ticked in the run dialog, or {"no_reply": why}."""
    try:
        values = citations.lookup_values(form)
    except ValueError as error:
        return {"no_reply": str(error)}
    flags = jobs.form_flags(get_command("pepa-review", "biblio"), values)
    reply = stage_estimate("pepa-review", "biblio", flags, {}, only)
    if "no_reply" in reply:
        return reply
    return reply | estimates.citation_words(reply)


@bp.route("/library/copy", methods=["POST"])
def library_copy():
    files = folders.picked_files(request.files.getlist("pdfs"))
    results = []
    for app_name in PDF_APPS:
        try:
            results.append(folders.copy_into(app_name, "sources", files, ".pdf"))
        except ValueError as error:
            results.append(str(error))
    kept.bring_back_copied([Path(each.filename or "").name for each in request.files.getlist("pdfs")])
    return copy_step(results, url_for("console.library"))


@bp.route("/library/run", methods=["POST"])
def library_run():
    ticked = request.form.getlist("step")
    only = request.form.getlist("only") or None
    chosen = [step for step in pipeline_steps() if f"{step['app']} {step['command']}" in ticked]
    if not chosen:
        return jsonify({"error": "Tick at least one step."}), 400
    steps = []
    for step in chosen:
        if step["missing"]:
            return jsonify({"error": f"{step['label']}: {MISSING_NOTE[step['missing']]}"}), 400
        try:
            step.update(step_run_values(step, request.form))
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        if step["app"] in ONLY_APPS:
            step["only"] = only
        steps.append(step)
    try:
        chain_id = jobs.start_chain(steps)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return run_panel(jobs.chain_summary(chain_id), url_for("console.chain_log", chain_id=chain_id))


def step_run_values(step, form):
    """The values and environment one Library stage runs with, from the run dialog's form, saving its settings.

    Raises:
        ValueError: a setting the stage does not accept, two models from different providers, or a citation form without a place to look.
    """
    values = {}
    environment = {}
    if step["card"]:
        options.save_choices(step["app"], form, "run")
    if step["needs"] == "generation":
        try:
            environment = models.start_environment(step["app"], form)
        except ValueError as error:
            raise ValueError(f"{step['label']}: {error}") from error
    if form.get(f"again {step['app']}") == "redo":
        values["--force"] = "on"
    if step["command"] == "summarize":
        values["--wait"] = "on"
    if step["command"] == "biblio":
        models.save_typed_keys(form)
        values = citations.lookup_values(form)
    limit = form.get(step.get("limit", ""), "").strip()
    if step["estimated"] and not limit:
        raise ValueError(f"{step['label']}: {jobs.NO_APPROVED_COST}")
    if step["estimated"]:
        try:
            values["--approve-cost"] = estimates.approve_flag(limit)
        except ValueError as error:
            raise ValueError(f"{step['label']}: the cost limit must be an amount in dollars, like 2.50.") from error
    return {"values": values, "environment": environment}


@bp.route("/citations/status")
def citations_status():
    return jsonify({"words": citations.lookup_status()})


@bp.route("/papers/set-aside", methods=["POST"])
def papers_set_aside():
    names = request.form.getlist("name")
    if request.args.get("only"):
        names = [request.args["only"]]
    action = SET_ASIDE_ACTIONS.get(request.form.get("action", ""))
    if not names or action is None:
        flash("Tick at least one item.")
    else:
        undo.remember_skips(names, action["apps"])
        for app_name in action["apps"]:
            paths.set_excluded(names, app_name, action["wanted"])
        flash(action["message"].format(items=item_count(len(names))), "undo")
    return redirect(back_to(url_for("console.library")))


@bp.route("/papers/remove-copies", methods=["POST"])
def papers_remove_copies():
    names = request.form.getlist("name")
    if not names:
        flash("Tick at least one item.")
        return redirect(back_to(url_for("console.library")))
    try:
        outcome = papers.remove_copies(names)
    except ValueError as error:
        flash(str(error))
        return redirect(back_to(url_for("console.library")))
    message = f"Removed {outcome['removed']} PDF cop{'y' if outcome['removed'] == 1 else 'ies'}."
    if outcome["kept"]:
        message += f" Kept {len(outcome['kept'])}: not prepared yet."
    flash(message)
    return redirect(back_to(url_for("console.library")))


@bp.route("/papers/remove", methods=["POST"])
def papers_remove():
    names = request.form.getlist("name")
    if request.args.get("only"):
        names = [request.args.get("only")]
    try:
        outcome = kept.remove_items(names)
    except ValueError as error:
        flash(str(error))
        return redirect(back_to(url_for("console.library")))
    undo.remember(outcome["change"])
    flash(outcome["words"], "undo")
    return redirect(back_to(url_for("console.library")))


@bp.route("/kept/rename", methods=["POST"])
def kept_rename():
    try:
        kept.rename(request.form.get("key", ""), request.form.get("name", ""))
    except ValueError as error:
        flash(str(error))
    else:
        flash("Renamed.")
    return redirect(back_to(url_for("console.library")))


@bp.route("/kept/delete", methods=["POST"])
def kept_delete():
    key = request.form.get("key", "")
    try:
        outcome = kept.delete(key)
    except ValueError as error:
        flash(str(error))
        return redirect(back_to(url_for("console.library")))
    undo.remember(outcome["change"])
    flash(outcome["words"], "undo")
    endpoint, values = kept.KINDS[key.partition(":")[0]]["after"]
    return redirect(url_for(endpoint, **values))


@bp.route("/papers/chapters")
def chapters_page():
    relative = request.args.get("file", "")
    if papers.source_path(relative) is None:
        abort(404)
    return render_template("chapters.html", book=papers.chapter_view(relative), kind_names=papers.LEAVE_OUT_KINDS)


@bp.route("/papers/chapters", methods=["POST"])
def chapters_save():
    relative = request.form.get("file", "")
    path = papers.source_path(relative)
    if path is None:
        abort(404)
    try:
        skips = request.form.getlist("skip")
        kinds = {}
        for page in skips:
            kinds[page] = request.form.get(f"kind_{page}", "")
        papers.save_marks(relative, request.form.getlist("start"), skips, kinds)
        job_id = jobs.start_job("pepa-prep", "extract", {"--file": path.name, "--force": "on"})
    except ValueError as error:
        flash(str(error))
        return redirect(url_for("console.chapters_page", file=relative))
    return redirect(url_for("console.job_page", job_id=job_id))


@bp.route("/papers/page")
def paper_page_image():
    relative = request.args.get("file", "")
    number = request.args.get("n", "")
    size = request.args.get("size", "")
    if papers.source_path(relative) is None or not number.isdigit() or size not in papers.PAGE_WIDTHS:
        abort(404)
    image = papers.page_image(relative, int(number), papers.PAGE_WIDTHS[size])
    if image is None:
        abort(404)
    return Response(image, mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


# ---- Apps ----

@bp.route("/apps")
def apps_page():  # lint-style: ignore MD001
    return render_template("apps.html")


@bp.route("/apps/<name>")
def app_page(name):
    app = find_app(name)
    latest = {}
    for command in app.commands:
        latest[command.name] = jobs.shown_job(name, command.name)
    places = folders.app_folders(name)
    return render_template(
        "app.html",
        app=app,
        latest=latest,
        key_sources=keys.sources_for(name),
        paths=folders.path_choices(places),
        places=places,
        settings=options.card_view(name),
        has_guide=name in documents.guide_names(),
    )


@bp.route("/apps/<name>/settings", methods=["POST"])
def app_settings(name):
    find_app(name)
    try:
        options.save_choices(name, request.form)
        flash("Saved. The next run uses these settings.")
    except ValueError as error:
        flash(str(error))
    return redirect(url_for("console.app_page", name=name))


@bp.route("/apps/<name>/run/<command_name>", methods=["POST"])
def app_run(name, command_name):
    find_app(name)
    try:
        job_id = jobs.start_job(name, command_name, request.form.to_dict())
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return run_panel(jobs.job_summary(job_id), url_for("console.job_log", job_id=job_id))


@bp.route("/apps/<name>/copy", methods=["POST"])
def app_copy(name):
    find_app(name)
    files = folders.picked_files(request.files.getlist("files"))
    try:
        result = folders.copy_into(name, request.form.get("slot", ""), files, "")
    except ValueError as error:
        result = str(error)
    return copy_step([result], url_for("console.app_page", name=name))


@bp.route("/apps/<name>/write", methods=["POST"])
def app_write(name):
    find_app(name)
    slot = request.form.get("slot", "")
    try:
        saved = folders.write_new_file(name, slot, request.form.get("name", ""), request.form.get("text", ""))
        flash(f"Saved {saved}.")
    except ValueError as error:
        flash(str(error))
    return redirect(back_to(url_for("console.app_page", name=name)))


@bp.route("/apps/<name>/files/<slot>/<path:relative>")
def app_file(name, slot, relative):
    find_app(name)
    path = folders.resolve_file(name, slot, relative)
    if path is None:
        abort(404)
    if path.suffix.lower() in TEXT_SUFFIXES:
        return send_file(path, mimetype="text/plain")
    response = send_file(path)
    if path.suffix.lower() not in SHOWN_AS_IS:
        response.headers["Content-Security-Policy"] = WALLED_POLICY
    return response


@bp.route("/view/<name>/<slot>/<path:relative>")
def view_page(name, slot, relative):
    app = find_app(name)
    path = folders.resolve_file(name, slot, relative)
    if path is None:
        abort(404)
    place = paths.find_place(name, slot)
    return render_template(
        "view.html",
        app=app,
        slot=slot,
        place=place,
        relative=relative,
        folder=str(Path(relative).parent) if Path(relative).parent != Path(".") else "",
        document=documents.document_view(path),
        related=documents.related_documents(path.name),
    )


@bp.route("/browse/<name>/<slot>")
def browse_page(name, slot):
    app = find_app(name)
    place = paths.find_place(name, slot)
    inside = request.args.get("in", "")
    if place is None or folders.resolve_folder(name, slot, inside) is None:
        abort(404)
    page = request.args.get("page", "1")
    wanted = request.args.get("q", "")
    listing = documents.folder_listing(paths.chosen(name, slot), inside, wanted, int(page) if page.isdigit() else 1)
    return render_template(
        "files.html",
        app=app,
        place=place,
        slot=slot,
        inside=inside,
        wanted=wanted,
        listing=listing,
        folder=str(paths.chosen(name, slot)),
    )


# ---- Jobs ----

@bp.route("/jobs")
def jobs_page():
    rows = jobs.list_jobs()
    running = [row for row in rows if row["status"] == "running"]
    return render_template("jobs.html", jobs=rows, refresh=bool(running), keep_choices=jobs.KEEP_CHOICES, keep_days=jobs.keep_days())


@bp.route("/jobs/history", methods=["POST"])
def jobs_history():
    try:
        jobs.set_keep_days(int(request.form.get("keep_days", "")))
    except ValueError as error:
        flash(str(error))
    return redirect(url_for("console.jobs_page"))


@bp.route("/runs")
def runs_list():
    return jsonify({"runs": jobs.run_rows(), "running": jobs.running_count()})


@bp.route("/runs/<kind>/<record_id>/panel")
def run_panel_html(kind, record_id):
    if kind == "job":
        record = jobs.job_summary(record_id)
        log_url = url_for("console.job_log", job_id=record_id)
    elif kind == "chain":
        record = jobs.chain_summary(record_id)
        log_url = url_for("console.chain_log", chain_id=record_id)
    else:
        abort(404)
    if record is None:
        abort(404)
    return run_panel(record, log_url)


@bp.route("/undo", methods=["POST"])
def undo_last():
    try:
        flash(undo.undo())
    except ValueError as error:
        flash(str(error))
    return redirect(back_to(url_for("console.library")))


@bp.route("/jobs/<job_id>")
def job_page(job_id):
    job = jobs.job_summary(job_id)
    if job is None:
        abort(404)
    return render_template("job.html", job=job)


@bp.route("/jobs/<job_id>/log")
def job_log(job_id):
    return live_log(jobs.job_log(job_id, log_position()))


@bp.route("/jobs/<job_id>/input", methods=["POST"])
def job_input(job_id):
    try:
        jobs.send_input(job_id, request.form.get("text", ""))
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"ok": True})


@bp.route("/jobs/<job_id>/cancel", methods=["POST"])
def job_cancel(job_id):
    jobs.cancel_job(job_id)
    return jsonify({"ok": True})


@bp.route("/jobs/<job_id>/dismiss", methods=["POST"])
def job_dismiss(job_id):
    jobs.dismiss("job", job_id)
    return jsonify({"ok": True})


@bp.route("/chains/<chain_id>/dismiss", methods=["POST"])
def chain_dismiss(chain_id):
    jobs.dismiss("chain", chain_id)
    return jsonify({"ok": True})


@bp.route("/chains/<chain_id>/continue", methods=["POST"])
def chain_continue(chain_id):
    try:
        jobs.continue_chain(chain_id, request.form.get("approve") == "yes")
    except ValueError as error:
        return jsonify({"error": str(error)}), 400
    return run_panel(jobs.chain_summary(chain_id), url_for("console.chain_log", chain_id=chain_id))


@bp.route("/chains/<chain_id>/log")
def chain_log(chain_id):
    return live_log(jobs.chain_log(chain_id, log_position()), url_for("console.chain_cancel", chain_id=chain_id))


@bp.route("/chains/<chain_id>/cancel", methods=["POST"])
def chain_cancel(chain_id):
    jobs.cancel_chain(chain_id)
    return jsonify({"ok": True})


# ---- Guide ----

@bp.route("/guide")
def guide_start():
    return redirect(url_for("console.guide_page", name="index"))


@bp.route("/guide/<name>")
def guide_page(name):
    page = documents.guide_page(name.removesuffix(".md"))
    if page is None:
        abort(404)
    return render_template("guide.html", page=page, guides=documents.guide_list())


# ---- Folders ----

@bp.route("/folders")
def folders_page():
    return render_template(
        "folders.html",
        apps=folders.folder_pages(),
        project=str(paths.project_folder()),
        settings_folder=str(SETTINGS["keys_file"].parent),
    )


@bp.route("/folders/set", methods=["POST"])
def folders_set():
    app_name = request.form.get("app", "")
    slot = request.form.get("slot", "")
    try:
        if slot == "project":
            paths.set_project(request.form.get("path", ""))
            flash("Saved. Every app now keeps its own files in this folder.")
        else:
            paths.set_place(app_name, slot, request.form.get("path", ""))
            flash(folder_message(app_name, slot))
    except ValueError as error:
        flash(str(error))
    return redirect(url_for("console.folders_page"))


@bp.route("/folders/subfolders", methods=["POST"])
def folders_subfolders():
    app_name = request.form.get("app", "")
    slot = request.form.get("slot", "")
    try:
        paths.set_subfolders(app_name, slot, request.form.get("wanted") == "on")
        flash(folder_message(app_name, slot))
    except ValueError as error:
        flash(str(error))
    return redirect(url_for("console.folders_page"))


@bp.route("/folders/open", methods=["POST"])
def folders_open():
    try:
        paths.open_in_file_manager(request.form.get("path", ""))
    except ValueError as error:
        flash(str(error))
    return redirect(back_to(url_for("console.folders_page")))


@bp.route("/folders/browse")
def folders_browse():
    return jsonify(paths.browse(request.args.get("path", "")))


# ---- Models ----

@bp.route("/models")
def models_page():
    return render_template("models.html", page=models.page_view(), store=keys.page_view())


@bp.route("/models/save", methods=["POST"])
def models_save():
    choices = []
    for field_name, value in request.form.items():
        parts = field_name.split("|")
        if len(parts) == 3 and parts[0] == "assign":
            choices.append({"app": parts[1], "variable": parts[2], "key": value})
    try:
        if choices:
            keys.save_assignments(choices)
        models.save_choices(request.form)
        saved = models.save_typed_keys(request.form)
        message = "Saved. The next run of each worker uses this choice."
        if saved:
            message += " The key is stored on this computer."
        flash(message)
    except ValueError as error:
        flash(str(error))
    return redirect(url_for("console.models_page"))


@bp.route("/models/list", methods=["POST"])
def models_list():
    try:
        names = models.list_models(request.form.get("app", ""), request.form.get("route", ""), request.form.get("base_url", "").strip(), request.form.get("key", "").strip())
    except ValueError as error:
        return jsonify({"error": str(error)})
    if not names:
        return jsonify({"error": "No models are listed for this choice. On this computer, download one first, for example with ollama pull."})
    return jsonify({"models": names})


# ---- References ----

@bp.route("/references")
def references_page():
    return render_template(
        "references.html",
        export=citations.export_file(),
        formats=citations.REFERENCE_FORMATS,
        export_format=citations.export_format(),
        zotero=citations.zotero_status(),
        checking=request.args.get("check") == "1",
    )


@bp.route("/references", methods=["POST"])
def references_save():
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        flash("Choose an export file first.")
        return redirect(url_for("console.references_page"))
    try:
        citations.save_export(upload)
        flash(f"Kept {upload.filename}. The next lookup reads its DOIs.")
    except ValueError as error:
        flash(str(error))
    return redirect(url_for("console.references_page"))


@bp.route("/references/format", methods=["POST"])
def references_format():
    try:
        citations.set_export_format(request.form.get("format", ""))
        flash("Saved. Export references now writes this format.")
    except ValueError as error:
        flash(str(error))
    return redirect(url_for("console.references_page"))


# ---- Keys ----

@bp.route("/keys")
def keys_page():
    return redirect(url_for("console.models_page") + "#keys")


@bp.route("/keys/add", methods=["POST"])
def keys_add():
    form = request.form
    try:
        keys.add_key(form.get("name", ""), form.get("variable", ""), form.get("value", ""), form.get("everywhere") == "on")
        flash("Key saved.")
    except ValueError as error:
        flash(str(error))
    return redirect(url_for("console.models_page") + "#keys")


@bp.route("/keys/delete", methods=["POST"])
def keys_delete():
    keys.delete_key(request.form.get("name", ""))
    flash("Key deleted.")
    return redirect(url_for("console.models_page") + "#keys")


