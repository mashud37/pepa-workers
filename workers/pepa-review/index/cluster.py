"""Cluster indexed works into thematic threads by ensemble features, UMAP
reduction, and consensus clustering across HDBSCAN, k-means, and Ward,
shared by the corpus map and literature-review selection.
"""
import os

import numpy as np

import config

# joblib counts physical cores with wmic, which Windows 11 no longer ships, and prints a traceback when
# it cannot; a limit below the logical count, here the usual physical count, spares it the search.
os.environ.setdefault("LOKY_MAX_CPU_COUNT", str(max(1, (os.cpu_count() or 2) // 2)))

TFIDF_COMPONENTS = 40
CTFIDF_TOP_N = 12
CENTRAL_MEMBERS = 20
# How the map's drawing is laid out: more neighbours keep the overall shape, a larger distance spreads the dots.
PLANE_NEIGHBOURS = 15
PLANE_MIN_DIST = 0.1
# The clear space kept between two themes on the plane, as a share of the themes' usual reach from their middles.
PLANE_THEME_GAP = 0.5
PLANE_PUSH_ROUNDS = 300
NO_THEME = -1
NO_CITATIONS = (
    "No citations are looked up for these papers yet, so they cannot be grouped by citations. "
    f"Look them up first: {config.COMMAND} biblio fetch"
)


def cluster_records(records, vecs, n_threads=None):
    """Cluster `records` (with parallel `vecs`) into thematic threads.

    Returns a dict: primary/secondary map record index -> thread id (secondary is
    None unless a work bridges two threads), outliers is a list of record indices,
    terms maps thread id -> distinctive c-TF-IDF terms, strength maps record index ->
    mean co-association, vecs_norm is the row-normalised vector matrix (for centrality),
    and stats carries silhouette + mean consensus.
    """
    vecs = np.asarray(vecs, dtype=float)
    vecs_norm = vecs / (np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9)
    texts = [pool_text(r) for r in records]

    try:
        features = ensemble_features(records, vecs_norm)
    except Exception:
        features = vecs_norm

    coords = reduce_dims(features)
    params = select_params(coords, n_threads)
    consensus = consensus_cluster(coords, params["k"], params["min_cs"])
    assigned = assign(consensus["coassoc"], consensus["labels"])
    merged = merge_threads(assigned["primary"], assigned["secondary"], coords, texts)

    return {
        "primary":   merged["primary"],
        "secondary": merged["secondary"],
        "outliers":  assigned["outliers"],
        "terms":     merged["terms"],
        "strength":  consensus["strength"],
        "vecs_norm": vecs_norm,
        "stats": {
            "silhouette": params["silhouette"],
            "consensus":  float(np.mean(list(consensus["strength"].values()))) if consensus["strength"] else 0.0,
        },
    }


# ---- Features ----

def pool_text(r):
    return " ".join(p for p in (r.get("title", ""), r.get("question", ""),
                                r.get("arguments_text", "")) if p)


def ensemble_features(records, vecs_norm, group_by="themes"):
    """The features papers are grouped by: themes weigh meaning, title words and literature drawn on;
    citations uses citation links alone; both adds the citation links to the themes, at their own weight."""
    from sklearn.preprocessing import normalize

    if group_by == "citations":
        return normalize(citation_features(records)["features"])
    titles = [r.get("title", r["base"]) for r in records]
    literature = [r.get("literature", "") for r in records]
    blocks = [
        vecs_norm * config.MAP_WEIGHT_DENSE,
        _tfidf_svd(titles) * config.MAP_WEIGHT_TITLE,
        _tfidf_svd(literature) * config.MAP_WEIGHT_LITERATURE,
    ]
    if group_by == "both":
        blocks.append(citation_features(records)["features"] * config.MAP_WEIGHT_CITATIONS)
    return normalize(np.hstack(blocks))


def _tfidf_svd(texts):
    from sklearn.feature_extraction.text import TfidfVectorizer

    vec = TfidfVectorizer(stop_words="english", min_df=2, max_df=0.9, ngram_range=(1, 2))
    return _reduced(vec.fit_transform(texts))


def _reduced(matrix):
    """A papers-by-words matrix cut down to at most TFIDF_COMPONENTS dimensions, zeros when too few words are shared."""
    from sklearn.decomposition import TruncatedSVD
    from sklearn.preprocessing import normalize

    rows = matrix.shape[0]
    k = min(TFIDF_COMPONENTS, matrix.shape[1] - 1, rows - 1)
    if k < 2:
        return np.zeros((rows, TFIDF_COMPONENTS))
    return normalize(TruncatedSVD(n_components=k, random_state=42).fit_transform(matrix))


def citation_words(records):
    """Each paper's citation links as one line of words: its own OpenAlex id and DOI, and those of the works it cites.
    Two papers share a word when one cites the other or both cite the same work."""
    from biblio.schema import connect
    if not config.BIBLIO_DB.exists():
        raise SystemExit(NO_CITATIONS)
    words = {}
    for record in records:
        words[record["base"]] = []
    con = connect()
    own = con.execute("SELECT base, ext_id, doi FROM works").fetchall()
    cited = con.execute("SELECT citing_base, cited_ext_id, cited_doi FROM citations").fetchall()
    con.close()
    for row in own:
        if row["base"] in words:
            words[row["base"]] += [row["ext_id"] or "", row["doi"] or ""]
    for row in cited:
        if row["citing_base"] in words:
            words[row["citing_base"]] += [row["cited_ext_id"] or "", row["cited_doi"] or ""]
    lines = []
    for record in records:
        lines.append(" ".join(words[record["base"]]))
    return lines


def citation_features(records):
    """The papers' citation links cut down to a few dimensions, and the stems of the papers that share a link with another here.

    Returns:
        dict with "features", one row per record, and "linked", a set of stems.
    """
    from sklearn.feature_extraction.text import TfidfVectorizer

    vectorizer = TfidfVectorizer(tokenizer=str.split, token_pattern=None, lowercase=False, min_df=2)
    try:
        matrix = vectorizer.fit_transform(citation_words(records))
    except ValueError:
        raise SystemExit(NO_CITATIONS)
    linked = set()
    for position, record in enumerate(records):
        if matrix[position].nnz > 0:
            linked.add(record["base"])
    return {"features": _reduced(matrix), "linked": linked}


def reduce_dims(features):
    """UMAP -> low-dim cosine manifold (§5.4). Degrade to TruncatedSVD, then raw."""
    n = len(features)
    dim = min(config.MAP_UMAP_DIM, n - 2)
    if dim < 2:
        return features
    try:
        import umap
        return umap.UMAP(n_components=dim, n_neighbors=min(15, n - 1),
                         min_dist=0.0, metric="cosine", random_state=42, n_jobs=1).fit_transform(features)
    except Exception:
        pass
    try:
        from sklearn.decomposition import TruncatedSVD
        from sklearn.preprocessing import normalize
        return normalize(TruncatedSVD(n_components=dim, random_state=42).fit_transform(features))
    except Exception:
        return features


def place_on_plane(features, themes):
    """Each paper's place on a plane where papers with close features lie close together, with the themes then moved apart.
    UMAP places them; the two strongest directions of the features stand in when UMAP cannot run.

    Args:
        features: one row per paper.
        themes: each paper's theme number, NO_THEME for a paper in none.
    """
    count = len(features)
    try:
        import umap
        placing = umap.UMAP(
            n_components=2,
            n_neighbors=min(PLANE_NEIGHBOURS, count - 1),
            min_dist=PLANE_MIN_DIST,
            metric="cosine",
            random_state=42,
            n_jobs=1,
        )
        plane = placing.fit_transform(features)
    except Exception:
        from sklearn.decomposition import TruncatedSVD
        plane = TruncatedSVD(n_components=2, random_state=42).fit_transform(features)
    return spread_themes(np.array(plane, dtype=float), themes)


def push_overlapping(middles, reach, gap):
    """One round of pushing apart every two themes that lie closer than their reaches and the gap allow.

    Returns:
        dict with "middles", the themes' middles after the round, and "pushed", whether any theme moved.
    """
    moved = middles.copy()
    pushed = False
    for first in range(len(moved)):
        for second in range(first + 1, len(moved)):
            apart = moved[second] - moved[first]
            distance = np.linalg.norm(apart) + 1e-9
            short = reach[first] + reach[second] + gap - distance
            if short > 0:
                moved[first] -= apart / distance * short / 2
                moved[second] += apart / distance * short / 2
                pushed = True
    return {"middles": moved, "pushed": pushed}


def spread_themes(plane, themes):
    """The plane turned so its longest side lies across, with the themes pushed apart until no two overlap.
    Each theme moves as one block, so its papers keep their places among each other; a paper in no theme moves with the theme nearest to it."""
    centred = plane - plane.mean(axis=0)
    turned = centred @ np.linalg.svd(centred, full_matrices=False)[2].T
    names = sorted(set(themes) - {NO_THEME})
    if len(names) < 2:
        return turned
    members = {name: [position for position in range(len(themes)) if themes[position] == name] for name in names}
    middles = np.array([turned[members[name]].mean(axis=0) for name in names])
    reach = np.array([np.linalg.norm(turned[members[name]] - middles[row], axis=1).max() for row, name in enumerate(names)])
    gap = PLANE_THEME_GAP * reach.mean()
    moved = middles
    for _ in range(PLANE_PUSH_ROUNDS):
        round_result = push_overlapping(moved, reach, gap)
        moved = round_result["middles"]
        if not round_result["pushed"]:
            break
    shifts = moved - middles
    spread = turned.copy()
    for row, name in enumerate(names):
        spread[members[name]] += shifts[row]
    for position in range(len(themes)):
        if themes[position] == NO_THEME:
            nearest = np.linalg.norm(middles - turned[position], axis=1).argmin()
            spread[position] += shifts[nearest]
    return spread


# ---- Parameter selection (validation) ----

def thread_band(count, min_threads=None, max_threads=None):
    """The fewest and most threads the sweep tries for this many papers, within the given floor and ceiling or the usual ones.

    Returns:
        dict with keys "lo" and "hi".
    """
    floor = min_threads if min_threads is not None else config.MAP_MIN_THREADS
    ceiling = max_threads if max_threads is not None else config.MAP_MAX_THREADS
    hi = min(ceiling, max(floor + 1, count // 8), count - 1)
    lo = min(max(floor, count // 40), hi)
    return {"lo": lo, "hi": hi}


def select_params(coords, n_threads=None, min_threads=None, max_threads=None):
    """Pick thread count by silhouette over a band.

    Silhouette alone collapses to k=2 on a single-domain corpus, so the sweep is
    bounded to a useful band (config MAP_MIN/MAX_THREADS, scaled by n). HDBSCAN's
    min_cluster_size is then derived from k so its votes match that granularity.
    The band floor/ceiling can be overridden (thread-level map re-clusters a small
    set of works, where the corpus-scale floor of 6 would be too coarse).

    The floor scales with n (n//40) but is clamped below the ceiling: on a large
    corpus n//40 can exceed MAP_MAX_THREADS, which would otherwise invert the band
    to empty and silently collapse the map to a fixed fallback k.

    Returns:
        dict with keys "min_cs", "k", and "silhouette".
    """
    n = len(coords)
    if n_threads:
        k = int(n_threads)
        return {"min_cs": _min_cs_for(n, k), "k": k, "silhouette": _silhouette_for_k(coords, k)}

    band = thread_band(n, min_threads, max_threads)
    lo = band["lo"]
    hi = band["hi"]
    best = None
    for k in range(lo, hi + 1, 2):
        sil = _silhouette_for_k(coords, k)
        if best is None or sil > best["silhouette"]:
            best = {"min_cs": _min_cs_for(n, k), "k": k, "silhouette": sil}
    if best is None:
        return {"min_cs": _min_cs_for(n, lo), "k": lo, "silhouette": _silhouette_for_k(coords, lo)}
    return best


def _min_cs_for(n, k):
    return max(3, n // (k * 3))


def _silhouette_for_k(coords, k):
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score
    if k < 2 or k >= len(coords):
        return 0.0
    labels = KMeans(n_clusters=k, n_init="auto", random_state=42).fit_predict(coords)
    return float(silhouette_score(coords, labels))


# ---- Consensus clustering (ensemble, co-association) ----

def consensus_cluster(coords, k, min_cs):
    """Fuse HDBSCAN + spherical k-means + Ward via a co-association matrix.

    Returns:
        dict with keys "labels", "coassoc" (coassoc[i,j] is the fraction of base
        clusterers placing i,j together), and "strength" (strength[i] is mean
        co-association to clustermates).
    """
    from sklearn.cluster import AgglomerativeClustering, KMeans
    from sklearn.preprocessing import normalize
    n = len(coords)

    runs = []
    try:
        import hdbscan as hdb
        runs.append(hdb.HDBSCAN(min_cluster_size=min_cs, metric="euclidean").fit_predict(coords))
    except ImportError:
        pass
    runs.append(KMeans(n_clusters=k, n_init="auto", random_state=42).fit_predict(normalize(coords)))
    runs.append(AgglomerativeClustering(n_clusters=k, linkage="ward").fit_predict(coords))

    coassoc = np.zeros((n, n))
    contributing = 0
    for labels in runs:
        labels = np.asarray(labels)
        valid = labels >= 0
        same = (labels[:, None] == labels[None, :]) & valid[:, None] & valid[None, :]
        coassoc += same
        contributing += 1
    coassoc /= max(contributing, 1)
    np.fill_diagonal(coassoc, 1.0)

    dist = 1.0 - coassoc
    final = AgglomerativeClustering(n_clusters=k, metric="precomputed",
                                    linkage="average").fit_predict(dist)

    strength = {}
    for i in range(n):
        mates = [j for j in range(n) if final[j] == final[i] and j != i]
        strength[i] = float(coassoc[i, mates].mean()) if mates else 1.0
    return {"labels": list(final), "coassoc": coassoc, "strength": strength}


# ---- Confidence-aware assignment (soft idea) ----

def assign(coassoc, labels):
    """From the co-association profile assign primary/secondary threads + outliers.

    Returns:
        dict with keys "primary", "secondary" (each mapping record index to thread
        label, secondary is None unless the work bridges two threads), and
        "outliers" (a list of record indices that aligned with no thread above
        MAP_OUTLIER_THRESHOLD).
    """
    labels = np.array(labels)
    clusters = sorted(set(labels))
    n = len(labels)

    primary, secondary, outliers = {}, {}, []
    for i in range(n):
        profile = {c: float(coassoc[i, labels == c].mean()) for c in clusters}
        ranked = sorted(profile.items(), key=lambda kv: -kv[1])
        best_c, best_v = ranked[0]
        if best_v < config.MAP_OUTLIER_THRESHOLD:
            outliers.append(i)
            continue
        primary[i] = best_c
        if len(ranked) > 1:
            second_c, second_v = ranked[1]
            if second_v >= config.MAP_MULTI_MARGIN * best_v and second_v >= config.MAP_OUTLIER_THRESHOLD:
                secondary[i] = second_c
            else:
                secondary[i] = None
        else:
            secondary[i] = None
    return {"primary": primary, "secondary": secondary, "outliers": outliers}


# ---- c-TF-IDF and thread merging ----

def ctfidf(thread_members, texts, top_n=CTFIDF_TOP_N):
    """Class-based TF-IDF: top distinctive terms per thread (BERTopic §3.5)."""
    from sklearn.feature_extraction.text import CountVectorizer
    tids = sorted(thread_members)
    docs = [" ".join(texts[i] for i in thread_members[t]) for t in tids]
    cv = CountVectorizer(stop_words="english", min_df=1, ngram_range=(1, 2))
    tf = cv.fit_transform(docs).toarray().astype(float)
    terms = np.array(cv.get_feature_names_out())

    tf_sum = tf.sum(axis=1, keepdims=True) + 1e-9
    tf_norm = tf / tf_sum
    avg = tf.sum(axis=0) + 1e-9
    idf = np.log(1.0 + tf.shape[0] / (np.count_nonzero(tf, axis=0) + 1e-9))
    ctf = tf_norm * idf * (avg.sum() / avg)
    return {t: list(terms[ctf[r].argsort()[::-1][:top_n]]) for r, t in enumerate(tids)}


def merge_threads(primary, secondary, coords, texts):
    """Merge near-duplicate threads (centroid cosine AND top-term Jaccard above config).

    Returns:
        dict with keys "primary", "secondary" (same shape as the inputs, with
        merged thread ids), and "terms" (c-TF-IDF terms per merged thread).
    """
    members = {}
    for i, t in primary.items():
        members.setdefault(t, []).append(i)
    if len(members) < 2:
        return {"primary": primary, "secondary": secondary, "terms": ctfidf(members, texts)}

    terms = ctfidf(members, texts)
    tids = list(members)
    cents = {t: coords[members[t]].mean(axis=0) for t in tids}

    remap = {t: t for t in tids}
    for ai in range(len(tids)):
        for bi in range(ai + 1, len(tids)):
            a, b = tids[ai], tids[bi]
            ra, rb = _root(remap, a), _root(remap, b)
            if ra == rb:
                continue
            centroid_a, centroid_b = cents[a], cents[b]
            centroid_sim = float(
                centroid_a @ centroid_b
                / (np.linalg.norm(centroid_a) * np.linalg.norm(centroid_b) + 1e-9)
            )
            terms_a, terms_b = set(terms[a]), set(terms[b])
            term_union = terms_a | terms_b
            term_sim = len(terms_a & terms_b) / len(term_union) if term_union else 0.0
            if centroid_sim >= config.MAP_MERGE_SIM and term_sim >= config.MAP_MERGE_TERM_J:
                remap[max(ra, rb)] = min(ra, rb)

    primary = {i: _root(remap, t) for i, t in primary.items()}
    secondary = {i: (_root(remap, s) if s is not None else None) for i, s in secondary.items()}
    secondary = {i: (s if s != primary[i] else None) for i, s in secondary.items()}

    members = {}
    for i, t in primary.items():
        members.setdefault(t, []).append(i)
    return {"primary": primary, "secondary": secondary, "terms": ctfidf(members, texts)}


def _root(remap, t):
    while remap[t] != t:
        t = remap[t]
    return t


# ---- Representative members ----

def most_central(members, base_to_idx, vecs_norm, k=CENTRAL_MEMBERS):
    if len(members) <= k:
        return members
    indices = [base_to_idx[r["base"]] for r in members if r["base"] in base_to_idx]
    cluster_vecs = vecs_norm[indices]
    centroid = cluster_vecs.mean(axis=0)
    centroid /= (np.linalg.norm(centroid) + 1e-9)
    sims = cluster_vecs @ centroid
    top = sims.argsort()[::-1][:k]
    return [members[i] for i in top]
