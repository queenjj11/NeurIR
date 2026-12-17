"""Exact vs approximate (HNSW, hnswlib) dense retrieval.

    .venv/bin/python eval/benchmark/ann_eval.py

Quality is measured on REAL bge-small vectors of the BEIR corpora with validation queries
(SciFact train, NFCorpus dev): overlap of the HNSW top-k with the exact top-k, and dense
nDCG@10 / Recall@100 against the dataset qrels. Latency and memory are measured for the
search step only (query encoding is identical for both). A size sweep uses SYNTHETIC
random unit vectors, because no larger real corpus is embedded locally; it is used for
latency, build time and memory only, and its recall is a pessimistic bound (random
high-dimensional data has no cluster structure).
"""
from __future__ import annotations

import gc
import json
import os
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.adaptive.ann import HnswIndex  # noqa: E402
from app.adaptive.evaluation import aggregate, query_metrics  # noqa: E402
from run_benchmark import DATA, RESULTS, SEED, load_beir, versions  # noqa: E402


def _pct(xs, p):
    s = sorted(xs)
    return round(s[min(len(s) - 1, int(round(p * (len(s) - 1))))], 3)


def exact_search(mat, q, k):
    s = mat @ q
    top = np.argpartition(-s, k - 1)[:k]
    return top[np.argsort(-s[top], kind="stable")]


def real_corpus(ds, split, enc, cache):
    from app.adaptive.dense import embed_documents
    docs, queries, qrels = load_beir(ds, split)
    mat = np.asarray(embed_documents(enc, [d.dense_text() for d in docs], cache), dtype=np.float32)
    qids = list(qrels)
    qv = np.asarray(enc.encode([queries[q] for q in qids], kind="query"), dtype=np.float32)
    ids = [d.id for d in docs]
    out = {"documents": len(docs), "queries": len(qids)}
    exact_ms, ann_ms, ov10, ov100 = [], [], [], []
    ranked_exact, ranked_ann = {}, {}
    t = time.perf_counter()
    idx = HnswIndex.build(mat, ids, model_id="eval")
    out["hnsw_build_s"] = round(time.perf_counter() - t, 3)
    for qid, v in zip(qids, qv):
        t = time.perf_counter(); e = exact_search(mat, v, 100); exact_ms.append((time.perf_counter() - t) * 1000)
        t = time.perf_counter(); a = idx.search(v, 100); ann_ms.append((time.perf_counter() - t) * 1000)
        e_ids = [ids[i] for i in e]
        a_ids = [d for d, _ in a]
        ov10.append(len(set(e_ids[:10]) & set(a_ids[:10])) / 10)
        ov100.append(len(set(e_ids) & set(a_ids)) / 100)
        ranked_exact[qid], ranked_ann[qid] = e_ids, a_ids
    me = aggregate({q: query_metrics(ranked_exact[q], qrels[q]) for q in qids})
    ma = aggregate({q: query_metrics(ranked_ann[q], qrels[q]) for q in qids})
    out.update({"overlap@10": round(statistics.fmean(ov10), 4), "overlap@100": round(statistics.fmean(ov100), 4),
                "exact": {"ndcg@10": me["ndcg@10"], "recall@100": me["recall@100"],
                          "search_ms_p50": _pct(exact_ms, .5), "search_ms_p95": _pct(exact_ms, .95)},
                "hnsw": {"ndcg@10": ma["ndcg@10"], "recall@100": ma["recall@100"],
                         "search_ms_p50": _pct(ann_ms, .5), "search_ms_p95": _pct(ann_ms, .95)},
                "memory_bytes": {"exact_matrix": int(mat.nbytes), "hnsw_index_serialized": _index_bytes(idx)}})
    return out


def _index_bytes(idx) -> int:
    return idx.memory_bytes()


BUILD_THREADS = os.cpu_count() or 1


def synthetic_sweep(sizes, dim=384, n_queries=200):
    rng = np.random.default_rng(SEED)
    rows = []
    for n in sizes:
        mat = rng.standard_normal((n, dim), dtype=np.float32)
        mat /= np.linalg.norm(mat, axis=1, keepdims=True)
        qs = rng.standard_normal((n_queries, dim), dtype=np.float32)
        qs /= np.linalg.norm(qs, axis=1, keepdims=True)
        ids = [str(i) for i in range(n)]
        t = time.perf_counter()
        idx = HnswIndex.build(mat, ids, model_id="synthetic", threads=BUILD_THREADS)
        build = time.perf_counter() - t
        idx.index.set_num_threads(1)  # searches are measured single-threaded, as served
        e_ms, a_ms, ov = [], [], []
        for q in qs:
            t = time.perf_counter(); e = exact_search(mat, q, 10); e_ms.append((time.perf_counter() - t) * 1000)
            t = time.perf_counter(); a = idx.search(q, 10); a_ms.append((time.perf_counter() - t) * 1000)
            ov.append(len({str(i) for i in e} & {d for d, _ in a}) / 10)
        rows.append({"documents": n, "hnsw_build_s": round(build, 2), "exact_ms_p50": _pct(e_ms, .5), "exact_ms_p95": _pct(e_ms, .95),
                     "hnsw_ms_p50": _pct(a_ms, .5), "hnsw_ms_p95": _pct(a_ms, .95), "overlap@10_random_vectors": round(statistics.fmean(ov), 4),
                     "exact_matrix_mb": round(mat.nbytes / 2**20, 1), "hnsw_index_mb": round(_index_bytes(idx) / 2**20, 1)})
        print(rows[-1], flush=True)
        del idx, mat
        gc.collect()
    return rows


def main():
    from app.adaptive.dense import EmbeddingCache, load_encoder
    from app.database.connection import connect
    enc, st = load_encoder(device="cpu")
    conn = connect(str(DATA / "embeddings.db"))
    conn.execute(EmbeddingCache.DDL)
    cache = EmbeddingCache(conn)
    from importlib.metadata import version
    res = {"index": "hnswlib HNSW (M=32, efConstruction=200, efSearch=max(128,k), seed 42), inner product, 1 search thread",
           "hnswlib": version("hnswlib"), "dense_model": st.as_dict(), "environment": versions(), "seed": SEED,
           "threads": int(os.getenv("NEURIR_TORCH_THREADS", "4")), "sweep_build_threads": BUILD_THREADS, "real": {}}
    for ds, split in (("scifact", "train"), ("nfcorpus", "dev")):
        res["real"][f"{ds}/{split}"] = real_corpus(ds, split, enc, cache)
        print(ds, json.dumps(res["real"][f"{ds}/{split}"]), flush=True)
    res["synthetic_sweep"] = synthetic_sweep([10_000, 50_000, 200_000, 500_000])
    (RESULTS / "phase3_1-ann.json").write_text(json.dumps(res, indent=1))
    L = ["# Exact vs HNSW dense retrieval", "", res["index"] + f"; hnswlib {res['hnswlib']}; exact search = NumPy matrix product ({res['threads']} BLAS threads); Apple M3 CPU.",
         "Search step only (query encoding excluded). Validation splits only.", "",
         "## Real corpora (bge-small-en-v1.5 vectors)", "",
         "| Corpus | Docs | Overlap@10 | Overlap@100 | nDCG@10 exact / HNSW | R@100 exact / HNSW | p50 ms exact / HNSW | Build s | Memory exact / HNSW |",
         "|---|---|---|---|---|---|---|---|---|"]
    for k, r in res["real"].items():
        L.append(f"| {k} | {r['documents']} | {r['overlap@10']:.4f} | {r['overlap@100']:.4f} | {r['exact']['ndcg@10']:.4f} / {r['hnsw']['ndcg@10']:.4f} | "
                 f"{r['exact']['recall@100']:.4f} / {r['hnsw']['recall@100']:.4f} | {r['exact']['search_ms_p50']} / {r['hnsw']['search_ms_p50']} | "
                 f"{r['hnsw_build_s']} | {r['memory_bytes']['exact_matrix'] / 2**20:.1f} MB / {r['memory_bytes']['hnsw_index_serialized'] / 2**20:.1f} MB |")
    L += ["", f"## Size sweep (SYNTHETIC random unit vectors, 384-d; latency/memory only; built with {BUILD_THREADS} threads, searched with 1)", "",
          "| Docs | Build s | Exact p50 / p95 ms | HNSW p50 / p95 ms | Overlap@10 (random data) | Matrix MB | HNSW MB |", "|---|---|---|---|---|---|---|"]
    for r in res["synthetic_sweep"]:
        L.append(f"| {r['documents']:,} | {r['hnsw_build_s']} | {r['exact_ms_p50']} / {r['exact_ms_p95']} | {r['hnsw_ms_p50']} / {r['hnsw_ms_p95']} | "
                 f"{r['overlap@10_random_vectors']:.3f} | {r['exact_matrix_mb']} | {r['hnsw_index_mb']} |")
    (RESULTS / "phase3_1-ann.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
