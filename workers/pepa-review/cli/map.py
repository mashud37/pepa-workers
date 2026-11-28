"""Cluster indexed works into thematic threads, ask the quality model to characterise each one,
and write a Markdown map plus a JSON file the console reads to output/.
"""
import json
import re
from datetime import datetime
from pathlib import Path

import numpy as np

import config
from backends import llm
from backends import prompt as prompts
from cli import costs, items, progress, ui
from corpus.metadata import list_bases
from index import cluster

# A list holds fewer papers than the library, so it is mapped at the finer band a single theme gets.
# Methods and empirical contexts join each brief in a theme's prompt, about a third more text.
ENRICHED_SHARE = 1.3
GROUPING_WORDS = {
    "themes": "grouped by themes",
    "citations": "grouped by who cites whom",
    "both": "grouped by themes and citation links",
}


def run(n_threads=None, list_file=None, only_estimate=False, group_by="themes", approved=None):
    idx = _load_index()
    records = idx["records"]
    vectors = idx["vectors"]
    plan = {
        "title": "Corpus map",
        "stem": "corpus_map",
        "index_model": idx.get("model", ""),
        "n_threads": n_threads,
        "min_threads": None,
        "max_threads": None,
        "source": None,
        "group_by": group_by,
    }
    if list_file:
        wanted = set(list_bases(list_file))
        kept = [(r, v) for r, v in zip(records, vectors) if r["base"] in wanted]
        if len(kept) < config.MAP_SMALLEST:
            raise SystemExit(f"Only {len(kept)} papers of this list are in the index; a map needs {config.MAP_SMALLEST}.")
        records = [pair[0] for pair in kept]
        vectors = [pair[1] for pair in kept]
        name = Path(list_file).stem
        plan["title"] = f"List map: {name}"
        plan["stem"] = "list_map_" + slug_of(name)
        plan["min_threads"] = config.MAP_SUB_MIN_THREADS
        plan["max_threads"] = config.MAP_SUB_MAX_THREADS
    if len(records) < config.MAP_SMALLEST:
        raise SystemExit(f"The library has {len(records)} indexed papers; a map needs {config.MAP_SMALLEST}.")
    band = {"min": plan["min_threads"], "max": plan["max_threads"]}
    estimate = map_estimate(records, n_threads, band)
    if only_estimate:
        print(json.dumps(estimate))
        return
    costs.approve_spending(estimate, approved)
    build_map(records, np.array(vectors, dtype=float), plan)
    costs.report_usage()


def slug_of(name):
    """A name cut down to lower-case letters, digits and underscores, for a file name."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "map"


def most_threads(count, n_threads, band):
    """The most threads a map of this many papers can find, the top of the band select_params sweeps."""
    if n_threads:
        return int(n_threads)
    return max(1, cluster.thread_band(count, band["min"], band["max"])["hi"])


def map_estimate(records, n_threads, band):
    """The estimated cost of mapping these papers, counted at the most threads the map can find."""
    threads = most_threads(len(records), n_threads, band)
    per_thread = min(prompts.MAX_CLUSTER_WORKS, len(records))
    input_chars = int(per_thread * costs.brief_chars_mean(records) * ENRICHED_SHARE)
    calls = []
    for _ in range(threads):
        calls.append({"input_chars": input_chars, "output_tokens": config.MAX_TOKENS_THEME})
    result = costs.estimate(calls, quality=True)
    result["papers"] = len(records)
    return result


def papers_to_group(records, vecs, group_by):
    """The papers to cluster: all of them, or by citations only those with a link to another paper here, the rest fitting no single theme.

    Returns:
        dict with "records" and "vectors", the papers to cluster, and "unlinked", the papers left out.
    """
    if group_by != "citations":
        return {"records": records, "vectors": vecs, "unlinked": []}
    linked = cluster.citation_features(records)["linked"]
    kept = []
    kept_vectors = []
    unlinked = []
    for record, vector in zip(records, vecs):
        if record["base"] in linked:
            kept.append(record)
            kept_vectors.append(vector)
        else:
            unlinked.append(record)
    if len(kept) < config.MAP_SMALLEST:
        raise SystemExit(f"Only {len(kept)} of these papers share a citation link with another; grouping by citations needs {config.MAP_SMALLEST}.")
    ui.info(f"{len(kept)} papers share citation links; {len(unlinked)} have none and fit no single theme")
    return {"records": kept, "vectors": kept_vectors, "unlinked": unlinked}


def build_map(records, vecs, plan):
    """Cluster `records` (parallel `vecs`) into threads, characterise each, write map + sidecar.

    Shared by the corpus map (all works) and the thread-level map (one thread's works).

    Args:
        plan: dict with "title", "stem" (the output file family), "index_model", "n_threads",
            "min_threads" and "max_threads" (the granularity band, None for the usual one),
            "source" (the parent map a thread-level run drilled into) and "group_by".
    """
    ui.header(plan["title"])
    ui.info(f"corpus: {len(records)} works, {GROUPING_WORDS[plan['group_by']]}")
    split = papers_to_group(records, vecs, plan["group_by"])
    records = split["records"]
    unlinked = split["unlinked"]

    vecs = np.asarray(split["vectors"], dtype=float)
    vecs_norm = vecs / (np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9)

    cl = _cluster_with_progress(records, vecs_norm, plan)
    primary, secondary, outliers, terms, strength, sil = (
        cl["primary"], cl["secondary"], cl["outliers"], cl["terms"], cl["strength"], cl["sil"])

    thread_ids = sorted(set(primary.values()), key=lambda t: -sum(1 for v in primary.values() if v == t))
    ui.info(f"{len(thread_ids)} threads · {len(outliers)} cross-cutting · "
            f"{sum(1 for v in secondary.values() if v is not None)} multi-thread · "
            f"mean consensus {np.mean(list(strength.values())):.2f}")

    sp = progress.StepSpinner("loading methods/context fields")
    sp.start()
    try:
        enriched_map = _load_enriched(records)
        sp.done(f"{len(enriched_map)} records enriched")
    except Exception:
        sp.done("partial")
        enriched_map = {}

    clustering = {"primary": primary, "secondary": secondary, "terms": terms}
    sections = _build_sections(thread_ids, records, clustering, vecs_norm, enriched_map)

    outlier_recs = [records[i] for i in outliers] + unlinked
    stats = {"silhouette": sil, "consensus": float(np.mean(list(strength.values())))}
    meta = {
        "ts": datetime.now().strftime("%Y%m%d_%H%M%S"),
        "title": plan["title"],
        "stem": plan["stem"],
        "total_works": len(records) + len(unlinked),
        "stats": stats,
        "index_model": plan["index_model"],
        "source": plan["source"],
        "group_by": plan["group_by"],
        "places": paper_places(records, cl["features"], primary),
    }
    out = _write_map(sections, outlier_recs, meta)
    sidecar = _write_sidecar(sections, outlier_recs, meta)
    ui.ok(f"saved to {out.name}")
    ui.info(f"index sidecar: {sidecar.name}")
    print(out)
    _show_summary(sections, outlier_recs)
    return out


def _show_summary(sections, outlier_recs):
    """List each theme with its paper count, then the papers that fit no single theme."""
    ui.rule()
    for i, s in enumerate(sections, 1):
        extra = f" +{len(s['also'])} shared" if s["also"] else ""
        ui.info(f"  {i:2}. {s['name']}  ({len(s['records'])} works{extra})")
    if outlier_recs:
        ui.info(f"  --. Cross-cutting / outliers  ({len(outlier_recs)} works)")


# ---- Clustering stages (with liveness) ----

def _cluster_with_progress(records, vecs_norm, plan):
    """Run the clustering pipeline stage by stage, each behind its own spinner.

    `plan` gives "n_threads", "min_threads" and "max_threads" for select_params, and "group_by".
    Returns primary/secondary/outliers maps, c-TF-IDF terms, strength, and silhouette.
    """
    texts = [cluster.pool_text(r) for r in records]

    items.stage("Grouping the papers into themes")
    sp = progress.StepSpinner("building ensemble features")
    sp.start()
    try:
        features = cluster.ensemble_features(records, vecs_norm, plan["group_by"])
        sp.done(f"{features.shape[1]} dims")
    except Exception:
        sp.done("dense only")
        if plan["group_by"] == "citations":
            raise
        features = vecs_norm

    sp = progress.StepSpinner("reducing (UMAP)")
    sp.start()
    coords = cluster.reduce_dims(features)
    sp.done(f"{coords.shape[1]} dims")

    sp = progress.StepSpinner("selecting granularity")
    sp.start()
    try:
        params = cluster.select_params(coords, plan["n_threads"], plan["min_threads"], plan["max_threads"])
        k, min_cs, sil = params["k"], params["min_cs"], params["silhouette"]
        sp.done(f"k={k}  min_cs={min_cs}  silhouette={sil:.3f}")
    except Exception as e:
        sp.done("error")
        raise SystemExit(str(e))

    sp = progress.StepSpinner("consensus clustering")
    sp.start()
    try:
        consensus = cluster.consensus_cluster(coords, k, min_cs)
        sp.done(f"{len(set(consensus['labels']))} threads")
    except Exception as e:
        sp.done("error")
        raise SystemExit(str(e))

    assigned = cluster.assign(consensus["coassoc"], consensus["labels"])

    sp = progress.StepSpinner("extracting terms (c-TF-IDF)")
    sp.start()
    merged = cluster.merge_threads(assigned["primary"], assigned["secondary"], coords, texts)
    sp.done(f"{len(set(merged['primary'].values()))} threads after merge")

    return {
        "primary": merged["primary"],
        "secondary": merged["secondary"],
        "outliers": assigned["outliers"],
        "terms": merged["terms"],
        "strength": consensus["strength"],
        "sil": sil,
        "features": features,
    }


def paper_places(records, features, primary):
    """Where each paper lies in the map's drawing, and how central it is to its theme.

    Args:
        features: one row per record, the features the papers were grouped by.
        primary: dict from a record's position to its theme; a paper in no theme is missing.

    Returns:
        dict from a paper's stem to [x, y, centrality]; centrality runs from 0 at the edge of
        its theme to 1 at the middle, and is 0 for a paper in no theme.
    """
    sp = progress.StepSpinner(f"placing {len(records)} papers for the drawing")
    sp.start()
    themes = [primary.get(position, cluster.NO_THEME) for position in range(len(records))]
    plane = cluster.place_on_plane(features, themes)
    sp.done("placed")
    centrality = [0.0] * len(records)
    for theme in set(primary.values()):
        members = [position for position in primary if primary[position] == theme]
        middle = features[members].mean(axis=0)
        closeness = features[members] @ middle
        ranked = np.argsort(closeness)
        for rank, member in enumerate(ranked):
            centrality[members[member]] = rank / max(1, len(members) - 1)
    places = {}
    for position, record in enumerate(records):
        x = round(float(plane[position][0]), 3)
        y = round(float(plane[position][1]), 3)
        places[record["base"]] = [x, y, round(centrality[position], 2)]
    return places


# ---- Per-thread characterisation ----

def _build_sections(thread_ids, records, clustering, vecs_norm, enriched_map):
    """Ask the LLM to characterise each thread; return parsed section dicts."""
    primary, secondary, terms = clustering["primary"], clustering["secondary"], clustering["terms"]
    base_to_idx = {r["base"]: i for i, r in enumerate(records)}
    sections = []
    total = len(thread_ids)
    items.stage("Describing each theme")
    items.announce("total", total)
    for ci, tid in enumerate(thread_ids):
        members = [records[i] for i, t in primary.items() if t == tid]
        also = [records[i] for i, s in secondary.items() if s == tid]
        sp = progress.StepSpinner(f"[{ci+1}/{total}] thread")
        sp.start()
        items.announce("start", f"Theme {ci + 1}")
        try:
            central = cluster.most_central(members, base_to_idx, vecs_norm)
            enriched = [dict(r, **enriched_map.get(r["base"], {})) for r in central]
            response = llm.complete(
                prompts.map_system(),
                prompts.map_thread_prompt(enriched, total_in_cluster=len(members),
                                          top_terms=terms.get(tid, [])),
                max_tokens=config.MAX_TOKENS_THEME,
                quality=True,
            )
            section = _parse_response(response, members, also)
            sp.done(section["name"])
            items.announce("ok", f"Theme {ci + 1}", section["name"])
            sections.append(section)
        except Exception as e:
            sp.done("error")
            raise SystemExit(str(e))
    return sections


# ---- Enrichment ----

def _load_enriched(records):
    """Load methods/empirical from sum_ files (not stored in index)."""
    from corpus.parse_sum import parse_sum
    out = {}
    for r in records:
        sp = r.get("sum_path")
        if sp and Path(sp).exists():
            try:
                p = parse_sum(sp)
                out[r["base"]] = {"methods": p.get("methods", ""), "empirical": p.get("empirical", "")}
            except Exception:
                pass
    return out


# ---- LLM parse ----

def _extract_field(response, label, stop_labels):
    alts = "|".join(r"\*\*" + re.escape(s) for s in stop_labels)
    lookahead = ("(?=" + alts + r"|\Z)") if alts else r"(?=\Z)"
    pattern = r"\*\*" + re.escape(label) + r":\*\*\s*(.+?)" + lookahead
    m = re.search(pattern, response, re.DOTALL)
    if not m:
        return ""
    return re.sub(r"\s*\*+\s*$", "", m.group(1).strip())


def _extract_bullets(response, label, stop_labels):
    bullets = []
    for line in _extract_field(response, label, stop_labels).splitlines():
        line = line.lstrip("-•· ").strip()
        if line:
            bullets.append(line)
    return bullets


def _parse_response(response, records, also):
    stops_after_disc = ["Key arguments", "Key concepts", "Methods", "Empirical contexts"]
    stops_after_args = ["Key concepts", "Methods", "Empirical contexts"]
    stops_after_conc = ["Methods", "Empirical contexts"]
    stops_after_meth = ["Empirical contexts"]

    name_m = re.search(r"\*\*Theme:\*\*\s*(.+)", response)
    name = name_m.group(1).strip() if name_m else "Unnamed thread"

    return {
        "name":       name,
        "records":    records,
        "also":       also,
        "discussion": _extract_field(response, "Discussion", stops_after_disc),
        "arguments":  _extract_bullets(response, "Key arguments", stops_after_args)[:7],
        "concepts":   _extract_bullets(response, "Key concepts", stops_after_conc)[:6],
        "methods":    _extract_field(response, "Methods", stops_after_meth),
        "empirical":  _extract_field(response, "Empirical contexts", []),
    }


# ---- Output ----

def _write_map(sections, outliers, meta):
    stats = meta["stats"]
    out = config.OUTPUT_DIR / f"{meta['stem']}_{meta['ts']}.md"

    lines = [
        f"# {meta['title']}",
        "",
        f"_{meta['total_works']} works · {len(sections)} threads · {GROUPING_WORDS[meta['group_by']]} · "
        f"generated {datetime.now().strftime('%Y-%m-%d')}_",
        "",
        f"_Method: UMAP → consensus clustering (HDBSCAN + k-means + Ward) → c-TF-IDF. "
        f"Silhouette {stats['silhouette']:.3f} · mean consensus {stats['consensus']:.2f}._",
        "",
        "---",
        "",
    ]
    for i, s in enumerate(sections, 1):
        lines += _render_section(i, s)

    if outliers:
        lines += [
            f"## Cross-cutting / outliers ({len(outliers)})",
            "",
            "_Works that did not align strongly with any single thread._",
            "",
        ]
        lines += [_work_line(r) for r in sorted(outliers, key=lambda x: x.get("authors", ""))]
        lines += [""]

    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def _work_line(r):
    return f"- {r.get('authors', '')} - {r.get('title', '')}"


def _render_section(i, s):
    lines = [f"## {i}. {s['name']}", ""]
    if s.get("discussion"):
        lines += ["**Discussion:**", "", s["discussion"], ""]
    if s.get("arguments"):
        lines += ["**Key arguments:**"] + [f"- {a}" for a in s["arguments"]] + [""]
    if s.get("concepts"):
        lines += ["**Key concepts:**"] + [f"- {c}" for c in s["concepts"]] + [""]
    if s.get("methods"):
        lines += [f"**Methods:** {s['methods']}", ""]
    if s.get("empirical"):
        lines += [f"**Empirical contexts:** {s['empirical']}", ""]

    lines += [f"**Works ({len(s['records'])}):**"]
    lines += [_work_line(r) for r in sorted(s["records"], key=lambda x: x.get("authors", ""))]
    if s.get("also"):
        lines += ["", "**Also drawn on by this thread (shared with another):**"]
        lines += [_work_line(r) for r in sorted(s["also"], key=lambda x: x.get("authors", ""))]
    return lines + ["", "---", ""]


def _write_sidecar(sections, outliers, meta):
    """Machine-readable sibling of the .md map: thread -> index `base` ids.

    Lets the thread-level map (cli/thread_map.py) pull a thread's works back out of
    the index without fuzzy-matching the rendered 'authors - title' lines.
    """
    out = config.OUTPUT_DIR / f"{meta['stem']}_{meta['ts']}.json"
    payload = {
        "title":       meta["title"],
        "map_file":    f"{meta['stem']}_{meta['ts']}.md",
        "generated":   datetime.now().strftime("%Y-%m-%d"),
        "index_model": meta["index_model"],
        "total_works": meta["total_works"],
        "stats":       meta["stats"],
        "source":      meta["source"],
        "group_by":    meta["group_by"],
        "threads": [
            {
                "id":         i,
                "name":       s["name"],
                "bases":      [r["base"] for r in s["records"]],
                "also_bases": [r["base"] for r in s.get("also", [])],
                "discussion": s["discussion"],
                "arguments":  s["arguments"],
                "concepts":   s["concepts"],
                "methods":    s["methods"],
                "empirical":  s["empirical"],
            }
            for i, s in enumerate(sections, 1)
        ],
        "outliers": [r["base"] for r in outliers],
        "places": meta["places"],
    }
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def _load_index():
    from index.store import load_index
    idx = load_index()
    if idx is None:
        raise SystemExit(f"No index found. Run: {config.COMMAND} index")
    if not idx.get("records"):
        raise SystemExit("Index is empty.")
    return idx
