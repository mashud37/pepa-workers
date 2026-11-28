"""Start outlines and checks of a text, and show each output's own page with its next runs.
The Ask page holds their forms, under Work on your own text.
"""
from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from werkzeug.utils import secure_filename

from web import drafting, jobs, models, word_export

bp = Blueprint("draft", __name__)
WORD_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def shown_run(run):
    """The run a page shows inline, with the address its log is read from, or None."""
    if run is None:
        return None
    return {"run": run, "log_url": url_for("console.job_log", job_id=run["id"])}


@bp.route("/draft")
def draft_home():  # lint-style: ignore MD001
    return redirect(url_for("draft.outline_page"))


@bp.route("/draft/<path:rest>")
def old_page(rest):
    return redirect(url_for("draft.outline_page"))


# ---- Outline ----

def outline_view():
    """What the outline form on the Ask page shows."""
    return {
        "asked": request.args,
        "sources": drafting.choices(drafting.IDEA_KINDS),
        "notes_groups": drafting.notes_groups(),
        "leaning_on": drafting.title_of(request.args["literature"]) if request.args.get("literature") else "",
        "structure": drafting.structure_field(request.args),
        "templates": drafting.templates(),
        "run_models": models.run_model_fields("pepa-plan", request.args, only=["quality_model"]),
        "uses": models.uses_words(["generation"]),
        "outlines": drafting.choices(["outline"]),
        "missing": models.missing_choice("pepa-plan", "generation"),
    }


@bp.route("/develop/outline")
def outline_page():
    return redirect(url_for("explore.ask_page", mode="template", kind="outline", literature=request.args.get("literature"), source=request.args.get("source")))


@bp.route("/develop/outline", methods=["POST"])
def outline_start():
    try:
        job = drafting.outline_job(request.form, request.files.get("file"))
        environment = models.start_environment("pepa-plan", request.form)
        drafting.start(job, environment, url_for("draft.read_page", key=job["key"]))
    except ValueError as error:
        flash(str(error))
        return redirect(url_for("draft.outline_page", literature=request.form.get("literature", ""), source=request.form.get("source", "")))
    return redirect(url_for("draft.read_page", key=job["key"], started="develop/outline"))


@bp.route("/develop/outline/estimate", methods=["POST"])
def outline_estimate():
    return jsonify(drafting.outline_estimate(request.form, request.files.get("file")))


# ---- Check a text ----

def check_view():
    """What the form for checking a draft on the Ask page shows."""
    return {
        "asked": request.args,
        "sources": drafting.choices(drafting.CHECK_KINDS),
        "fields": drafting.check_fields(request.args),
        "argument_models": drafting.check_model_fields("argument", request.args),
        "literature_models": drafting.check_model_fields("literature", request.args),
        "uses": models.uses_words(["generation", "embedding"]),
        "checks": drafting.earlier_checks(),
        "missing": models.missing_choice("pepa-plan", "generation"),
        "literature_missing": models.missing_step(True),
    }


@bp.route("/develop/check")
def check_page():
    return redirect(url_for("explore.ask_page", mode="template", kind="check", source=request.args.get("source")))


@bp.route("/develop/check", methods=["POST"])
def check_start():
    try:
        plan = drafting.check_plan(request.form, request.files.get("file"))
        drafting.start_check(plan, request.form, url_for("draft.read_page", key="check:" + plan["name"]))
    except ValueError as error:
        flash(str(error))
        return redirect(url_for("draft.check_page", source=request.form.get("source", "")))
    return redirect(url_for("draft.read_page", key="check:" + plan["name"], started="develop/check"))


@bp.route("/develop/check/estimate", methods=["POST"])
def check_estimate():
    return jsonify(drafting.check_estimate(request.form, request.files.get("file")))


# ---- An output's own page ----

def outline_next():
    """What an outline's page offers beside it: changing it."""
    return {
        "change_models": models.run_model_fields("pepa-plan", request.args, only=["quality_model"]),
        "change_missing": models.missing_choice("pepa-plan", "generation"),
    }


@bp.route("/develop/read")
def read_page():
    key = request.args.get("key", "")
    kind, _, name = key.partition(":")
    if kind == "check":
        view = drafting.check_view(name)
        if view is None:
            abort(404)
        for part in view["parts"]:
            part["shown"] = shown_run(part["run"])
        return render_template("develop_read.html", view=view, kind=kind, kind_label="Check", shown=None, next_runs=None)
    view = drafting.output_view(key)
    run = None
    if view is None and kind in drafting.READ_KINDS and drafting.KINDS[kind]["command"]:
        run = jobs.shown_job_writing(drafting.KINDS[kind]["app"], drafting.KINDS[kind]["command"], name)
    if view is None and run is None:
        abort(404)
    next_runs = None
    if view is not None and kind == "outline":
        next_runs = outline_next()
    return render_template("develop_read.html", view=view, kind=kind, kind_label=drafting.KINDS[kind]["label"], shown=shown_run(run), next_runs=next_runs)


@bp.route("/develop/revise", methods=["POST"])
def revise_start():
    try:
        job = drafting.revise_job(request.form)
        environment = models.start_environment("pepa-plan", request.form)
        drafting.start(job, environment, url_for("draft.read_page", key=job["key"]))
    except ValueError as error:
        flash(str(error))
        return redirect(url_for("draft.read_page", key=request.form.get("outline", "")))
    return redirect(url_for("draft.read_page", key=job["key"]))


@bp.route("/develop/revise/estimate", methods=["POST"])
def revise_estimate():
    return jsonify(drafting.revise_estimate(request.form))


@bp.route("/develop/word")
def word_download():
    key = request.args.get("key", "")
    text = drafting.reading_text(key)
    if text is None:
        abort(404)
    title = drafting.title_of(key)
    data = word_export.word_bytes(title, text)
    file_name = secure_filename(title) or "text"
    return Response(data, mimetype=WORD_TYPE, headers={"Content-Disposition": f'attachment; filename="{file_name}.docx"'})
