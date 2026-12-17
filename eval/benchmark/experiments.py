"""Phase 3.1 validation experiments: one factor at a time against the hybrid control.

Only VALIDATION splits are used here (SciFact train, NFCorpus dev). Test splits are
never read by this script; final test numbers come from run_benchmark.py after every
choice is frozen.

    .venv/bin/python eval/benchmark/experiments.py signals            # BM25F + dense rankings (cached)
    .venv/bin/python eval/benchmark/experiments.py ce --model ...      # cross-encoder scores (cached)
    .venv/bin/python eval/benchmark/experiments.py report              # all comparisons → eval/results/

Each query's sparse and dense rankings and the cross-encoder scores for the control's
top-100 are computed once and stored in git-ignored eval/data/cache/, so every
configuration is scored on identical candidates.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.adaptive.evaluation import aggregate, bootstrap_ci, query_metrics, randomization_test  # noqa: E402
from app.adaptive.sparse import DEFAULT_FIELD_WEIGHTS, BM25FIndex  # noqa: E402
from app.adaptive.text import analyze  # noqa: E402
from app.adaptive.understanding import interpret  # noqa: E402
from run_benchmark import DATA, RESULTS, SEED, load_beir, versions  # noqa: E402

CACHE = DATA / "cache"
VALIDATION = [("scifact", "train"), ("nfcorpus", "dev")]
POOL = 1000          # ranked-list length kept per retriever in the signal cache
CE_POOL = 100        # control top-N scored by each cross-encoder variant

CE_VARIANTS = {
    # name: (model id, max_length tokens, document text format)
    "minilm6-512": ("cross-encoder/ms-marco-MiniLM-L-6-v2", 512, "title_abstract"),
    "minilm6-256": ("cross-encoder/ms-marco-MiniLM-L-6-v2", 256, "title_abstract"),
    "minilm6-title": ("cross-encoder/ms-marco-MiniLM-L-6-v2", 512, "title"),
    "minilm12-512": ("cross-encoder/ms-marco-MiniLM-L-12-v2", 512, "title_abstract"),
    "medcpt-512": ("ncbi/MedCPT-Cross-Encoder", 512, "title_abstract"),
}
# Pinned revisions where the hub's default branch is not what we validated. MedCPT: the model card's
# commit with pytorch_model.bin (public-domain licence, NCBI/NLM); loading it this way avoids fetching a
# separately converted safetensors file, which is where the Phase 3.1 download stalled.
CE_REVISIONS = {"ncbi/MedCPT-Cross-Encoder": "71caf65d4927987813984f54c284405a13fcca49"}


def load_ce(model_id, device, max_len):
    from sentence_transformers import CrossEncoder
    rev = CE_REVISIONS.get(model_id)
    kw = {"revision": rev, "model_kwargs": {"use_safetensors": False}} if rev else {}
    return CrossEncoder(model_id, device=device, max_length=max_len, **kw), rev


# ---------------------------------------------------------------------------------------------
# Signal cache
def _sig_path(ds, split, tag="default"):
    return CACHE / f"{ds}-{split}-signals-{tag}.json"


def sparse_rankings(docs, queries, *, field_weights=None, k1=1.2, b=0.75, pool=POOL):
    index = BM25FIndex(docs, field_weights=field_weights, k1=k1, b=b)
    out = {}
    for qid, text in queries.items():
        terms = {t: 1.0 for t in dict.fromkeys(analyze(text))}
        hits = sorted(index.score_terms(terms).values(), key=lambda h: (-h.score, h.index))[:pool]
        out[qid] = [[docs[h.index].id, round(h.score, 6)] for h in hits]
    return out


def dense_rankings(docs, queries, *, device="cpu", pool=POOL):
    import numpy as np
    from app.adaptive.dense import EmbeddingCache, embed_documents, load_encoder
    from app.database.connection import connect
    enc, st = load_encoder(device=device)
    if enc is None:
        raise SystemExit(f"dense model unavailable: {st.status}")
    conn = connect(str(DATA / "embeddings.db"))
    conn.execute(EmbeddingCache.DDL)
    vecs = np.asarray(embed_documents(enc, [d.dense_text() for d in docs], EmbeddingCache(conn)), dtype=np.float32)
    qids = list(queries)
    qv = np.asarray(enc.encode([queries[q] for q in qids], kind="query"), dtype=np.float32)
    out = {}
    for qid, v in zip(qids, qv):
        s = vecs @ v
        top = np.argpartition(-s, pool - 1)[:pool]
        order = sorted(top.tolist(), key=lambda i: (-s[i], i))
        out[qid] = [[docs[i].id, round(float(s[i]), 6)] for i in order]
    return out, st.as_dict()


def cmd_signals(args):
    CACHE.mkdir(parents=True, exist_ok=True)
    for ds, split in VALIDATION:
        docs, queries, qrels = load_beir(ds, split)
        path = _sig_path(ds, split)
        if path.exists() and not args.force:
            print(f"{path.name} exists", flush=True)
            continue
        t = time.perf_counter()
        sp = sparse_rankings(docs, queries)
        dn, model = dense_rankings(docs, queries, device=args.device)
        path.write_text(json.dumps({"sparse": sp, "dense": dn, "dense_model": model,
                                    "bm25f": {"k1": 1.2, "b": 0.75, "field_weights": DEFAULT_FIELD_WEIGHTS}}))
        print(f"{ds}/{split}: {len(queries)} queries, signals in {time.perf_counter() - t:.1f}s", flush=True)


def load_signals(ds, split):
    return json.loads(_sig_path(ds, split).read_text())


# ---------------------------------------------------------------------------------------------
# Fusion and reranking (pure functions over cached rankings)
def rrf(lists: dict[str, list], weights: dict[str, float], *, k: int = 60, depth: int = 100) -> list[tuple[str, float]]:
    acc: dict[str, float] = {}
    first: dict[str, tuple] = {}
    for n, lst in lists.items():
        w = weights.get(n, 0.0)
        if w <= 0:
            continue
        for r, (d, _) in enumerate(lst[:depth], 1):
            acc[d] = acc.get(d, 0.0) + w / (k + r)
            first.setdefault(d, (r, n))
    return sorted(acc.items(), key=lambda x: (-x[1], first[x[0]], x[0]))


def norm_fusion(lists, weights, *, method="minmax", depth=100):
    """CombSUM over per-list normalised scores (missing = list minimum after normalisation, i.e. 0)."""
    acc: dict[str, float] = {}
    for n, lst in lists.items():
        w = weights.get(n, 0.0)
        top = lst[:depth]
        if w <= 0 or not top:
            continue
        vals = [s for _, s in top]
        if method == "minmax":
            lo, hi = min(vals), max(vals)
            f = (lambda s: (s - lo) / (hi - lo)) if hi > lo else (lambda s: 1.0)
        else:
            mu, sd = statistics.fmean(vals), statistics.pstdev(vals) or 1.0
            f = lambda s: (s - mu) / sd
            low = min(f(s) for s in vals)
            f0 = f
            f = lambda s: f0(s) - low  # shift so a missing document contributes 0
        for d, s in top:
            acc[d] = acc.get(d, 0.0) + w * f(s)
    return sorted(acc.items(), key=lambda x: (-x[1], x[0]))


def _z(xs):
    mu, sd = statistics.fmean(xs), statistics.pstdev(xs) or 1.0
    return [(x - mu) / sd for x in xs]


def rerank(order: list[tuple[str, float]], ce: dict[str, float], *, depth: int, method: str = "replace",
           alpha: float = 1.0, k: int = 60, w_ce: float = 1.0) -> list[str]:
    """Reorder the top ``depth`` of a fused list.
    replace: CE logit only (Phase 3 behaviour); ties by fused rank.
    interp:  alpha·z(CE) + (1-alpha)·z(fused score) inside the head.
    rrf:     w_ce/(k+CE rank) + 1/(k+fused rank) inside the head."""
    head = [d for d, _ in order[:depth] if d in ce]
    if len(head) < min(depth, len(order)):  # candidates without a cached score: keep fused order
        head = [d for d, _ in order[:depth]]
        if any(d not in ce for d in head):
            raise KeyError("cross-encoder cache does not cover the head; rebuild with a deeper CE_POOL")
    tail = [d for d, _ in order[depth:]]
    fused_rank = {d: r for r, (d, _) in enumerate(order, 1)}
    if method == "replace":
        head.sort(key=lambda d: (-ce[d], fused_rank[d]))
    elif method == "interp":
        zc = dict(zip(head, _z([ce[d] for d in head])))
        fs = dict(order)
        zf = dict(zip(head, _z([fs[d] for d in head])))
        head.sort(key=lambda d: (-(alpha * zc[d] + (1 - alpha) * zf[d]), fused_rank[d]))
    elif method == "rrf":
        ce_rank = {d: r for r, d in enumerate(sorted(head, key=lambda d: (-ce[d], fused_rank[d])), 1)}
        head.sort(key=lambda d: (-(w_ce / (k + ce_rank[d]) + 1.0 / (k + fused_rank[d])), fused_rank[d]))
    else:
        raise ValueError(method)
    return head + tail


# ---------------------------------------------------------------------------------------------
# Cross-encoder cache
def _ce_path(ds, split, variant):
    return CACHE / f"{ds}-{split}-ce-{variant}.json"


def control_order(sig, qid):
    return rrf({"sparse": sig["sparse"][qid], "dense": sig["dense"][qid]}, {"sparse": 1.0, "dense": 1.0}, k=60, depth=100)


def cmd_ce(args):
    from sentence_transformers import CrossEncoder
    import torch
    from app.adaptive.dense import _hf_revision
    torch.manual_seed(SEED)
    model_id, max_len, fmt = CE_VARIANTS[args.variant]
    model, rev = load_ce(model_id, args.device, max_len)
    for ds, split in VALIDATION:
        path = _ce_path(ds, split, args.variant)
        if path.exists() and not args.force:
            print(f"{path.name} exists", flush=True)
            continue
        docs, queries, _ = load_beir(ds, split)
        by_id = {d.id: d for d in docs}
        sig = load_signals(ds, split)
        scores, t = {}, time.perf_counter()
        n_pairs = 0
        for qid, text in queries.items():
            head = [d for d, _ in control_order(sig, qid)[:args.pool]]
            texts = [(by_id[d].title if fmt == "title" else by_id[d].dense_text()) for d in head]
            out = model.predict([(text, x) for x in texts], batch_size=32, show_progress_bar=False)
            scores[qid] = {d: round(float(s), 5) for d, s in zip(head, out)}
            n_pairs += len(head)
            if len(scores) % 50 == 0:
                print(f"  {ds}/{split}: {len(scores)}/{len(queries)} queries, {n_pairs / (time.perf_counter() - t):.0f} pairs/s", flush=True)
        path.write_text(json.dumps({"model": model_id, "revision": rev or _hf_revision(model_id), "max_length": max_len,
                                    "format": fmt, "device": args.device, "pairs": n_pairs, "pool": args.pool,
                                    "seconds": round(time.perf_counter() - t, 1), "scores": scores}))
        print(f"{args.variant} {ds}/{split}: {n_pairs} pairs in {time.perf_counter() - t:.0f}s", flush=True)


def cmd_ce_extend(args):
    """Score the (query, document) pairs that a min-max CombSUM head of depth --pool needs but the cache
    (built on the RRF control's head) lacks, so CombSUM + cross-encoder runs under identical conditions.
    Added pairs are counted in the cache file under "extended_pairs"."""
    import torch
    torch.manual_seed(SEED)
    model_id, max_len, fmt = CE_VARIANTS[args.variant]
    model, _ = load_ce(model_id, args.device, max_len)
    for ds, split in VALIDATION:
        path = _ce_path(ds, split, args.variant)
        cache = json.loads(path.read_text())
        docs, queries, qrels = load_beir(ds, split)
        by_id = {d.id: d for d in docs}
        sp_lists = load_signals(ds, split)
        added, t = 0, time.perf_counter()
        for qid in qrels:
            lists = {"sparse": sp_lists["sparse"][qid], "dense": sp_lists["dense"][qid]}
            head = [d for d, _ in norm_fusion(lists, {"sparse": 1, "dense": 1}, method="minmax", depth=100)[:args.pool]]
            have = cache["scores"].setdefault(qid, {})
            missing = [d for d in head if d not in have]
            if missing:
                texts = [(by_id[d].title if fmt == "title" else by_id[d].dense_text()) for d in missing]
                out = model.predict([(queries[qid], x) for x in texts], batch_size=32, show_progress_bar=False)
                have.update({d: round(float(s), 5) for d, s in zip(missing, out)})
                added += len(missing)
        cache["extended_pairs"] = cache.get("extended_pairs", 0) + added
        path.write_text(json.dumps(cache))
        print(f"{args.variant} {ds}/{split}: added {added} pairs for the CombSUM head in {time.perf_counter() - t:.0f}s", flush=True)


def cmd_cost(args):
    """CPU cost of one cross-encoder: load time, peak resident memory, and per-query latency for reranking
    50 candidates (the default depth), over the first 60 SciFact-train queries (10 warm-up excluded).
    Run once per variant in a fresh process so peak memory is attributable."""
    import resource
    import torch
    torch.set_num_threads(int(os.getenv("NEURIR_TORCH_THREADS", "4")))
    model_id, max_len, fmt = CE_VARIANTS[args.variant]
    rss0 = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    t = time.perf_counter()
    model, rev = load_ce(model_id, "cpu", max_len)
    load_s = time.perf_counter() - t
    docs, queries, _ = load_beir("scifact", "train")
    by_id = {d.id: d for d in docs}
    sig = load_signals("scifact", "train")
    lat = []
    for n, (qid, text) in enumerate(list(queries.items())[:60]):
        texts = [by_id[d].dense_text() for d, _ in control_order(sig, qid)[:50]]
        t = time.perf_counter()
        model.predict([(text, x) for x in texts], batch_size=32, show_progress_bar=False)
        if n >= 10:
            lat.append((time.perf_counter() - t) * 1000)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # bytes on macOS
    lat.sort()
    out = {"variant": args.variant, "model": model_id, "revision": rev, "device": "cpu",
           "threads": torch.get_num_threads(), "load_s": round(load_s, 2), "peak_rss_mb": round(peak / 2**20, 1),
           "rss_before_load_mb": round(rss0 / 2**20, 1), "queries_timed": len(lat), "candidates": 50,
           "rerank_ms_p50": round(lat[len(lat) // 2], 1), "rerank_ms_p95": round(lat[int(0.95 * (len(lat) - 1))], 1)}
    path = CACHE / f"cost-{args.variant}.json"
    path.write_text(json.dumps(out))
    print(json.dumps(out), flush=True)


def cmd_agreement(args):
    """CPU vs accelerator agreement for one CE variant on a fixed sample of pairs."""
    from sentence_transformers import CrossEncoder
    model_id, max_len, fmt = CE_VARIANTS[args.variant]
    docs, queries, _ = load_beir("scifact", "train")
    by_id = {d.id: d for d in docs}
    sig = load_signals("scifact", "train")
    pairs = []
    for qid in list(queries)[:20]:
        for d, _ in control_order(sig, qid)[:10]:
            pairs.append((queries[qid], by_id[d].title if fmt == "title" else by_id[d].dense_text()))
    a = load_ce(model_id, "cpu", max_len)[0].predict(pairs, batch_size=32, show_progress_bar=False)
    b = load_ce(model_id, args.device, max_len)[0].predict(pairs, batch_size=32, show_progress_bar=False)
    diffs = [abs(float(x) - float(y)) for x, y in zip(a, b)]
    same_order = sum(1 for i in range(0, len(pairs), 10)
                     if sorted(range(10), key=lambda j: -a[i + j]) == sorted(range(10), key=lambda j: -b[i + j]))
    out = {"variant": args.variant, "pairs": len(pairs), "max_abs_diff": max(diffs), "mean_abs_diff": statistics.fmean(diffs),
           "queries_identical_top10_order": f"{same_order}/{len(pairs) // 10}", "device": args.device}
    print(json.dumps(out))
    (CACHE / f"agreement-{args.variant}.json").write_text(json.dumps(out))


# ---------------------------------------------------------------------------------------------
# Evaluation
def evaluate(ranked_by_q: dict[str, list[str]], qrels) -> dict:
    per_q = {q: query_metrics(ranked_by_q[q][:100], qrels[q]) for q in qrels}
    return {"metrics": aggregate(per_q), "per_query": {q: m["ndcg@10"] for q, m in per_q.items()}}


class Split:
    def __init__(self, ds, split):
        self.ds, self.split = ds, split
        self.docs, self.queries, self.qrels = load_beir(ds, split)
        self.sig = load_signals(ds, split)
        self.ce = {}
        for v in CE_VARIANTS:
            p = _ce_path(ds, split, v)
            if p.exists():
                self.ce[v] = json.loads(p.read_text())
        self.intents = {q: interpret(t).intent for q, t in self.queries.items()}

    def lists(self, qid):
        return {"sparse": self.sig["sparse"][qid], "dense": self.sig["dense"][qid]}


def run_config(sp: Split, cfg: dict) -> dict:
    ranked = {}
    for qid in sp.qrels:
        lists = cfg.get("lists_fn", sp.lists)(qid) if "lists_fn" in cfg else sp.lists(qid)
        if cfg.get("fusion", "rrf") == "rrf":
            order = rrf(lists, cfg.get("weights", {"sparse": 1, "dense": 1}), k=cfg.get("k", 60), depth=cfg.get("depth", 100))
        else:
            order = norm_fusion(lists, cfg.get("weights", {"sparse": 1, "dense": 1}), method=cfg["fusion"],
                                depth=cfg.get("depth", 100))
        ce_v = cfg.get("ce")
        gate = cfg.get("gate")
        if ce_v and (gate is None or gate(sp, qid)):
            ranked[qid] = rerank(order, sp.ce[ce_v]["scores"][qid], depth=cfg.get("ce_depth", 50),
                                 method=cfg.get("ce_method", "replace"), alpha=cfg.get("alpha", 1.0),
                                 w_ce=cfg.get("w_ce", 1.0))
        else:
            ranked[qid] = [d for d, _ in order]
    return evaluate(ranked, sp.qrels)


def compare(name_cfgs: list[tuple[str, dict]], splits: list[Split], control: str = "control") -> list[dict]:
    rows = []
    ctrl = {sp.ds: run_config(sp, dict(name_cfgs)[control]) for sp in splits}
    for name, cfg in name_cfgs:
        row = {"config": name}
        means = []
        for sp in splits:
            r = run_config(sp, cfg)
            m = r["metrics"]
            qs = list(sp.qrels)
            a = [r["per_query"][q] for q in qs]
            b = [ctrl[sp.ds]["per_query"][q] for q in qs]
            p = randomization_test(a, b, iterations=2000, seed=SEED) if name != control else None
            row[sp.ds] = {"ndcg@10": m["ndcg@10"], "recall@100": m["recall@100"], "mrr@10": m["mrr@10"],
                          "delta_vs_control": round(m["ndcg@10"] - ctrl[sp.ds]["metrics"]["ndcg@10"], 4), "p": p}
            means.append(m["ndcg@10"])
        row["mean_ndcg@10"] = round(statistics.fmean(means), 4)
        rows.append(row)
    return rows


def cmd_report(args):
    splits = [Split(ds, s) for ds, s in VALIDATION]
    ctrl = {"weights": {"sparse": 1, "dense": 1}, "k": 60, "depth": 100}
    sections = {}

    # WS1 — cross-encoder diagnosis ---------------------------------------------------------
    have = [v for v in CE_VARIANTS if all(v in sp.ce for sp in splits)]
    ws1 = [("control", ctrl)]
    for v in have:
        ws1.append((f"replace {v} @50", {**ctrl, "ce": v, "ce_depth": 50}))
        ws1.append((f"replace {v} @20", {**ctrl, "ce": v, "ce_depth": 20}))
    if "minilm6-512" in have:
        for d in (10, 30, 100):
            ws1.append((f"replace minilm6-512 @{d}", {**ctrl, "ce": "minilm6-512", "ce_depth": d}))
    for v in have:
        for a in (0.25, 0.5, 0.75):
            ws1.append((f"interp {v} a={a} @50", {**ctrl, "ce": v, "ce_depth": 50, "ce_method": "interp", "alpha": a}))
        ws1.append((f"rank-rrf {v} @50", {**ctrl, "ce": v, "ce_depth": 50, "ce_method": "rrf"}))
    sections["ws1_cross_encoder"] = compare(ws1, splits)

    # Phase 3.2: cross-encoder on top of min-max CombSUM (needs `ce-extend` for that variant) ----------
    ws1b = [("control", ctrl), ("minmax CombSUM", {**ctrl, "fusion": "minmax"})]
    for v in have:
        if all(sp.ce[v].get("extended_pairs") is not None for sp in splits):
            ws1b.append((f"CombSUM + replace {v} @50", {**ctrl, "fusion": "minmax", "ce": v, "ce_depth": 50}))
            for a in (0.25, 0.5, 0.75):
                ws1b.append((f"CombSUM + interp {v} a={a} @50", {**ctrl, "fusion": "minmax", "ce": v, "ce_depth": 50,
                                                               "ce_method": "interp", "alpha": a}))
            ws1b.append((f"CombSUM + rank-rrf {v} @50", {**ctrl, "fusion": "minmax", "ce": v, "ce_depth": 50, "ce_method": "rrf"}))
    sections["ws1b_combsum_cross_encoder"] = compare(ws1b, splits)

    # Per-intent effect of the Phase 3 reranker (to judge gating) --------------------------
    per_intent = {}
    if "minilm6-512" in have:
        for sp in splits:
            base = run_config(sp, ctrl)["per_query"]
            rr = run_config(sp, {**ctrl, "ce": "minilm6-512", "ce_depth": 50})["per_query"]
            groups: dict[str, list[float]] = {}
            for q in sp.qrels:
                groups.setdefault(sp.intents[q], []).append(rr[q] - base[q])
            per_intent[sp.ds] = {k: {"n": len(v), "mean_delta": round(statistics.fmean(v), 4)} for k, v in sorted(groups.items())}
    sections["ws1_rerank_delta_by_intent"] = per_intent

    # WS3 — fusion, pools, normalisation ------------------------------------------------------
    ws3 = [("control", ctrl)]
    for k in (10, 20, 40, 100):
        ws3.append((f"rrf k={k}", {**ctrl, "k": k}))
    for ws, wd in ((0.5, 1), (0.75, 1), (1, 0.75), (1, 0.5), (1, 1.5), (1.5, 1)):
        ws3.append((f"weights sparse={ws} dense={wd}", {**ctrl, "weights": {"sparse": ws, "dense": wd}}))
    for depth in (20, 50, 200, 1000):
        ws3.append((f"pool depth={depth}", {**ctrl, "depth": depth}))
    for m in ("minmax", "zscore"):
        ws3.append((f"{m} CombSUM", {**ctrl, "fusion": m}))
    sections["ws3_fusion"] = compare(ws3, splits)

    # WS3 — BM25F parameters (sparse alone, then in the control hybrid) -----------------------
    bm = []
    variants = [("default (title 2, k1 1.2, b 0.75)", {}),
                ("title 1", {"field_weights": {**DEFAULT_FIELD_WEIGHTS, "title": 1.0}}),
                ("title 3", {"field_weights": {**DEFAULT_FIELD_WEIGHTS, "title": 3.0}}),
                ("k1 0.9", {"k1": 0.9}), ("k1 1.5", {"k1": 1.5}), ("b 0.5", {"b": 0.5}), ("b 0.9", {"b": 0.9})]
    for name, kw in variants:
        row = {"config": name}
        for sp in splits:
            sr = sparse_rankings(sp.docs, {q: sp.queries[q] for q in sp.qrels}, pool=100, **kw)
            alone = evaluate({q: [d for d, _ in sr[q]] for q in sp.qrels}, sp.qrels)["metrics"]["ndcg@10"]
            hyb = evaluate({q: [d for d, _ in rrf({"sparse": sr[q], "dense": sp.sig["dense"][q]},
                                                  {"sparse": 1, "dense": 1})] for q in sp.qrels}, sp.qrels)["metrics"]["ndcg@10"]
            row[sp.ds] = {"bm25f_ndcg@10": alone, "hybrid_ndcg@10": hyb}
        row["mean_hybrid_ndcg@10"] = round(statistics.fmean(row[sp.ds]["hybrid_ndcg@10"] for sp in splits), 4)
        bm.append(row)
    sections["ws3_bm25f"] = bm

    out = {"created": dt.datetime.now().isoformat(timespec="seconds"), "splits": [f"{d}/{s}" for d, s in VALIDATION],
           "queries": {sp.ds: len(sp.qrels) for sp in splits}, "seed": SEED, "significance": "paired randomisation, 2000 permutations",
           "ce_variants": {v: {k: sp.ce[v].get(k, CE_POOL if k == "pool" else None) for k in ("model", "revision", "max_length", "format", "device", "pairs", "seconds", "pool")}
                           for v in have for sp in splits[:1]},
           "dense_model": splits[0].sig["dense_model"], "environment": versions(), "sections": sections,
           "ce_cost": {f.stem[5:]: json.loads(f.read_text()) for f in sorted(CACHE.glob("cost-*.json"))},
           "ce_agreement": {f.stem[10:]: json.loads(f.read_text()) for f in sorted(CACHE.glob("agreement-*.json"))}}
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{args.out}.json").write_text(json.dumps(out, indent=1))
    print(render_md(out))
    (RESULTS / f"{args.out}.md").write_text(render_md(out))


def render_md(out) -> str:
    ds = [s.split("/")[0] for s in out["splits"]]
    L = [f"# Validation experiments ({', '.join(out['splits'])})", "",
         f"Validation splits only; test splits were not read. Queries: {out['queries']}. "
         f"Control = hybrid BM25F + bge-small, RRF k=60, weights 1:1, pool 100. p = paired randomisation test vs control "
         f"(2,000 permutations, seed {out['seed']}). Generated {out['created']} by `eval/benchmark/experiments.py`.", ""]
    for key, title in (("ws1_cross_encoder", "Cross-encoder configurations"),
                       ("ws1b_combsum_cross_encoder", "Cross-encoder on min-max CombSUM (Phase 3.2)"),
                       ("ws3_fusion", "Fusion, pool and normalisation")):
        if key not in out["sections"]:
            continue
        L += [f"## {title}", "", "| Config | " + " | ".join(f"{d} nDCG@10 (Δ, p)" for d in ds) + " | mean nDCG@10 |",
              "|---|" + "---|" * len(ds) + "---|"]
        for r in out["sections"][key]:
            cells = []
            for d in ds:
                c = r[d]
                cells.append(f"{c['ndcg@10']:.4f}" + ("" if c["p"] is None else f" ({c['delta_vs_control']:+.4f}, {c['p']:.3f})"))
            L.append(f"| {r['config']} | " + " | ".join(cells) + f" | {r['mean_ndcg@10']:.4f} |")
        L.append("")
    L += ["## Phase 3 reranker (MiniLM-L6, @50, replace): mean nDCG@10 change by detected intent", ""]
    for d, groups in out["sections"]["ws1_rerank_delta_by_intent"].items():
        L.append(f"- **{d}**: " + "; ".join(f"{k} n={v['n']} Δ={v['mean_delta']:+.4f}" for k, v in groups.items()))
    L += ["", "## BM25F parameters", "", "| Variant | " + " | ".join(f"{d} BM25F / hybrid" for d in ds) + " | mean hybrid |",
          "|---|" + "---|" * len(ds) + "---|"]
    for r in out["sections"]["ws3_bm25f"]:
        L.append(f"| {r['config']} | " + " | ".join(f"{r[d]['bm25f_ndcg@10']:.4f} / {r[d]['hybrid_ndcg@10']:.4f}" for d in ds)
                 + f" | {r['mean_hybrid_ndcg@10']:.4f} |")
    L += ["", "## Cross-encoder variants", "", "```json", json.dumps(out["ce_variants"], indent=1), "```", ""]
    if out.get("ce_cost"):
        L += ["## Cross-encoder cost (CPU)", "", "| Variant | Model | Load s | Peak RSS MB | Rerank 50 p50 ms | p95 ms |", "|---|---|---|---|---|---|"]
        for v, c in out["ce_cost"].items():
            L.append(f"| {v} | {c['model']} | {c['load_s']} | {c['peak_rss_mb']} | {c['rerank_ms_p50']} | {c['rerank_ms_p95']} |")
        L.append("")
    if out.get("ce_agreement"):
        L += ["## CPU vs accelerator score agreement", "", "| Variant | Pairs | Max abs diff | Identical top-10 order |", "|---|---|---|---|"]
        for v, c in out["ce_agreement"].items():
            L.append(f"| {v} | {c['pairs']} | {c['max_abs_diff']:.2e} | {c['queries_identical_top10_order']} |")
        L.append("")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("signals"); s.add_argument("--device", default="cpu"); s.add_argument("--force", action="store_true")
    c = sub.add_parser("ce"); c.add_argument("--variant", required=True, choices=list(CE_VARIANTS))
    c.add_argument("--device", default="cpu"); c.add_argument("--force", action="store_true")
    c.add_argument("--pool", type=int, default=CE_POOL, help="control top-N to score (depth experiments need 100)")
    g = sub.add_parser("agreement"); g.add_argument("--variant", default="minilm6-512"); g.add_argument("--device", default="mps")
    x = sub.add_parser("ce-extend"); x.add_argument("--variant", required=True, choices=list(CE_VARIANTS))
    x.add_argument("--device", default="mps"); x.add_argument("--pool", type=int, default=50)
    k = sub.add_parser("cost"); k.add_argument("--variant", required=True, choices=list(CE_VARIANTS))
    r = sub.add_parser("report")
    r.add_argument("--out", default="phase3_1-validation", help="result file stem (Phase 3.2: phase3_2-validation)")
    args = ap.parse_args(argv)
    {"signals": cmd_signals, "ce": cmd_ce, "agreement": cmd_agreement, "cost": cmd_cost, "report": cmd_report, "ce-extend": cmd_ce_extend}[args.cmd](args)


if __name__ == "__main__":
    main()
