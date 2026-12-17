"""Reproducible retrieval benchmark: seven systems on one BEIR dataset.

    python eval/benchmark/datasets.py download scifact
    python eval/benchmark/datasets.py metadata scifact      # only for the knowledge-graph system
    .venv/bin/python eval/benchmark/run_benchmark.py --dataset scifact --split test

Systems (all over the full corpus, same queries, same qrels):
  original_lexical  the pre-Phase-3 scorer, app.retrieval.lexical_components
  bm25f             BM25F sparse retrieval
  dense             bi-encoder only
  hybrid            sparse + dense, RRF
  hybrid_rerank     hybrid + cross-encoder over the top 50
  adaptive          router-selected strategy, expansion, rerank (no graph)
  adaptive_kg       adaptive + knowledge-graph signals (needs real metadata; SciFact only)

Relevance labels are the dataset's own qrels; nothing is labelled here. Summary JSON and
a Markdown report go to eval/results/; full run files go to eval/data/runs/ (git-ignored).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import random
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.adaptive.dense import EmbeddingCache, load_encoder  # noqa: E402
from app.adaptive.documents import Document  # noqa: E402
from app.adaptive.evaluation import aggregate, bootstrap_ci, latency_summary, query_metrics, randomization_test  # noqa: E402
from app.adaptive.pipeline import RetrievalEngine  # noqa: E402
from app.adaptive.rerank import load_reranker  # noqa: E402
from app.adaptive.sparse import DEFAULT_FIELD_WEIGHTS  # noqa: E402
from app.adaptive.text import ANALYZER_VERSION  # noqa: E402
from app.adaptive.understanding import UNDERSTANDING_VERSION  # noqa: E402
from app.adaptive.vocabulary import VOCABULARY_VERSION  # noqa: E402

DATA = ROOT / "eval" / "data"
RESULTS = ROOT / "eval" / "results"
ALL_SYSTEMS = ["original_lexical", "bm25f", "dense", "hybrid", "hybrid_combsum", "hybrid_rerank", "hybrid_rerank_best",
               "adaptive", "adaptive_rrf", "adaptive_kg", "adaptive_medcpt"]
# Frozen from validation only (eval/results/phase3_1-validation.md, SciFact train + NFCorpus dev) before any
# Phase 3.1 test-set run; recorded in eval/results/phase3_1-frozen.json.
BEST_RERANK = {"model": "cross-encoder/ms-marco-MiniLM-L-12-v2", "method": "interp", "alpha": 0.25, "depth": 50}
CE_SYSTEMS = ("hybrid_rerank", "hybrid_rerank_best")
# Phase 3.2 selection on validation (eval/results/phase3_2-ce-vs-combsum.json): MedCPT, replace, top 50,
# on adaptive (CombSUM for text strategies). Opt-in in the app because of its latency.
MEDCPT_RERANK = {"model": "ncbi/MedCPT-Cross-Encoder", "method": "replace", "depth": 50}
SEED = 42


def load_beir(name: str, split: str):
    base = DATA / name
    docs = []
    for line in (base / "corpus.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        docs.append(Document(id=str(r["_id"]), title=r.get("title") or "", abstract=r.get("text") or ""))
    queries = {}
    for line in (base / "queries.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        queries[str(r["_id"])] = r["text"]
    qrels: dict[str, dict[str, int]] = {}
    with (base / "qrels" / f"{split}.tsv").open(encoding="utf-8") as fh:
        next(fh)
        for line in fh:
            qid, did, score = line.rstrip("\n").split("\t")
            qrels.setdefault(qid, {})[did] = int(score)
    qrels = {q: r for q, r in qrels.items() if any(v > 0 for v in r.values()) and q in queries}
    return docs, {q: queries[q] for q in sorted(qrels, key=lambda x: (len(x), x))}, qrels


def build_graph(name: str, docs: list[Document]) -> tuple[str, dict]:
    """Phase 2 knowledge graph over the benchmark corpus from real metadata only."""
    from app.database import init_db
    from app.database.connection import connect
    from app.graph.builder import GraphBuilder
    from app.graph.gazetteer import GAZETTEER_VERSION, find_mentions
    from app.graph.records import AuthorInput, EntityInput, PaperRecord, PaperRef

    base = DATA / name
    path = base / "graph.db"
    s2_path, epmc_path = base / "s2_metadata.jsonl", base / "epmc_subjects.jsonl"
    if not s2_path.exists():
        raise SystemExit("run `python eval/benchmark/datasets.py metadata scifact` first")
    source_hash = hashlib.sha256(s2_path.read_bytes() + (epmc_path.read_bytes() if epmc_path.exists() else b"")).hexdigest()
    stamp = base / "graph.sha256"
    if path.exists() and stamp.exists() and stamp.read_text() == source_hash:
        return str(path), json.loads((base / "graph_stats.json").read_text())
    for p in (path, Path(str(path) + "-wal"), Path(str(path) + "-shm")):
        p.unlink(missing_ok=True)
    init_db(str(path))
    s2 = {}
    for line in s2_path.open(encoding="utf-8"):
        row = json.loads(line)
        s2[row["_id"]] = row.get("s2") or {}
    subjects = {}
    if epmc_path.exists():
        for line in epmc_path.open(encoding="utf-8"):
            row = json.loads(line)
            subjects[row["_id"]] = row
    in_corpus = {d.id for d in docs}
    stats = {"papers": 0, "with_s2_metadata": 0, "with_mesh_or_keywords": 0, "internal_citations": 0, "warnings": 0}
    conn = connect(str(path))
    builder = GraphBuilder(conn)
    for d in docs:
        meta = s2.get(d.id) or {}
        ext = meta.get("externalIds") or {}
        subj = subjects.get(d.id) or {}
        concepts = [EntityInput(name=m, evidence_type="source_metadata", extraction_method="europe_pmc:mesh")
                    for m in subj.get("mesh", [])[:40]]
        concepts += [EntityInput(name=k[:300], evidence_type="source_metadata", extraction_method="europe_pmc:keyword")
                     for k in subj.get("keywords", [])[:20] if k.strip()]
        text = f"{d.title}. {d.abstract}"
        mentions = {kind: [EntityInput(name=n, evidence_type="text_mention", evidence_text=s, extraction_method=GAZETTEER_VERSION)
                           for n, s in find_mentions(text, kind)] for kind in ("methodology", "dataset")}
        refs = [PaperRef(identifiers={"s2_corpus": str(r["corpusId"])}) for r in (meta.get("references") or [])
                if r and r.get("corpusId") and str(r["corpusId"]) in in_corpus and str(r["corpusId"]) != d.id]
        record = PaperRecord(
            source="Semantic Scholar", source_record_id=d.id, title=d.title or None, abstract=d.abstract or None,
            year=meta.get("year"), identifiers={"s2_corpus": d.id},
            authors=[AuthorInput(name=a["name"], identifiers={"s2_author": a["authorId"]} if a.get("authorId") else {})
                     for a in (meta.get("authors") or [])[:50] if a.get("name")],
            concepts=concepts, methodologies=mentions["methodology"], datasets=mentions["dataset"], references=refs)
        result = builder.ingest(record)
        conn.commit()
        stats["papers"] += 1
        stats["with_s2_metadata"] += bool(meta)
        stats["with_mesh_or_keywords"] += bool(concepts)
        stats["internal_citations"] += len(refs)
        stats["warnings"] += len(getattr(result, "warnings", []) or [])
    stats["edges_by_type"] = {r[0]: r[1] for r in conn.execute("SELECT edge_type, COUNT(*) FROM graph_edges GROUP BY edge_type")}
    conn.close()
    stamp.write_text(source_hash)
    (base / "graph_stats.json").write_text(json.dumps(stats, indent=2))
    return str(path), stats


def attach_graph_nodes(docs: list[Document], graph_path: str) -> int:
    from app.database.connection import connect
    conn = connect(graph_path)
    mapping = {v: f"paper:{p}" for p, v in conn.execute("SELECT paper_id, value FROM paper_identifiers WHERE scheme = 's2_corpus'")}
    conn.close()
    for d in docs:
        d.graph_node = mapping.get(d.id)
    return sum(1 for d in docs if d.graph_node)


def original_lexical_runner(docs: list[Document]):
    from app.retrieval import lexical_components
    from app.schemas import Paper
    papers = [Paper(id=d.id, title=d.title, abstract=d.abstract, source="Crossref", url=f"https://benchmark.invalid/{d.id}")
              for d in docs]

    def run(query: str, limit: int) -> list[str]:
        parts = lexical_components(query, papers)
        order = sorted(range(len(papers)), key=lambda i: (-parts[i]["score"], i))
        return [papers[i].id for i in order[:limit]]
    return run


def versions() -> dict:
    out = {"python": platform.python_version(), "platform": platform.platform(), "machine": platform.machine(),
           "processor": platform.processor()}
    for mod in ("torch", "transformers", "sentence_transformers", "numpy", "snowballstemmer"):
        try:
            from importlib.metadata import version
            out[mod] = version(mod.replace("_", "-"))
        except Exception:
            out[mod] = None
    try:
        out["git_commit"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        out["git_dirty"] = bool(subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
    except Exception:
        pass
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", default="scifact", choices=["scifact", "nfcorpus"])
    ap.add_argument("--split", default="test")
    ap.add_argument("--systems", default=",".join(ALL_SYSTEMS))
    ap.add_argument("--dense-model", default=None, help="default: NEURIR_ADAPTIVE_EMBEDDING_MODEL or BAAI/bge-small-en-v1.5")
    ap.add_argument("--cross-encoder", default=None, help="model for hybrid_rerank (Phase 3 replace reranking)")
    ap.add_argument("--rerank-depth", type=int, default=50)
    ap.add_argument("--depth", type=int, default=100, help="ranked list length scored (Recall@100, MAP@100)")
    ap.add_argument("--max-queries", type=int, default=None)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--medcpt-device", default="mps",
                    help="device for the MedCPT reranker only (CPU/MPS score agreement: eval/results/phase3_2-validation.md)")
    ap.add_argument("--tag", default="")
    args = ap.parse_args(argv)
    random.seed(SEED)
    try:
        import torch
        torch.manual_seed(SEED)
        torch.set_num_threads(int(os.getenv("NEURIR_TORCH_THREADS", "4")))
    except ImportError:
        pass

    systems = [s for s in args.systems.split(",") if s]
    docs, queries, qrels = load_beir(args.dataset, args.split)
    if args.max_queries:
        queries = dict(list(queries.items())[:args.max_queries])
    print(f"{args.dataset}/{args.split}: {len(docs)} documents, {len(queries)} judged queries", flush=True)

    need_dense = any(s in systems for s in ("dense", "hybrid", "hybrid_combsum", *CE_SYSTEMS, "adaptive", "adaptive_rrf", "adaptive_kg", "adaptive_medcpt"))
    encoder, enc_status = load_encoder(model=args.dense_model, device=args.device) if need_dense else (None, None)
    reranker, rr_status = load_reranker(model=args.cross_encoder, device=args.device) if "hybrid_rerank" in systems else (None, None)
    best_rr, best_status = (load_reranker(model=BEST_RERANK["model"], device=args.device)
                            if "hybrid_rerank_best" in systems else (None, None))
    med_rr, med_status = (load_reranker(model=MEDCPT_RERANK["model"], device=args.medcpt_device)
                          if "adaptive_medcpt" in systems else (None, None))
    for label, st in (("dense", enc_status), ("cross-encoder", rr_status), ("best cross-encoder", best_status),
                      ("MedCPT cross-encoder", med_status)):
        if st is not None and not st.available:
            raise SystemExit(f"{label} model unavailable: {st.status}. Install backend/requirements-neural.txt.")

    from app.database.connection import connect
    cache_conn = connect(str(DATA / "embeddings.db"))
    cache_conn.execute(EmbeddingCache.DDL)
    cache = EmbeddingCache(cache_conn)
    engine = RetrievalEngine(docs, encoder=encoder, encoder_status=enc_status, reranker=reranker,
                             reranker_status=rr_status, embedding_cache=cache)
    if need_dense:
        t = time.perf_counter()
        engine.dense_index()
        print(f"dense index ready in {time.perf_counter() - t:.1f}s (cache hits {cache.hits}, misses {cache.misses})", flush=True)

    graph_info = None
    kg_engine = None
    if "adaptive_kg" in systems:
        if args.dataset != "scifact":
            print("adaptive_kg skipped: no resolvable metadata for this dataset", flush=True)
            systems.remove("adaptive_kg")
        else:
            gpath, gstats = build_graph(args.dataset, docs)
            kg_docs = [Document(id=d.id, title=d.title, abstract=d.abstract) for d in docs]
            mapped = attach_graph_nodes(kg_docs, gpath)
            gconn = connect(gpath)
            kg_engine = RetrievalEngine(kg_docs, encoder=encoder, encoder_status=enc_status, reranker=reranker,
                                        reranker_status=rr_status, graph_conn=gconn, embedding_cache=cache)
            kg_engine._dense = engine._dense  # identical documents and model: reuse the index
            graph_info = {"path": str(Path(gpath).relative_to(ROOT)), "stats": gstats, "documents_mapped": mapped}

    best_engine = None
    if best_rr is not None:
        best_engine = RetrievalEngine(docs, encoder=encoder, encoder_status=enc_status, reranker=best_rr,
                                      reranker_status=best_status, embedding_cache=cache)
        best_engine._dense = engine._dense
    if med_rr is not None:
        med_engine = RetrievalEngine(docs, encoder=encoder, encoder_status=enc_status, reranker=med_rr,
                                     reranker_status=med_status, embedding_cache=cache)
        med_engine._dense = engine._dense
    runners = {}
    if "original_lexical" in systems:
        runners["original_lexical"] = (original_lexical_runner(docs), None)
    for name, mode in (("bm25f", "sparse"), ("dense", "dense"), ("hybrid", "hybrid"), ("hybrid_combsum", "hybrid"),
                       ("hybrid_rerank", "hybrid_rerank"), ("adaptive", "adaptive"), ("adaptive_rrf", "adaptive")):
        if name in systems:
            runners[name] = (engine, mode)
    if best_engine is not None:
        runners["hybrid_rerank_best"] = (best_engine, "hybrid_rerank")
    overrides = {"hybrid_combsum": {"fusion": "combsum_minmax"},
                 "adaptive_rrf": {"fusion": "rrf"},  # Phase 3.1 adaptive: RRF for every strategy
                 "hybrid_rerank_best": {"rerank_method": BEST_RERANK["method"], "rerank_alpha": BEST_RERANK["alpha"],
                                        "rerank_depth": BEST_RERANK["depth"]}}
    if kg_engine is not None:
        runners["adaptive_kg"] = (kg_engine, "adaptive")
    if med_rr is not None:
        runners["adaptive_medcpt"] = (med_engine, "adaptive")
        overrides["adaptive_medcpt"] = {"rerank": True, "rerank_method": MEDCPT_RERANK["method"],
                                        "rerank_depth": MEDCPT_RERANK["depth"]}

    per_system: dict[str, dict] = {}
    run_dir = DATA / "runs"
    run_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    for name, (runner, mode) in runners.items():
        per_query, latencies, strategies, fallbacks = {}, [], {}, {}
        run_lines = []
        t_sys = time.perf_counter()
        for qid, text in queries.items():
            t = time.perf_counter()
            if mode is None:
                ranked = runner(text, args.depth)
            else:
                kw = {"rerank_depth": args.rerank_depth, **overrides.get(name, {})}
                run = runner.run(text, mode=mode, graph=(name == "adaptive_kg"), limit=args.depth,
                                 apply_temporal_filter=False, **kw)
                ranked = [r.doc_id for r in run.results]
                strategies[run.strategy.name] = strategies.get(run.strategy.name, 0) + 1
                for f in run.fallbacks:
                    fallbacks[f] = fallbacks.get(f, 0) + 1
            latencies.append((time.perf_counter() - t) * 1000)
            per_query[qid] = query_metrics(ranked, qrels[qid])
            run_lines += [f"{qid} Q0 {d} {i} {args.depth - i + 1} {name}" for i, d in enumerate(ranked, 1)]
        (run_dir / f"{args.dataset}-{args.split}-{name}-{stamp}.trec").write_text("\n".join(run_lines) + "\n")
        per_system[name] = {"metrics": aggregate(per_query), "latency_ms": latency_summary(latencies),
                            "ndcg10_ci95": bootstrap_ci([m["ndcg@10"] for m in per_query.values()], seed=SEED),
                            "strategies": strategies, "fallbacks": fallbacks,
                            "wall_s": round(time.perf_counter() - t_sys, 1),
                            "per_query_ndcg@10": {q: round(m["ndcg@10"], 4) for q, m in per_query.items()}}
        m = per_system[name]["metrics"]
        print(f"{name:17} nDCG@10 {m['ndcg@10']:.4f}  R@100 {m['recall@100']:.4f}  MRR@10 {m['mrr@10']:.4f}  "
              f"p50 {per_system[name]['latency_ms']['p50']} ms  ({per_system[name]['wall_s']} s)", flush=True)

    qids = list(queries)
    tests = {}
    for base in ("bm25f", "hybrid", "hybrid_combsum", "hybrid_rerank", "adaptive"):
        if base not in per_system:
            continue
        b = [per_system[base]["per_query_ndcg@10"][q] for q in qids]
        for name in per_system:
            if name == base:
                continue
            a = [per_system[name]["per_query_ndcg@10"][q] for q in qids]
            tests[f"{name} vs {base}"] = {
                "delta_ndcg@10": round(sum(a) / len(a) - sum(b) / len(b), 4),
                "p_value": round(randomization_test(a, b, seed=SEED), 4),
                "wins": sum(x > y + 1e-9 for x, y in zip(a, b)), "losses": sum(y > x + 1e-9 for x, y in zip(a, b))}

    archive = DATA / f"{args.dataset}.zip"
    result = {
        "benchmark": f"BEIR {args.dataset}", "split": args.split, "queries": len(queries), "documents": len(docs),
        "created": dt.datetime.now().isoformat(timespec="seconds"), "seed": SEED,
        "dataset_sha256": hashlib.sha256(archive.read_bytes()).hexdigest() if archive.exists() else None,
        "settings": {"depth": args.depth, "rerank_depth": args.rerank_depth, "device": args.device,
                     "rrf_k": 60, "field_weights": DEFAULT_FIELD_WEIGHTS, "analyzer": ANALYZER_VERSION,
                     "vocabulary": VOCABULARY_VERSION, "understanding": UNDERSTANDING_VERSION,
                     "dense_index": "exact (NumPy matrix product); HNSW is optional and not used here",
                     "adaptive_rerank_default": False, "best_rerank": BEST_RERANK, "medcpt_rerank": {**MEDCPT_RERANK, "device": args.medcpt_device},
                     "hybrid_combsum": "min-max CombSUM of BM25F and dense top-100, weights 1:1",
                     "adaptive_fusion": "CombSUM (min-max) for text strategies, RRF for identifier_lookup/known_item/author "
                                        "(Phase 3.2 default); adaptive_rrf forces RRF everywhere (the Phase 3.1 default)",
                     "temporal_filter": "disabled (benchmark queries carry no dates)",
                     "metric_conventions": "trec_eval: linear gain nDCG, unjudged = non-relevant, queries with ≥1 relevant doc"},
        "models": {"dense": enc_status.as_dict() if enc_status else None,
                   "cross_encoder": rr_status.as_dict() if rr_status else None,
                   "best_cross_encoder": best_status.as_dict() if best_status else None,
                   "medcpt_cross_encoder": med_status.as_dict() if med_status else None},
        "environment": versions(), "knowledge_graph": graph_info,
        "systems": per_system, "significance": {"test": "two-sided paired randomisation, 10,000 permutations, nDCG@10",
                                                "comparisons": tests},
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"{args.dataset}-{args.split}{('-' + args.tag) if args.tag else ''}.json"
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False))
    write_report(result, out.with_suffix(".md"))
    print(f"wrote {out.relative_to(ROOT)} and {out.with_suffix('.md').relative_to(ROOT)}")


def write_report(r: dict, path: Path) -> None:
    lines = [f"# {r['benchmark']} ({r['split']}): retrieval comparison", "",
             f"{r['queries']} judged queries, {r['documents']} documents. Generated {r['created']} by "
             f"`eval/benchmark/run_benchmark.py`; numbers below are copied from the JSON beside this file.", "",
             "| System | nDCG@10 (95% CI) | Recall@10 | Recall@100 | P@10 | MRR@10 | MAP@100 | p50 ms | p95 ms |",
             "|---|---|---|---|---|---|---|---|---|"]
    for name, s in r["systems"].items():
        m, lat, ci = s["metrics"], s["latency_ms"], s["ndcg10_ci95"]
        lines.append(f"| {name} | {m['ndcg@10']:.4f} ({ci[0]:.3f}–{ci[1]:.3f}) | {m['recall@10']:.4f} | {m['recall@100']:.4f} | "
                     f"{m['p@10']:.4f} | {m['mrr@10']:.4f} | {m['map@100']:.4f} | {lat['p50']} | {lat['p95']} |")
    lines += ["", "## Paired significance (nDCG@10, two-sided randomisation test)", "",
              "| Comparison | Δ nDCG@10 | p | wins / losses |", "|---|---|---|---|"]
    for k, t in r["significance"]["comparisons"].items():
        lines.append(f"| {k} | {t['delta_ndcg@10']:+.4f} | {t['p_value']:.4f} | {t['wins']} / {t['losses']} |")
    adaptive = {n: s for n, s in r["systems"].items() if s.get("strategies")}
    if adaptive:
        lines += ["", "## Strategies selected and fallbacks", ""]
        for n, s in adaptive.items():
            lines.append(f"- **{n}**: strategies {s['strategies']}; fallbacks {s['fallbacks'] or 'none'}")
    lines += ["", "## Configuration", "", "```json",
              json.dumps({"settings": r["settings"], "models": r["models"], "environment": r["environment"],
                          "knowledge_graph": r["knowledge_graph"], "dataset_sha256": r["dataset_sha256"], "seed": r["seed"]},
                         indent=1, ensure_ascii=False), "```", ""]
    path.write_text("\n".join(lines))


if __name__ == "__main__":
    main()
