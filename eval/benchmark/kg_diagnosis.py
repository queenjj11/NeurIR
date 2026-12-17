"""Why does adaptive + knowledge graph lose to adaptive once reranking is off?  VALIDATION ONLY.

    .venv/bin/python eval/benchmark/kg_diagnosis.py

Runs on BEIR SciFact **train** queries (the corpus and graph are the same as for test).
Compares adaptive without the graph, adaptive with the graph as shipped, and variants that
switch off one graph component at a time, so the harmful component can be identified on
validation data. Writes eval/results/phase3_1-kg-diagnosis.{json,md}.
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import app.adaptive.router as router  # noqa: E402
from app.adaptive.dense import EmbeddingCache, load_encoder  # noqa: E402
from app.adaptive.documents import Document  # noqa: E402
from app.adaptive.evaluation import aggregate, query_metrics, randomization_test  # noqa: E402
from app.adaptive.pipeline import RetrievalEngine  # noqa: E402
from app.database.connection import connect  # noqa: E402
from run_benchmark import DATA, RESULTS, SEED, attach_graph_nodes, build_graph, load_beir  # noqa: E402


def main():
    docs, queries, qrels = load_beir("scifact", "train")
    enc, st = load_encoder(device="cpu")
    cache_conn = connect(str(DATA / "embeddings.db"))
    cache_conn.execute(EmbeddingCache.DDL)
    plain = RetrievalEngine(docs, encoder=enc, encoder_status=st, embedding_cache=EmbeddingCache(cache_conn))
    plain.dense_index()
    gpath, _ = build_graph("scifact", docs)
    kg_docs = [Document(id=d.id, title=d.title, abstract=d.abstract) for d in docs]
    attach_graph_nodes(kg_docs, gpath)
    kg = RetrievalEngine(kg_docs, encoder=enc, encoder_status=st, graph_conn=connect(gpath),
                         embedding_cache=EmbeddingCache(cache_conn))
    kg._dense = plain._dense

    def run(engine, graph, **kw):
        per_q, stats = {}, {"graph_executed": 0, "graph_top1": 0, "graph_expansion": 0}
        for qid, text in queries.items():
            r = engine.run(text, mode="adaptive", graph=graph, limit=100, apply_temporal_filter=False, **kw)
            per_q[qid] = query_metrics([x.doc_id for x in r.results], qrels[qid])
            stats["graph_executed"] += any(s.name == "graph_signals" and s.executed for s in r.stages)
            stats["graph_top1"] += bool(r.results and "graph" in r.results[0].retrieved_by)
            stats["graph_expansion"] += any(e.kind == "graph_concept" for e in r.expansion.expansions)
        return per_q, stats

    variants = {}
    variants["adaptive (no graph)"] = run(plain, False)
    variants["adaptive + graph (as shipped)"] = run(kg, True)
    saved = router.GRAPH_WEIGHT_BACKGROUND
    router.GRAPH_WEIGHT_BACKGROUND = 0.0
    variants["graph, background list weight 0"] = run(kg, True)
    router.GRAPH_WEIGHT_BACKGROUND = saved
    saved_t = router.GRAPH_WEIGHT_TARGETED
    router.GRAPH_WEIGHT_BACKGROUND, router.GRAPH_WEIGHT_TARGETED = 0.0, 0.0
    variants["graph lists off (graph expansion only)"] = run(kg, True)
    router.GRAPH_WEIGHT_BACKGROUND, router.GRAPH_WEIGHT_TARGETED = saved, saved_t
    import app.adaptive.pipeline as pipeline
    original = pipeline.select_strategy

    def no_graph_expansion(*a, **k):
        s = original(*a, **k)
        s.expansion_kinds = [x for x in s.expansion_kinds if x != "graph_concept"]
        return s
    pipeline.select_strategy = no_graph_expansion
    variants["graph lists on, graph-concept expansion off"] = run(kg, True)
    pipeline.select_strategy = original
    variants["graph, background weight 0.1"] = (lambda: (setattr(router, "GRAPH_WEIGHT_BACKGROUND", 0.1), run(kg, True))[1])()
    router.GRAPH_WEIGHT_BACKGROUND = saved

    qids = list(queries)
    base = [variants["adaptive (no graph)"][0][q]["ndcg@10"] for q in qids]
    res = {"split": "scifact/train", "queries": len(qids), "seed": SEED, "variants": {}}
    for name, (pq, stats) in variants.items():
        m = aggregate(pq)
        a = [pq[q]["ndcg@10"] for q in qids]
        res["variants"][name] = {"ndcg@10": m["ndcg@10"], "mrr@10": m["mrr@10"], "recall@10": m["recall@10"],
                                 "delta_vs_no_graph": round(statistics.fmean(a) - statistics.fmean(base), 4),
                                 "p": round(randomization_test(a, base, seed=SEED, iterations=2000), 4), **stats}
    (RESULTS / "phase3_1-kg-diagnosis.json").write_text(json.dumps(res, indent=1))
    L = ["# Knowledge-graph signals without reranking (SciFact train, validation only)", "",
         f"{len(qids)} queries. p = paired randomisation test vs adaptive without the graph (2,000 permutations, seed 42).", "",
         "| Variant | nDCG@10 | Δ vs no graph (p) | MRR@10 | R@10 | graph ran | graph doc at rank 1 | graph expansion |", "|---|---|---|---|---|---|---|---|"]
    for name, v in res["variants"].items():
        L.append(f"| {name} | {v['ndcg@10']:.4f} | {v['delta_vs_no_graph']:+.4f} ({v['p']:.3f}) | {v['mrr@10']:.4f} | "
                 f"{v['recall@10']:.4f} | {v['graph_executed']} | {v['graph_top1']} | {v['graph_expansion']} |")
    (RESULTS / "phase3_1-kg-diagnosis.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
