"""Phase 3.2: what do the targeted knowledge-graph modes add?  VALIDATION DATA ONLY (SciFact train).

    .venv/bin/python eval/benchmark/graph_eval.py

Two separate questions, kept apart in the report:

A. Exploration utility. Ground truth comes from the BEIR qrels, with no new labels: two papers
   judged relevant to the same claim are "co-relevant". For each relevant paper with a graph
   node (the seed), we ask whether a relation surfaces the claim's OTHER relevant papers among
   its top 20 neighbours. Relations: direct citation, shared reference (bibliographic coupling),
   co-citation, shared author, shared concept, shared methodology, shared dataset, and the
   combined related-papers API. Each is compared with the 20 nearest papers by bge-small
   embedding (dense kNN) and with chance. Graph-only finds (co-relevant papers that dense kNN
   misses) measure complementarity.

B. Ranking. Adaptive retrieval with and without the graph on SciFact train queries. Background
   graph lists are off since Phase 3.1, so only the targeted modes run (citation, author,
   entity anchor); the effect is reported overall and for the queries routed to those modes.

Coverage counts (how many papers have each relation) are reported, because a relation that
almost no paper has cannot help regardless of quality. Writes eval/results/phase3_2-graph-eval.{json,md}.
"""
from __future__ import annotations

import collections
import json
import statistics
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.adaptive.dense import EmbeddingCache, load_encoder  # noqa: E402
from app.adaptive.documents import Document  # noqa: E402
from app.adaptive.evaluation import query_metrics, randomization_test  # noqa: E402
from app.adaptive.pipeline import RetrievalEngine  # noqa: E402
from app.database.connection import connect  # noqa: E402
from app.graph.queries import related_papers  # noqa: E402
from run_benchmark import DATA, RESULTS, SEED, attach_graph_nodes, build_graph, load_beir  # noqa: E402

K = 20
SHARED = {"shared_author": "AUTHORED_BY", "shared_concept": "STUDIES_CONCEPT",
          "shared_methodology": "USES_METHODOLOGY", "shared_dataset": "USES_DATASET"}


def neighbours(conn, node):
    out = {}
    for name, et in SHARED.items():
        out[name] = [r[0] for r in conn.execute(
            """SELECT b.src_id, COUNT(*) c FROM graph_edges a JOIN graph_edges b
                 ON b.dst_id = a.dst_id AND b.edge_type = a.edge_type AND b.src_id != a.src_id
               WHERE a.edge_type = ? AND a.src_id = ? GROUP BY b.src_id ORDER BY c DESC, b.src_id LIMIT ?""", (et, node, K))]
    out["direct_citation"] = [r[0] for r in conn.execute(
        """SELECT CASE WHEN src_id = ? THEN dst_id ELSE src_id END n FROM graph_edges
           WHERE edge_type = 'CITES' AND (src_id = ? OR dst_id = ?) ORDER BY n LIMIT ?""", (node, node, node, K))]
    out["shared_reference"] = [r[0] for r in conn.execute(
        """SELECT b.src_id, COUNT(*) c FROM graph_edges a JOIN graph_edges b
             ON b.dst_id = a.dst_id AND b.edge_type = 'CITES' AND b.src_id != a.src_id
           WHERE a.edge_type = 'CITES' AND a.src_id = ? GROUP BY b.src_id ORDER BY c DESC, b.src_id LIMIT ?""", (node, K))]
    out["co_cited"] = [r[0] for r in conn.execute(
        """SELECT b.dst_id, COUNT(*) c FROM graph_edges a JOIN graph_edges b
             ON b.src_id = a.src_id AND b.edge_type = 'CITES' AND b.dst_id != a.dst_id
           WHERE a.edge_type = 'CITES' AND a.dst_id = ? GROUP BY b.dst_id ORDER BY c DESC, b.dst_id LIMIT ?""", (node, K))]
    out["related_papers (combined API)"] = [r["paper"]["id"] for r in related_papers(conn, node, limit=K)]
    return out


def exploration(docs, qrels, conn, matrix):
    node_of = {d.id: d.graph_node for d in docs if d.graph_node}
    doc_of = {v: k for k, v in node_of.items()}
    pos = {d.id: i for i, d in enumerate(docs)}
    rel = {q: set(r) for q, r in qrels.items() if len(r) >= 2}
    stats = collections.defaultdict(lambda: {"seeds": 0, "with_neighbours": 0, "hit": 0, "found": 0, "targets": 0,
                                             "returned": 0, "graph_only_found": 0})
    for q, R in rel.items():
        for seed in sorted(R):
            if seed not in node_of:
                continue
            targets = R - {seed}
            sims = matrix @ matrix[pos[seed]]
            sims[pos[seed]] = -9
            dense = [docs[i].id for i in np.argsort(-sims)[:K]]
            lists = {k: [doc_of[n] for n in v if n in doc_of] for k, v in neighbours(conn, node_of[seed]).items()}
            lists["dense kNN (bge-small)"] = dense
            for name, lst in lists.items():
                s = stats[name]
                s["seeds"] += 1
                s["with_neighbours"] += bool(lst)
                f = targets & set(lst)
                s["hit"] += bool(f)
                s["found"] += len(f)
                s["targets"] += len(targets)
                s["returned"] += len(lst)
                if name != "dense kNN (bge-small)":
                    s["graph_only_found"] += len(f - set(dense))
    n_docs = len(docs)
    out = {}
    for name, s in stats.items():
        out[name] = {"seeds": s["seeds"], "coverage": round(s["with_neighbours"] / s["seeds"], 4),
                     "hit@20": round(s["hit"] / s["seeds"], 4), "recall@20": round(s["found"] / s["targets"], 4),
                     "precision": round(s["found"] / s["returned"], 4) if s["returned"] else None,
                     "mean_neighbours": round(s["returned"] / s["seeds"], 1), "co_relevant_found": s["found"],
                     "found_that_dense_kNN_misses": s["graph_only_found"] if name != "dense kNN (bge-small)" else None}
    t = stats["dense kNN (bge-small)"]
    out["chance (20 random papers)"] = {"seeds": t["seeds"], "recall@20": round(K / (n_docs - 1), 4)}
    return out, {"claims_with_2plus_relevant": len(rel), "co_relevant_pairs": sum(len(v) * (len(v) - 1) for v in rel.values())}


def coverage(conn):
    one = lambda sql: conn.execute(sql).fetchone()[0]
    papers = one("SELECT COUNT(*) FROM graph_nodes WHERE node_type='paper'")
    c = {"papers": papers}
    for name, et, col in (("with_internal_citation", "CITES", "src_id"), ("with_author", "AUTHORED_BY", "src_id"),
                          ("with_concept", "STUDIES_CONCEPT", "src_id"), ("with_methodology", "USES_METHODOLOGY", "src_id"),
                          ("with_dataset", "USES_DATASET", "src_id")):
        c[name] = one(f"SELECT COUNT(DISTINCT {col}) FROM graph_edges WHERE edge_type='{et}'")
    c["cited_inside_corpus"] = one("SELECT COUNT(DISTINCT dst_id) FROM graph_edges WHERE edge_type='CITES'")
    for t in ("author", "concept", "methodology", "dataset"):
        c[f"{t}_nodes"] = one(f"SELECT COUNT(*) FROM graph_nodes WHERE node_type='{t}'")
    return c


def ranking(docs, queries, qrels, enc, st, cache, gpath):
    plain = RetrievalEngine(docs, encoder=enc, encoder_status=st, embedding_cache=cache)
    plain.dense_index()
    kg_docs = [Document(id=d.id, title=d.title, abstract=d.abstract) for d in docs]
    attach_graph_nodes(kg_docs, gpath)
    kg = RetrievalEngine(kg_docs, encoder=enc, encoder_status=st, graph_conn=connect(gpath), embedding_cache=cache)
    kg._dense = plain._dense
    a, b, strat, modes = {}, {}, {}, {}
    for q, text in queries.items():
        r0 = plain.run(text, mode="adaptive", graph=False, limit=100, apply_temporal_filter=False)
        r1 = kg.run(text, mode="adaptive", graph=True, limit=100, apply_temporal_filter=False)
        a[q] = query_metrics([x.doc_id for x in r0.results], qrels[q])["ndcg@10"]
        b[q] = query_metrics([x.doc_id for x in r1.results], qrels[q])["ndcg@10"]
        strat[q] = r1.strategy.name
        modes[q] = ",".join(r1.strategy.graph_modes) or "none"
    def cmp(qs):
        x, y = [b[q] for q in qs], [a[q] for q in qs]
        return {"n": len(qs), "no_graph": round(statistics.fmean(y), 4), "graph": round(statistics.fmean(x), 4),
                "delta": round(statistics.fmean(x) - statistics.fmean(y), 4),
                "p": round(randomization_test(x, y, seed=SEED, iterations=2000), 4) if len(qs) > 1 else None,
                "changed": sum(abs(b[q] - a[q]) > 1e-9 for q in qs)}
    qs = list(queries)
    out = {"all": cmp(qs), "targeted_modes": cmp([q for q in qs if modes[q] != "none"])}
    for m in sorted(set(modes.values())):
        out[f"graph_modes={m}"] = cmp([q for q in qs if modes[q] == m])
    return out


def main():
    docs, queries, qrels = load_beir("scifact", "train")
    gpath, _ = build_graph("scifact", docs)
    attach_graph_nodes(docs, gpath)
    enc, st = load_encoder(device="cpu")
    cache_conn = connect(str(DATA / "embeddings.db"))
    cache_conn.execute(EmbeddingCache.DDL)
    cache = EmbeddingCache(cache_conn)
    eng = RetrievalEngine(docs, encoder=enc, encoder_status=st, embedding_cache=cache)
    matrix = np.asarray(eng.dense_index().matrix, dtype=np.float32)
    conn = connect(gpath)
    expl, gt = exploration(docs, qrels, conn, matrix)
    res = {"split": "scifact/train (qrels as co-relevance ground truth)", "k": K, "seed": SEED, "ground_truth": gt,
           "coverage": coverage(conn), "exploration": expl,
           "ranking": ranking([Document(id=d.id, title=d.title, abstract=d.abstract) for d in docs],
                              {q: t for q, t in queries.items() if q in qrels}, qrels, enc, st, cache, gpath)}
    (RESULTS / "phase3_2-graph-eval.json").write_text(json.dumps(res, indent=1))
    c = res["coverage"]
    L = ["# Phase 3.2: knowledge-graph evaluation (SciFact train only)", "",
         f"Ground truth: BEIR qrels. {gt['claims_with_2plus_relevant']} claims have 2+ relevant papers, giving "
         f"{gt['co_relevant_pairs']} ordered co-relevant pairs. No new labels were created.", "",
         "## Coverage", "",
         f"{c['papers']} papers; internal citations from {c['with_internal_citation']} papers (to {c['cited_inside_corpus']}); "
         f"authors on {c['with_author']}; concepts on {c['with_concept']}; methodology on {c['with_methodology']} "
         f"({c['methodology_nodes']} methodology nodes); dataset on {c['with_dataset']} ({c['dataset_nodes']} dataset nodes).", "",
         "## A. Exploration: does a relation surface the other papers relevant to the same claim?", "",
         f"Top {K} neighbours of a relevant seed paper. Recall@20 = fraction of the claim's other relevant papers found.", "",
         "| Relation | Seeds | Coverage | Hit@20 | Recall@20 | Precision | Mean neighbours | Found that dense kNN misses |",
         "|---|---|---|---|---|---|---|---|"]
    for n, v in expl.items():
        g = lambda k: "—" if v.get(k) is None else (f"{v[k]:.4f}" if isinstance(v[k], float) else str(v[k]))
        L.append(f"| {n} | {v['seeds']} | {g('coverage')} | {g('hit@20')} | {g('recall@20')} | {g('precision')} | "
                 f"{g('mean_neighbours')} | {g('found_that_dense_kNN_misses')} |")
    L += ["", "## B. Ranking: adaptive with vs without the graph (nDCG@10)", "",
          "Background graph lists are off, so the graph only acts through targeted modes. p = paired randomisation test (2,000).", "",
          "| Query group | n | no graph | graph | Δ | p | queries whose score changed |", "|---|---|---|---|---|---|---|"]
    for k, v in res["ranking"].items():
        L.append(f"| {k} | {v['n']} | {v['no_graph']:.4f} | {v['graph']:.4f} | {v['delta']:+.4f} | "
                 f"{'—' if v['p'] is None else v['p']} | {v['changed']} |")
    (RESULTS / "phase3_2-graph-eval.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
