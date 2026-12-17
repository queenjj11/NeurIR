"""Phase 3.2: where does adaptive lose candidate recall against hybrid on NFCorpus? VALIDATION ONLY (dev).

    .venv/bin/python eval/benchmark/nfcorpus_recall.py

Per query: R@100 of hybrid (RRF 1:1), adaptive as shipped, and adaptive with RRF forced (Phase 3.1).
Grouped by the strategy adaptive chose, with the list weights that strategy uses. Writes
eval/results/phase3_2-nfcorpus-recall.{json,md}.
"""
from __future__ import annotations

import collections
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.adaptive.dense import EmbeddingCache, load_encoder  # noqa: E402
from app.adaptive.evaluation import query_metrics, randomization_test  # noqa: E402
from app.adaptive.pipeline import RetrievalEngine  # noqa: E402
from app.database.connection import connect  # noqa: E402
from run_benchmark import DATA, RESULTS, SEED, load_beir  # noqa: E402


def main():
    docs, queries, qrels = load_beir("nfcorpus", "dev")
    queries = {q: t for q, t in queries.items() if q in qrels}
    enc, st = load_encoder(device="cpu")
    conn = connect(str(DATA / "embeddings.db"))
    conn.execute(EmbeddingCache.DDL)
    e = RetrievalEngine(docs, encoder=enc, encoder_status=st, embedding_cache=EmbeddingCache(conn))
    rows = {}
    for q, text in queries.items():
        h = e.run(text, mode="hybrid", limit=100, apply_temporal_filter=False)
        a = e.run(text, mode="adaptive", limit=100, apply_temporal_filter=False)
        r = e.run(text, mode="adaptive", limit=100, apply_temporal_filter=False, fusion="rrf")
        m = lambda run: query_metrics([x.doc_id for x in run.results], qrels[q])
        rows[q] = {"strategy": a.strategy.name, "weights": a.strategy.weights, "fusion": a.strategy.fusion,
                   **{f"{k}_{n}": m(run)[k] for n, run in (("hybrid", h), ("adaptive", a), ("adaptive_rrf", r))
                      for k in ("recall@100", "ndcg@10")}}
    groups = collections.defaultdict(list)
    for q, v in rows.items():
        groups[v["strategy"]].append(q)
    out = {"split": "nfcorpus/dev", "queries": len(rows), "groups": {}}
    for g, qs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        f = lambda k: round(statistics.fmean(rows[q][k] for q in qs), 4)
        out["groups"][g] = {"n": len(qs), "weights": rows[qs[0]]["weights"], "fusion": rows[qs[0]]["fusion"],
                            **{k: f(k) for k in ("recall@100_hybrid", "recall@100_adaptive_rrf", "recall@100_adaptive",
                                                  "ndcg@10_hybrid", "ndcg@10_adaptive_rrf", "ndcg@10_adaptive")}}
    qs = list(rows)
    for metric, name, base in (("ndcg@10", "adaptive", "adaptive_rrf"), ("ndcg@10", "adaptive", "hybrid"),
                               ("ndcg@10", "adaptive_rrf", "hybrid"),
                               ("recall@100", "adaptive_rrf", "hybrid"), ("recall@100", "adaptive", "hybrid")):
        x = [rows[q][f"{metric}_{name}"] for q in qs]
        y = [rows[q][f"{metric}_{base}"] for q in qs]
        out[f"{metric} {name} vs {base}"] = {"delta": round(statistics.fmean(x) - statistics.fmean(y), 4),
                                              "p": round(randomization_test(x, y, seed=SEED, iterations=2000), 4),
                                              "queries_lower": sum(a < b - 1e-9 for a, b in zip(x, y)),
                                              "queries_higher": sum(a > b + 1e-9 for a, b in zip(x, y))}
    (RESULTS / "phase3_2-nfcorpus-recall.json").write_text(json.dumps(out, indent=1))
    L = ["# Phase 3.2: NFCorpus dev candidate recall, adaptive vs hybrid (validation only)", "",
         "R@100 is the share of relevant documents in the top 100 (the candidate pool). adaptive_rrf = Phase 3.1 "
         "adaptive (RRF everywhere); adaptive = Phase 3.2 default. p = paired randomisation test (2,000, seed 42).", ""]
    for k in [k for k in out if " vs " in k]:
        v = out[k]
        L.append(f"- {k}: Δ {v['delta']:+.4f} (p={v['p']}); lower on {v['queries_lower']} queries, higher on {v['queries_higher']}")
    L += ["", "| Strategy | n | weights | fusion | R@100 hybrid | R@100 adaptive_rrf | R@100 adaptive | nDCG@10 hybrid | nDCG@10 adaptive_rrf | nDCG@10 adaptive |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for g, v in out["groups"].items():
        L.append(f"| {g} | {v['n']} | {v['weights']} | {v['fusion']} | {v['recall@100_hybrid']:.4f} | {v['recall@100_adaptive_rrf']:.4f} | "
                 f"{v['recall@100_adaptive']:.4f} | {v['ndcg@10_hybrid']:.4f} | {v['ndcg@10_adaptive_rrf']:.4f} | {v['ndcg@10_adaptive']:.4f} |")
    (RESULTS / "phase3_2-nfcorpus-recall.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
