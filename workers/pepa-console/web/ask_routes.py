"""Serve the Ask page, its chats and notes, a paper's page and the lists.
They share the blueprint of the Search and Map pages.
"""
from flask import Response, abort, flash, jsonify, redirect, render_template, request, url_for
from werkzeug.utils import secure_filename

from web import (
    asking,
    citations,
    connections,
    documents,
    draft_routes,
    estimates,
    jobs,
    lists,
    maps,
    models,
    reviews,
    undo,
)
from web.explore_routes import back_label, bp
from web.routes import back_to

# ---- Ask ----

def missing_for(ask):
    """What the chosen kind of Ask still lacks: named papers need only a model; notes and the whole library need the review index too."""
    library = ask["about"] == "library"
    if ask["answer_as"] == "answer" and not library:
        return models.missing_choice("pepa-review", "generation")
    return models.missing_step(library)


def form_address(form):
    """The form a run that failed to start returns to, with what the user chose kept in its address."""
    kept = form.to_dict(flat=False)
    kept.pop("token", None)
    conversation = kept.pop("conversation", [""])[0]
    if conversation:
        return url_for("explore.conversation_page", file=conversation, **kept)
    return url_for("explore.ask_page", **kept)


def searched_address(endpoint, picked, kept_names):
    """The page again after a paper search from the Ask form: every choice kept, the papers found ticked, the token left out.

    Args:
        kept_names: values the page's address carries under another name, such as {"file": conversation}.
    """
    kept = {}
    for name, values in request.args.to_dict(flat=False).items():
        filled = [value for value in values if value]
        if filled and name not in ("token", "add_list", "conversation"):
            kept[name] = filled
    if picked["stems"]:
        kept.pop("pick", None)
    kept["stem"] = asking.without_repeats(kept.get("stem", []) + picked["stems"])
    kept.update(kept_names)
    return url_for(endpoint, **kept)


@bp.route("/explore/ask")
def ask_page():
    try:
        picked = asking.picked(request.args)
        ask = asking.form_view(request.args)
    except ValueError:
        abort(404)
    if picked["stems"] or "token" in request.args:
        return redirect(searched_address("explore.ask_page", picked, {}))
    view = {
        "ask": ask,
        "picked": picked,
        "missing": missing_for(ask),
        "conversations": asking.conversations(),
        "reviews": reviews.all_reviews(),
    }
    if ask["mode"] == "template" and ask["kind"] == "outline":
        view.update(draft_routes.outline_view())
    if ask["mode"] == "template" and ask["kind"] == "check":
        view.update(draft_routes.check_view())
    return render_template("ask.html", **view)


@bp.route("/explore/ask", methods=["POST"])
def ask_start():
    form = request.form
    try:
        if form.get("answer_as") == "notes":
            job = asking.notes_job(form)
            result_url = url_for("explore.review_page", file=job["name"])
        else:
            job = asking.question_job(form)
            result_url = url_for("explore.conversation_page", file=job["name"])
            waiting_url = url_for("explore.conversation_page", file=job["name"], asked=form.get("question", "").strip())
        values = estimates.approved_values(job["values"], form)
        environment = models.start_environment("pepa-review", form)
        asked = form.to_dict(flat=False)
        asked.pop("token", None)
        asked.pop("approve", None)
        jobs.start_job("pepa-review", job["command"], values, environment, {"label": job["label"], "result_url": result_url, "same_as": asked})
    except ValueError as error:
        flash(str(error))
        return redirect(form_address(form))
    if form.get("answer_as") != "notes":
        return redirect(waiting_url)
    return redirect(result_url)


@bp.route("/explore/ask/estimate", methods=["POST"])
def ask_estimate():
    form = request.form
    if not form.getlist("read"):
        return jsonify({"words": asking.READ_FIRST, "warn": False})
    try:
        environment = models.run_model_environment("pepa-review", form)
        limit = models.context_limit("pepa-review", form)
        if form.get("answer_as") == "notes":
            size = asking.notes_size(form, environment, limit)
        else:
            size = asking.question_size(form, environment, limit)
    except (ValueError, KeyError, OSError) as error:
        size = {"words": f"The size could not be worked out: {error}", "warn": True}
    return jsonify(size)


@bp.route("/explore/ask/conversation")
def conversation_page():
    name = request.args.get("file") or request.args.get("conversation", "")
    conversation = asking.conversation_view(name)
    running = jobs.shown_job_writing("pepa-review", "ask", name)
    if conversation is None and running is None:
        abort(404)
    try:
        picked = asking.picked(request.args)
    except ValueError:
        abort(404)
    if picked["stems"] or "token" in request.args:
        return redirect(searched_address("explore.conversation_page", picked, {"file": name}))
    shown = None
    answered = running is not None and running["status"] == "ok" and conversation is not None
    if running is not None and not answered:
        shown = {"run": running, "log_url": url_for("console.job_log", job_id=running["id"])}
    ask = None
    missing = ""
    if conversation is not None:
        try:
            ask = asking.form_view(request.args, {"file": conversation["file"], "works": conversation["works"]})
        except ValueError:
            abort(404)
        missing = missing_for(ask)
    return render_template("conversation.html", name=name, conversation=conversation, shown=shown, ask=ask, missing=missing, lists=lists.all_lists(), picked=picked)


@bp.route("/explore/ask/conversation/markdown")
def conversation_markdown():
    name = request.args.get("file", "")
    text = asking.conversation_markdown(name)
    if text is None:
        abort(404)
    file_name = secure_filename(name).removesuffix(".json") + ".md"
    return Response(text, mimetype="text/markdown", headers={"Content-Disposition": f'attachment; filename="{file_name}"'})


@bp.route("/explore/notes")
def review_page():
    name = request.args.get("file", "")
    review = reviews.review_view(name)
    running = jobs.shown_job_writing("pepa-review", "review", name)
    if review is None and running is None:
        abort(404)
    shown = None
    if running is not None and review is None:
        shown = {"run": running, "log_url": url_for("console.job_log", job_id=running["id"])}
    return render_template("review.html", review=review, shown=shown, lists=lists.all_lists())


# ---- Papers ----

@bp.route("/paper")
def paper_page():
    stem = request.args.get("stem", "")
    view = documents.paper_view(stem, request.args.get("tab", ""))
    if view is None:
        abort(404)
    return render_template(
        "paper.html",
        view=view,
        name=connections.named(stem),
        book_name=connections.named(view["book"]),
        related=connections.related_papers(stem),
        themes=connections.themes_of(stem),
        theme_map=maps.default_map(),
        facts=citations.paper_facts(stem),
        back=back_to(""),
        back_label=back_label(back_to("")),
        lists=lists.all_lists(),
        ask=asking.form_view(request.args, short=True),
        missing=models.missing_choice("pepa-review", "generation"),
    )


# ---- Lists ----

@bp.route("/explore/lists")
def lists_page():
    chosen = request.args.get("list", "")
    papers_in_list = None
    if chosen:
        try:
            papers_in_list = lists.list_papers(chosen)
        except ValueError:
            abort(404)
    return render_template("lists.html", lists=lists.all_lists(), chosen=chosen, list_papers=papers_in_list)


@bp.route("/lists/add", methods=["POST"])
def lists_add():
    back = back_to(url_for("explore.lists_page"))
    stems = request.form.getlist("stem") + lists.stems_of_pdfs(request.form.getlist("name"))
    target = request.form.get("new_list", "").strip() or request.form.get("list", "")
    if not stems:
        flash("Tick at least one item.")
        return redirect(back)
    try:
        already = lists.read_list(target)
    except ValueError as error:
        flash(str(error))
        return redirect(back)
    added = asking.without_repeats([stem for stem in stems if stem not in already])
    if not added:
        flash(f"Already in {target}.")
        return redirect(back)
    undo.remember_list(target, added, True)
    lists.add_to_list(target, added)
    flash(f"Added {connections.paper_count(len(added))} to {target}.", "undo")
    return redirect(back)


@bp.route("/lists/references", methods=["POST"])
def lists_references():
    stems = request.form.getlist("stem")
    if not stems:
        abort(400)
    file_name = secure_filename(request.form.get("name", "")) or "references"
    exported = citations.references_text(stems)
    return Response(
        exported["text"],
        mimetype=exported["type"],
        headers={"Content-Disposition": f'attachment; filename="{file_name}{exported["suffix"]}"'},
    )


@bp.route("/lists/remove", methods=["POST"])
def lists_remove():
    name = request.form.get("list", "")
    stems = request.form.getlist("stem")
    if not stems:
        flash("Tick at least one paper.")
        return redirect(url_for("explore.lists_page", list=name))
    try:
        lists.list_path(name)
    except ValueError as error:
        flash(str(error))
        return redirect(url_for("explore.lists_page"))
    undo.remember_list(name, stems, False)
    for stem in stems:
        lists.remove_from_list(name, stem)
    flash(f"Took {connections.paper_count(len(stems))} out of {name}.", "undo")
    return redirect(url_for("explore.lists_page", list=name))


@bp.route("/lists/delete", methods=["POST"])
def lists_delete():
    name = request.form.get("list", "")
    try:
        lists.delete_list(name)
    except ValueError as error:
        flash(str(error))
        return redirect(url_for("explore.lists_page"))
    flash(f"Deleted the list {name}.")
    return redirect(url_for("explore.lists_page"))
