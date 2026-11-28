"""Add each paper's place in the drawing to a saved map that has none, without a model call.
The console's Map page draws a map from these places.
"""
import json
import os
from pathlib import Path

import numpy as np

import config
from cli import map as map_cmd
from cli import progress, ui
from index import cluster
from index.store import load_index

SMALLEST_DRAWING = 3


def run(map_file):
    path = config.OUTPUT_DIR / Path(map_file).with_suffix(".json").name
    if not path.is_file():
        raise SystemExit(f"No such map: {path.name}")
    saved = json.loads(path.read_text(encoding="utf-8"))
    index = load_index()
    if index is None:
        raise SystemExit(f"No index found. Run: {config.COMMAND} index")
    group_by = saved.get("group_by", "themes")

    theme_of = {}
    for thread in saved["threads"]:
        for base in thread["bases"]:
            theme_of[base] = thread["id"]
    wanted = set(theme_of)
    if group_by != "citations":
        wanted.update(saved["outliers"])

    records = []
    vectors = []
    for record, vector in zip(index["records"], index["vectors"]):
        if record["base"] in wanted:
            records.append(record)
            vectors.append(vector)
    if len(records) < SMALLEST_DRAWING:
        raise SystemExit(f"Only {len(records)} of this map's papers are still in the index; a drawing needs {SMALLEST_DRAWING}.")

    sp = progress.StepSpinner(f"reading what {len(records)} papers are grouped by")
    sp.start()
    vectors = np.array(vectors, dtype=float)
    vecs_norm = vectors / (np.linalg.norm(vectors, axis=1, keepdims=True) + 1e-9)
    try:
        features = cluster.ensemble_features(records, vecs_norm, group_by)
    except ValueError:
        if group_by == "citations":
            sp.done("error")
            raise
        features = vecs_norm
    sp.done("read")
    primary = {}
    for position, record in enumerate(records):
        if record["base"] in theme_of:
            primary[position] = theme_of[record["base"]]
    saved["places"] = map_cmd.paper_places(records, features, primary)

    made = path.stat()
    path.write_text(json.dumps(saved, indent=2, ensure_ascii=False), encoding="utf-8")
    os.utime(path, (made.st_atime, made.st_mtime))
    ui.ok(f"drawing added to {path.name}")
    print(path)
