"""Build or refresh the embedding index (backbone shared by all workstreams)."""
import json
from functools import partial

import config
from cli import costs, items, progress, similar, ui


def _report_embed_progress(sp, i, total, label):
    """Show the paper now embedding, by name, in the terminal and the console."""
    sp._label = f"embedding [{i}/{total}] {label}"
    items.announce("start", label)


def _report_embedded(label):
    items.announce("ok", label)


def _report_status(sp, msg):
    sp._label = msg


def index_estimate(force=False):
    """What embedding the papers not yet indexed costs: papers, tokens, and dollars at list price or None when unknown."""
    from index.store import brief_text, works_to_index
    texts = [brief_text(work) for work in works_to_index(force)]
    result = similar.estimate(texts)
    result["papers"] = result.pop("pieces")
    return result


def run(force=False, only_estimate=False, approved=None):
    estimate = index_estimate(force)
    if only_estimate:
        print(json.dumps(estimate))
        return
    costs.approve_spending(estimate, approved)
    ui.header("Build / refresh index")

    embed = config.embed_config()
    provider = embed["provider"]
    model = embed["model"]
    if not provider:
        raise SystemExit(config.EMBED_MISSING)

    scan = progress.StepSpinner("scanning corpus")
    scan.start()
    from corpus.load import paper_count
    total = paper_count()
    scan.done(f"{total} papers")
    ui.info(f"embed:  {provider}/{model}")
    if force:
        ui.warn("--force: rebuilding index from scratch")
    elif config.INDEX_FILE.exists():
        existing = json.loads(config.INDEX_FILE.read_text(encoding="utf-8"))
        done = len(existing["records"])
        ui.info(f"already indexed: {done} papers; will embed {total - done} new ones")

    items.stage("Embedding the summaries")
    from index.store import works_to_index
    items.announce("total", len(works_to_index(force)))
    sp = progress.StepSpinner("indexing")
    sp.start()

    try:
        from index.store import build_index
        result = build_index(
            force=force,
            progress_cb=partial(_report_embed_progress, sp),
            status_cb=partial(_report_status, sp),
            done_cb=_report_embedded,
        )
        sp.done(f"{result['n_records']} records")
    except BaseException as e:
        sp.done("error")
        raise SystemExit(str(e)) from None

    ui.ok(f"index ready: {result['n_records']} records, {result['model_used']}")
