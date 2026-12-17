"""Routing-suite evaluation: query understanding, routing and per-category retrieval success.

    python eval/routing/evaluate.py --parse-only            # understanding + routing (no models)
    .venv/bin/python eval/routing/evaluate.py               # + retrieval with real models on SciFact

Labels come from cases_metadata.jsonl (generated from real SciFact/Semantic Scholar
metadata) and cases_hand.jsonl (hand-written). They are routing and known-item labels,
NOT relevance judgments, and are reported separately from BEIR results.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "eval" / "benchmark"))

from app.adaptive.router import select_strategy  # noqa: E402
from app.adaptive.text import fold  # noqa: E402
from app.adaptive.understanding import interpret  # noqa: E402
from app.database.identity import normalize_arxiv_id, normalize_doi  # noqa: E402

REFERENCE_YEAR = 2026  # fixed so recency windows are reproducible


SUITES = {
    # dev: used to develop the Phase 3.1 understanding fixes (in-sample).
    "dev": ("cases_metadata.jsonl", "cases_hand.jsonl"),
    # independent: built in Phase 3.2 after those fixes, from papers, authors and claims that no dev case uses,
    # with new phrasings; never used to change the system.
    "independent": ("independent_metadata.jsonl", "independent_hand.jsonl"),
}


def load_cases(suite: str = "dev"):
    cases = []
    for name in SUITES[suite]:
        cases += [json.loads(l) for l in (HERE / name).open(encoding="utf-8") if l.strip()]
    return cases


def _arx(x):
    return normalize_arxiv_id(x).split("v")[0] if x else x


class PRF:
    def __init__(self):
        self.tp = self.fp = self.fn = 0

    def add(self, pred: set, gold: set):
        self.tp += len(pred & gold)
        self.fp += len(pred - gold)
        self.fn += len(gold - pred)

    def as_dict(self):
        p = self.tp / (self.tp + self.fp) if self.tp + self.fp else None
        r = self.tp / (self.tp + self.fn) if self.tp + self.fn else None
        f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
        rd = lambda x: None if x is None else round(x, 4)
        return {"precision": rd(p), "recall": rd(r), "f1": rd(f), "tp": self.tp, "fp": self.fp, "fn": self.fn}


def _match(pred: list[str], gold: list[str]) -> tuple[set, set]:
    """Fuzzy name matching: a prediction matches a gold name when one folded form contains the other."""
    P, G = set(), set()
    gold_f = [fold(g) for g in gold]
    for p in pred:
        pf = fold(p)
        hit = next((g for g in gold_f if g and (g in pf or pf in g)), None)
        P.add(hit if hit else "✗" + pf)
    G = set(gold_f)
    return P, G


def parse_eval(cases):
    by_cat = collections.defaultdict(lambda: {"n": 0, "intent_ok": 0, "intent_n": 0, "strategy_ok": 0, "strategy_n": 0})
    ent = {k: PRF() for k in ("identifiers", "authors", "institutions", "years", "methodologies", "datasets", "recency")}
    errors = []
    for c in cases:
        i = interpret(c["query"], reference_year=REFERENCE_YEAR)
        s = select_strategy(i, graph_enabled=True)
        e = c["expected_entities"]
        row = by_cat[c["category"]]
        row["n"] += 1
        if c["expected_intent"]:
            row["intent_n"] += 1
            row["intent_ok"] += i.intent == c["expected_intent"]
        if c["expected_strategy"]:
            row["strategy_n"] += 1
            row["strategy_ok"] += s.name == c["expected_strategy"]
        if (c["expected_intent"] and i.intent != c["expected_intent"]) or (c["expected_strategy"] and s.name != c["expected_strategy"]):
            errors.append({"id": c["id"], "query": c["query"][:120], "expected": [c["expected_intent"], c["expected_strategy"]],
                           "got": [i.intent, s.name], "rules": i.rules_fired})
        # identifiers: every case (false positives count everywhere)
        gold = {("doi", normalize_doi(x)) for x in e.get("doi", [])} | {("pmid", x) for x in e.get("pmid", [])} | \
               {("arxiv", _arx(x)) for x in e.get("arxiv", [])}
        pred = {(k, _arx(v) if k == "arxiv" else v) for k, v in i.identifiers.items()}
        ent["identifiers"].add(pred, gold)
        ent["authors"].add(*_match(i.authors, e.get("authors", [])))
        ent["institutions"].add(*_match(i.institutions, e.get("institutions", [])))
        gy = {(k, e[k]) for k in ("year_from", "year_to") if e.get(k) is not None}
        py = {(k, getattr(i.temporal, k)) for k in ("year_from", "year_to")
              if i.temporal is not None and getattr(i.temporal, k) is not None and not i.temporal.recency}
        if "recency" not in e:
            ent["years"].add(py, gy)
        ent["recency"].add({"recent"} if i.temporal and i.temporal.recency else set(), {"recent"} if e.get("recency") else set())
        if "methodologies" in e:
            ent["methodologies"].add(*_match(i.methodologies, e["methodologies"]))
        if "datasets" in e:
            ent["datasets"].add(*_match(i.datasets, e["datasets"]))
    cats = {k: {"n": v["n"],
                "intent_accuracy": round(v["intent_ok"] / v["intent_n"], 4) if v["intent_n"] else None,
                "strategy_accuracy": round(v["strategy_ok"] / v["strategy_n"], 4) if v["strategy_n"] else None}
            for k, v in sorted(by_cat.items())}
    tot_i = sum(v["intent_n"] for v in by_cat.values())
    tot_s = sum(v["strategy_n"] for v in by_cat.values())
    overall = {"intent_accuracy": round(sum(v["intent_ok"] for v in by_cat.values()) / tot_i, 4), "intent_n": tot_i,
               "strategy_accuracy": round(sum(v["strategy_ok"] for v in by_cat.values()) / tot_s, 4), "strategy_n": tot_s}
    neg = [c for c in cases if c["category"] == "claim_negative"]
    fp_struct = sum(1 for c in neg if (lambda i: i.authors or i.institutions or i.temporal or i.identifiers)(
        interpret(c["query"], reference_year=REFERENCE_YEAR)))
    return {"overall": overall, "by_category": cats, "entities": {k: v.as_dict() for k, v in ent.items()},
            "claims_with_spurious_structure": f"{fp_struct}/{len(neg)}", "errors": errors}


# ---------------------------------------------------------------------------------------------
def build_engine(rerank_default: bool):
    from run_benchmark import DATA, attach_graph_nodes, build_graph, load_beir
    from app.adaptive.dense import EmbeddingCache, load_encoder
    from app.adaptive.pipeline import RetrievalEngine
    from app.adaptive.rerank import load_reranker
    from app.database.connection import connect
    docs, _, _ = load_beir("scifact", "test")
    meta = {}
    for line in (DATA / "scifact" / "s2_metadata.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        meta[r["_id"]] = r.get("s2") or {}
    for d in docs:
        m = meta.get(d.id) or {}
        ext = m.get("externalIds") or {}
        d.year = m.get("year")
        d.authors = [a["name"] for a in (m.get("authors") or []) if a.get("name")]
        d.identifiers = {"s2_corpus": d.id}
        if ext.get("DOI"):
            d.identifiers["doi"] = normalize_doi(ext["DOI"])
        if ext.get("PubMed"):
            d.identifiers["pmid"] = str(ext["PubMed"])
        if ext.get("ArXiv"):
            d.identifiers["arxiv"] = normalize_arxiv_id(ext["ArXiv"])
    gpath, _ = build_graph("scifact", docs)
    attach_graph_nodes(docs, gpath)
    enc, es = load_encoder(device="cpu")
    rr, rs = load_reranker(device="cpu")
    conn = connect(str(DATA / "embeddings.db"))
    conn.execute(EmbeddingCache.DDL)
    engine = RetrievalEngine(docs, encoder=enc, encoder_status=es, reranker=rr, reranker_status=rs,
                             graph_conn=connect(gpath), embedding_cache=EmbeddingCache(conn))
    engine.dense_index()
    return engine


def retrieval_eval(cases, engine):
    out = {}
    lat_by_strategy = collections.defaultdict(list)
    routed = collections.defaultdict(list)  # end-to-end routing (includes the pipeline's title and author lookups)
    for system, mode in (("hybrid", "hybrid"), ("adaptive", "adaptive")):
        per_cat = collections.defaultdict(list)
        in_range = collections.defaultdict(list)
        for c in cases:
            if not c["target_doc_ids"]:
                continue
            t = time.perf_counter()
            run = engine.run(c["query"], mode=mode, graph=True, limit=10, reference_year=REFERENCE_YEAR)
            ms = (time.perf_counter() - t) * 1000
            if mode == "adaptive":
                lat_by_strategy[run.strategy.name].append(ms)
                if c.get("expected_strategy"):
                    routed[c["category"]].append(float(run.strategy.name == c["expected_strategy"]))
            ranked = [r.doc_id for r in run.results]
            tg = c["target_doc_ids"]
            if c["success"] == "rank1":
                v = float(bool(ranked) and ranked[0] in tg)
            elif c["success"] == "recall@10":
                v = len(set(ranked) & set(tg)) / min(10, len(tg))
            else:
                v = float(any(d in tg for d in ranked))
            per_cat[c["category"]].append(v)
            if c["success"].endswith("in_range"):
                e = c["expected_entities"]
                lo, hi = e.get("year_from") or 0, e.get("year_to") or 9999
                years = [engine.documents[engine.by_id[d]].year for d in ranked] if hasattr(engine, "by_id") else []
                in_range[c["category"]].append(statistics.fmean([1.0 if y and lo <= y <= hi else 0.0 for y in years]) if years else 0.0)
        out[system] = {k: {"n": len(v), "success": round(statistics.fmean(v), 4),
                           **({"top10_in_year_range": round(statistics.fmean(in_range[k]), 4)} if in_range.get(k) else {})}
                       for k, v in sorted(per_cat.items())}
    out["pipeline_strategy_accuracy"] = {k: {"n": len(v), "accuracy": round(statistics.fmean(v), 4)}
                                         for k, v in sorted(routed.items())}
    out["adaptive_latency_ms_by_strategy"] = {k: {"n": len(v), "p50": round(statistics.median(v), 1),
                                                  "p95": round(sorted(v)[max(0, int(0.95 * len(v)) - 1)], 1)}
                                              for k, v in sorted(lat_by_strategy.items())}
    return out


def render(res) -> str:
    p = res["parse"]
    L = [f"# Routing suite ({res['label']})", "",
         f"{res['cases']} cases: {res['metadata_cases']} generated from real benchmark metadata and queries "
         f"(`{res.get('files', SUITES['dev'])[0]}`) and {res['hand_cases']} hand-written (`{res.get('files', SUITES['dev'])[1]}`); "
         f"suite: **{res.get('suite', 'dev')}**. These are routing and "
         "known-item labels, not relevance judgments. Generated " + res["created"] + ".", "",
         f"**Intent accuracy** {p['overall']['intent_accuracy']:.3f} (n={p['overall']['intent_n']}) · "
         f"**Routing accuracy** {p['overall']['strategy_accuracy']:.3f} (n={p['overall']['strategy_n']}) · "
         f"SciFact claims given spurious author/date/identifier structure: {p['claims_with_spurious_structure']}", "",
         "| Category | n | Intent acc. | Strategy acc. |", "|---|---|---|---|"]
    for k, v in p["by_category"].items():
        f = lambda x: "—" if x is None else f"{x:.3f}"
        L.append(f"| {k} | {v['n']} | {f(v['intent_accuracy'])} | {f(v['strategy_accuracy'])} |")
    L += ["", "| Entity type | Precision | Recall | F1 | TP / FP / FN |", "|---|---|---|---|---|"]
    for k, v in p["entities"].items():
        f = lambda x: "—" if x is None else f"{x:.3f}"
        L.append(f"| {k} | {f(v['precision'])} | {f(v['recall'])} | {f(v['f1'])} | {v['tp']} / {v['fp']} / {v['fn']} |")
    if "retrieval" in res:
        r = res["retrieval"]
        L += ["", "## Retrieval success (SciFact corpus with metadata, graph, real models, CPU)", "",
              "rank1 = target ranked first; author = recall of the author's papers in the top 10 (capped at 10); "
              "author_topic/year = target in top 10.", "",
              "| Category | n | Hybrid control | Adaptive |", "|---|---|---|---|"]
        for k in r["adaptive"]:
            extra = ""
            if "top10_in_year_range" in r["adaptive"][k]:
                extra = f" (top-10 in range: hybrid {r['hybrid'][k]['top10_in_year_range']:.2f}, adaptive {r['adaptive'][k]['top10_in_year_range']:.2f})"
            L.append(f"| {k} | {r['adaptive'][k]['n']} | {r['hybrid'][k]['success']:.3f} | {r['adaptive'][k]['success']:.3f}{extra} |")
        if r.get("pipeline_strategy_accuracy"):
            L += ["", "End-to-end strategy accuracy (the engine's chosen strategy, including the exact-title and "
                  "author metadata lookups that the parse-only table above cannot see): " + "; ".join(
                f"{k} {v['accuracy']:.3f} (n={v['n']})" for k, v in r["pipeline_strategy_accuracy"].items())]
        L += ["", "Adaptive latency by strategy (ms): " + "; ".join(
            f"{k} p50 {v['p50']} / p95 {v['p95']} (n={v['n']})" for k, v in r["adaptive_latency_ms_by_strategy"].items())]
    L += ["", "## Misrouted cases (first 25)", ""]
    for e in p["errors"][:25]:
        L.append(f"- `{e['id']}` {e['query']!r}: expected {e['expected']}, got {e['got']} ({', '.join(e['rules']) or 'no rule'})")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--label", default="current")
    ap.add_argument("--suite", default="dev", choices=list(SUITES))
    args = ap.parse_args(argv)
    cases = load_cases(args.suite)
    res = {"label": args.label, "suite": args.suite, "files": list(SUITES[args.suite]), "created": dt.datetime.now().isoformat(timespec="seconds"), "cases": len(cases),
           "metadata_cases": sum(1 for c in cases if not c["provenance"].startswith("hand-written")),
           "hand_cases": sum(1 for c in cases if c["provenance"].startswith("hand-written")),
           "reference_year": REFERENCE_YEAR, "parse": parse_eval(cases)}
    if not args.parse_only:
        engine = build_engine(rerank_default=True)
        engine.by_id = {d.id: i for i, d in enumerate(engine.documents)}
        res["retrieval"] = retrieval_eval(cases, engine)
        res["models"] = {"dense": engine.encoder_status.as_dict(), "cross_encoder": engine.reranker_status.as_dict()}
    out = ROOT / "eval" / "results" / f"routing-{args.label}"
    out.with_suffix(".json").write_text(json.dumps(res, indent=1))
    out.with_suffix(".md").write_text(render(res))
    print(render(res))


if __name__ == "__main__":
    main()
