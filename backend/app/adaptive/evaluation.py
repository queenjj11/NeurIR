"""Standard IR effectiveness metrics and paired significance tests.

Conventions follow trec_eval / pytrec_eval as used by BEIR: graded relevance with
linear gain for nDCG (``gain="linear"``), unjudged documents count as
non-relevant, and only queries with at least one relevant document are scored.
``gain="exponential"`` (2^rel − 1) is available for compatibility with
``eval/score.py``'s original definition; for binary qrels both are identical.
"""
from __future__ import annotations

import math
import random
from statistics import mean


def dcg(gains: list[float]) -> float:
    return sum(g / math.log2(i + 2) for i, g in enumerate(gains))


def query_metrics(ranked: list[str], qrels: dict[str, int], *, k_values=(10, 100), gain: str = "linear") -> dict[str, float]:
    rel = {d for d, r in qrels.items() if r > 0}
    if not rel:
        raise ValueError("query has no relevant documents")
    g = (lambda r: float(r)) if gain == "linear" else (lambda r: float(2 ** r - 1))
    out: dict[str, float] = {}
    for k in k_values:
        top = ranked[:k]
        ideal = sorted((g(r) for r in qrels.values() if r > 0), reverse=True)[:k]
        out[f"ndcg@{k}"] = dcg([g(qrels.get(d, 0)) if qrels.get(d, 0) > 0 else 0.0 for d in top]) / dcg(ideal)
        hits = sum(1 for d in top if d in rel)
        out[f"recall@{k}"] = hits / len(rel)
        out[f"p@{k}"] = hits / k
    first = next((i for i, d in enumerate(ranked[:10], 1) if d in rel), None)
    out["mrr@10"] = 1.0 / first if first else 0.0
    hits, ap = 0, 0.0
    for i, d in enumerate(ranked[:100], 1):
        if d in rel:
            hits += 1
            ap += hits / i
    out["map@100"] = ap / len(rel)
    return out


def aggregate(per_query: dict[str, dict[str, float]]) -> dict[str, float]:
    keys = next(iter(per_query.values())).keys()
    return {k: round(mean(m[k] for m in per_query.values()), 4) for k in keys}


def randomization_test(a: list[float], b: list[float], *, iterations: int = 10000, seed: int = 42) -> float:
    """Two-sided paired randomisation (permutation) test on the mean difference (Smucker et al., 2007)."""
    if len(a) != len(b) or not a:
        raise ValueError("paired samples of equal, non-zero length required")
    diffs = [x - y for x, y in zip(a, b)]
    observed = abs(sum(diffs))
    rng = random.Random(seed)
    extreme = 0
    for _ in range(iterations):
        if abs(sum(d if rng.random() < 0.5 else -d for d in diffs)) >= observed - 1e-12:
            extreme += 1
    return (extreme + 1) / (iterations + 1)


def bootstrap_ci(values: list[float], *, iterations: int = 2000, seed: int = 42, alpha: float = 0.05) -> tuple[float, float]:
    rng = random.Random(seed)
    n = len(values)
    means = sorted(mean(values[rng.randrange(n)] for _ in range(n)) for _ in range(iterations))
    return round(means[int(alpha / 2 * iterations)], 4), round(means[int((1 - alpha / 2) * iterations) - 1], 4)


def latency_summary(ms: list[float]) -> dict[str, float]:
    s = sorted(ms)
    pick = lambda p: round(s[min(len(s) - 1, int(round(p * (len(s) - 1))))], 2)
    return {"mean": round(mean(s), 2), "p50": pick(0.5), "p95": pick(0.95), "max": round(s[-1], 2)}
