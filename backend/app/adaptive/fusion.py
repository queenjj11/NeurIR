"""Weighted Reciprocal Rank Fusion (Cormack, Clarke & Büttcher 2009).

    fused(d) = Σ_lists w_l / (k + rank_l(d))

Only ranks are combined. BM25 scores, cosine similarities, graph scores and
cross-encoder logits live on unrelated scales, so adding them would let whichever
list has the largest numbers dominate. Every list's rank, raw score and RRF
contribution is kept for the explanation.
"""
from __future__ import annotations

from dataclasses import dataclass, field

RRF_K = 60


@dataclass
class FusedItem:
    key: str
    score: float
    contributions: dict[str, dict] = field(default_factory=dict)  # list → {rank, score, weight, contribution}


def weighted_rrf(rankings: dict[str, list[tuple[str, float]]], weights: dict[str, float], *, k: int = RRF_K) -> list[FusedItem]:
    """``rankings`` maps a list name to [(key, raw score)] in rank order."""
    items: dict[str, FusedItem] = {}
    for name, ranked in rankings.items():
        w = weights.get(name, 1.0)
        if w <= 0:
            continue
        for rank, (key, raw) in enumerate(ranked, 1):
            contrib = w / (k + rank)
            item = items.setdefault(key, FusedItem(key, 0.0))
            item.score += contrib
            item.contributions[name] = {"rank": rank, "score": raw, "weight": w, "contribution": round(contrib, 7)}
    # Deterministic: ties broken by best single rank, then key.
    return sorted(items.values(), key=lambda it: (-it.score, min(c["rank"] for c in it.contributions.values()), it.key))
