"""Phase 3.2: CombSUM inside adaptive retrieval, and the NFCorpus adaptive-vs-hybrid gap.  VALIDATION ONLY.

    .venv/bin/python eval/benchmark/adaptive_validation.py

Runs the real pipeline (BM25F + bge-small, exact dense search, no reranking) on BEIR SciFact
**train** and NFCorpus **dev**. Test splits are never read. Each variant changes one thing
against adaptive as shipped after Phase 3.1, so a difference can be attributed:

  systems   hybrid, hybrid_combsum, adaptive (RRF), adaptive_combsum, and on SciFact (the only
            corpus with a knowledge graph) adaptive + targeted graph with RRF or CombSUM
  ablations expansion off, query rewrite off (retrieval text = the raw query), strategy weights
            forced to sparse 1 : dense 1, known_item routing off (title-like queries treated as
            hybrid_default), and all three of these together

Reported per split: nDCG@10, R@10, P@10, MRR@10, R@100 (candidate recall), mean per-query
latency; paired randomisation tests (2,000 permutations, seed 42) against hybrid and against
adaptive; and a per-intent and per-strategy breakdown. Writes eval/results/phase3_2-adaptive-validation.{json,md}.
"""
from __future__ import annotations

import collections
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import app.adaptive.pipeline as pipeline  # noqa: E402
from app.adaptive.dense import EmbeddingCache, load_encoder  # noqa: E402
from app.adaptive.documents import Document  # noqa: E402
from app.adaptive.evaluation import aggregate, query_metrics, randomization_test  # noqa: E402
from app.adaptive.pipeline import RetrievalEngine  # noqa: E402
from app.adaptive.understanding import interpret  # noqa: E402
from app.database.connection import connect  # noqa: E402
from run_benchmark import DATA, RESULTS, SEED, attach_graph_nodes, build_graph, load_beir  # noqa: E402

SPLITS = [("scifact", "train"), ("nfcorpus", "dev")]
ORIGINAL_SELECT = pipeline.select_strategy


def strategy_patch(*, expansion=None, equal_weights=False, no_known_item=False):
    def select(interp, **kw):
        if no_known_item and interp.intent == "known_item" and not interp.identifiers:
            interp = interp.model_copy(update={"intent": "exploratory"})
        s = ORIGINAL_SELECT(interp, **kw)
        if expansion is False:
            s.expansion = False
        if equal_weights:
            for k in ("sparse", "dense"):
                if k in s.weights:
                    s.weights[k] = 1.0
        return s
    return select


VARIANTS = {
    # name: (mode, run kwargs, strategy patch kwargs or None, rewrite_off, graph)
    "hybrid": ("hybrid", {}, None, False, False),
    "hybrid_combsum": ("hybrid", {"fusion": "combsum_minmax"}, None, False, False),
    "adaptive": ("adaptive", {}, None, False, False),
    "adaptive_combsum": ("adaptive", {"fusion": "combsum_minmax"}, None, False, False),
    "adaptive_graph": ("adaptive", {}, None, False, True),
    "adaptive_combsum_graph": ("adaptive", {"fusion": "combsum_minmax"}, None, False, True),
    "ablate: expansion off": ("adaptive", {}, {"expansion": False}, False, False),
    "ablate: query rewrite off": ("adaptive", {}, None, True, False),
    "ablate: weights 1:1": ("adaptive", {}, {"equal_weights": True}, False, False),
    "ablate: known_item routing off": ("adaptive", {}, {"no_known_item": True}, False, False),
    "ablate: all three off": ("adaptive", {}, {"expansion": False, "equal_weights": True, "no_known_item": True}, True, False),
}


def run_variant(engine, queries, qrels, mode, kw, patch, rewrite_off, graph):
    pipeline.select_strategy = strategy_patch(**patch) if patch else ORIGINAL_SELECT
    per_q, meta, ms = {}, {}, []
    try:
        for qid, text in queries.items():
            interp = None
            if rewrite_off:
                interp = interpret(text)
                interp = interp.model_copy(update={"retrieval_text": text})
            t = time.perf_counter()
            r = engine.run(text, mode=mode, graph=graph, limit=100, apply_temporal_filter=False, interpretation=interp, **kw)
            ms.append((time.perf_counter() - t) * 1000)
            per_q[qid] = query_metrics([x.doc_id for x in r.results], qrels[qid])
            exp = [e for e in r.expansion.expansions]
            meta[qid] = {"intent": r.interpretation.intent, "strategy": r.strategy.name,
                         "rewritten": r.interpretation.retrieval_text.strip() != text.strip(),
                         "expansions": len(exp), "graph": any(s.name == "graph_signals" and s.executed for s in r.stages)}
    finally:
        pipeline.select_strategy = ORIGINAL_SELECT
    return per_q, meta, ms


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="run only these variants (hybrid and adaptive are always run as baselines)")
    ap.add_argument("--tag", default="", help="suffix for the result files, e.g. 'final'")
    args = ap.parse_args()
    variants = {k: v for k, v in VARIANTS.items() if not args.only or k in args.only or k in ("hybrid", "adaptive")}
    enc, st = load_encoder(device="cpu")
    cache_conn = connect(str(DATA / "embeddings.db"))
    cache_conn.execute(EmbeddingCache.DDL)
    out = {"protocol": "validation only (SciFact train, NFCorpus dev); no reranking; exact dense search; temporal filter off",
           "dense_model": st.as_dict(), "seed": SEED, "splits": {}}
    for ds, split in SPLITS:
        docs, queries, qrels = load_beir(ds, split)
        queries = {q: t for q, t in queries.items() if q in qrels}
        engine = RetrievalEngine(docs, encoder=enc, encoder_status=st, embedding_cache=EmbeddingCache(cache_conn))
        engine.dense_index()
        kg = None
        if ds == "scifact":
            gpath, _ = build_graph(ds, docs)
            kg_docs = [Document(id=d.id, title=d.title, abstract=d.abstract) for d in docs]
            attach_graph_nodes(kg_docs, gpath)
            kg = RetrievalEngine(kg_docs, encoder=enc, encoder_status=st, graph_conn=connect(gpath),
                                 embedding_cache=EmbeddingCache(cache_conn))
            kg._dense = engine._dense
        res, per = {}, {}
        for name, (mode, kw, patch, rw, graph) in variants.items():
            if graph and kg is None:
                continue
            pq, meta, ms = run_variant(kg if graph else engine, queries, qrels, mode, kw, patch, rw, graph)
            per[name] = (pq, meta)
            m = aggregate(pq)
            res[name] = {k: m[k] for k in ("ndcg@10", "recall@10", "p@10", "mrr@10", "recall@100")}
            res[name]["mean_ms"] = round(statistics.fmean(ms), 1)
            print(ds, name, json.dumps(res[name]), flush=True)
        qids = list(queries)
        for name in res:
            a = [per[name][0][q]["ndcg@10"] for q in qids]
            for base in ("hybrid", "adaptive"):
                if name == base:
                    continue
                b = [per[base][0][q]["ndcg@10"] for q in qids]
                res[name][f"vs_{base}"] = {"delta": round(statistics.fmean(a) - statistics.fmean(b), 4),
                                           "p": round(randomization_test(a, b, seed=SEED, iterations=2000), 4)}
        # Per-intent / per-strategy breakdown of adaptive vs hybrid and adaptive_combsum vs adaptive.
        meta = per["adaptive"][1]
        f_ = lambda n, qs: round(statistics.fmean(per[n][0][q]["ndcg@10"] for q in qs), 4) if n in per else None
        groups = collections.defaultdict(list)
        for q in qids:
            groups[("intent", meta[q]["intent"])].append(q)
            groups[("strategy", meta[q]["strategy"])].append(q)
        breakdown = {}
        for (kind, g), qs in sorted(groups.items()):
            breakdown[f"{kind}:{g}"] = {"n": len(qs), **{n: f_(n, qs) for n in ("hybrid", "hybrid_combsum", "adaptive", "adaptive_combsum")}}
        stats = {"queries": len(qids), "rewritten": sum(meta[q]["rewritten"] for q in qids),
                 "with_expansion": sum(meta[q]["expansions"] > 0 for q in qids),
                 "query_tokens_median": statistics.median(len(queries[q].split()) for q in qids)}
        out["splits"][f"{ds}/{split}"] = {"systems": res, "breakdown": breakdown, "query_stats": stats}
    out["variant_definitions_note"] = ("'adaptive' is the engine's current default; 'adaptive_combsum' forces CombSUM on every "
                                       "strategy. Since the Phase 3.2 default change, 'adaptive' = CombSUM for text strategies, "
                                       "RRF for identifier_lookup / known_item / author.") if args.tag else ""
    name = "phase3_2-adaptive-validation" + (f"-{args.tag}" if args.tag else "")
    (RESULTS / f"{name}.json").write_text(json.dumps(out, indent=1))
    write_md(out, name)


def write_md(out, name="phase3_2-adaptive-validation"):
    L = ["# Phase 3.2: adaptive fusion and the NFCorpus gap (validation only)", "", out["protocol"] + ". "
         "p = paired randomisation test on nDCG@10 (2,000 permutations, seed 42).", ""]
    for sp, r in out["splits"].items():
        s = r["query_stats"]
        L += [f"## {sp}", "", f"{s['queries']} queries, median {s['query_tokens_median']} tokens; understanding rewrote "
              f"{s['rewritten']}, expansion added terms to {s['with_expansion']}.", "",
              "| System | nDCG@10 | R@10 | P@10 | MRR@10 | R@100 | Δ vs hybrid (p) | Δ vs adaptive (p) | ms/query |",
              "|---|---|---|---|---|---|---|---|---|"]
        for n, v in r["systems"].items():
            f = lambda b: f"{v[b]['delta']:+.4f} ({v[b]['p']:.3f})" if b in v else "—"
            L.append(f"| {n} | {v['ndcg@10']:.4f} | {v['recall@10']:.4f} | {v['p@10']:.4f} | {v['mrr@10']:.4f} | "
                     f"{v['recall@100']:.4f} | {f('vs_hybrid')} | {f('vs_adaptive')} | {v['mean_ms']} |")
        L += ["", "Breakdown by adaptive's detected intent and chosen strategy (mean nDCG@10):", "",
              "| Group | n | hybrid | hybrid_combsum | adaptive | adaptive_combsum |", "|---|---|---|---|---|---|"]
        for g, v in r["breakdown"].items():
            c = lambda k: "—" if v.get(k) is None else f"{v[k]:.4f}"
            L.append(f"| {g} | {v['n']} | {c('hybrid')} | {c('hybrid_combsum')} | {c('adaptive')} | {c('adaptive_combsum')} |")
        L.append("")
    if out.get("variant_definitions_note"):
        L.insert(2, out["variant_definitions_note"] + "\n")
    (RESULTS / f"{name}.md").write_text("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
