"""Deterministic strategy selection.

The router is an ordered rule table over the query interpretation: the first
matching rule wins, and its name is recorded as the reason. No model makes
routing decisions; a fixed table is reproducible and testable, and the
interpretation it reads is itself rule-based.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from .understanding import QueryInterpretation

GraphMode = Literal["entity_anchor", "author", "citation", "concept"]


class Strategy(BaseModel):
    name: str
    rule: str = Field(description="The routing rule that selected this strategy")
    description: str
    identifier_lookup: bool = False
    expansion: bool = True
    expansion_kinds: list[str] = Field(default_factory=lambda: ["acronym_long_form", "acronym_short_form", "synonym",
                                                               "method_alias", "graph_concept"])
    weights: dict[str, float] = Field(description="Weighted-RRF list weights: sparse, dense, graph, identifier")
    graph_modes: list[GraphMode] = Field(default_factory=list)
    subqueries: list[str] = Field(default_factory=list, description="Extra sparse queries, e.g. each side of a comparison")
    rerank: bool = Field(False, description="Cross-encoder reranking. Off by default since Phase 3.1: no query category "
                                            "showed a validated gain (eval/results/phase3_1-validation.md)")
    rerank_method: Literal["replace", "interp"] = Field("replace", description="replace: order the head by the cross-encoder "
                                                         "logit; interp: alpha·z(logit) + (1−alpha)·z(fused score)")
    rerank_alpha: float = 0.25
    rerank_depth: int = 50
    fusion: Literal["rrf", "combsum_minmax"] = "rrf"
    candidate_depth: int = 100
    year_from: Optional[int] = None
    year_to: Optional[int] = None


# Graph-list weights. Kept below the direct lists so graph proximity can promote a
# paper the text already supports, but cannot outrank strong direct evidence: a
# graph-only paper at graph rank 1 scores w/61 ≤ 0.0082 (w = 0.5), while a paper
# ranked 10th by both sparse and dense scores 2/70 ≈ 0.0286.
GRAPH_WEIGHT_TARGETED = 0.5
# Background concept/citation lists for open-ended strategies are off since Phase 3.1. Without a
# cross-encoder reordering the head, they put a graph-boosted paper at rank 1 for 78% of SciFact-train
# queries and cost 0.062 nDCG@10 (p=0.001); weight 0 matched no-graph (eval/results/phase3_1-kg-diagnosis.md).
GRAPH_WEIGHT_BACKGROUND = 0.0


# Fusion for adaptive strategies. Phase 3.2 validation (eval/results/phase3_2-adaptive-validation.md):
# adaptive with min-max CombSUM vs RRF, SciFact train +0.0219 nDCG@10 (p=0.001), NFCorpus dev +0.0005
# (p=0.91). Strategies driven by a binary lookup list (identifier, exact title, author) keep RRF:
# those lists score every hit 1.0, so min-max would discard their order (author: papers matching
# more of the named authors, then newest first), and CombSUM was validated only for text lists.
# Fixed baseline modes keep RRF so the controls are unchanged.
ADAPTIVE_FUSION: Literal["rrf", "combsum_minmax"] = "combsum_minmax"
LOOKUP_STRATEGIES = frozenset({"identifier_lookup", "known_item", "author"})


def select_strategy(interp: QueryInterpretation, *, graph_enabled: bool = False) -> Strategy:
    i = interp

    def build(name: str, rule: str, description: str, **kw) -> Strategy:
        weights = kw.pop("weights", {"sparse": 1.0, "dense": 1.0})
        modes: list[GraphMode] = list(kw.pop("graph_modes", []))
        if graph_enabled:
            if modes:
                weights["graph"] = GRAPH_WEIGHT_TARGETED
            elif kw.get("expansion", True) and GRAPH_WEIGHT_BACKGROUND > 0:  # background proximity (off by default)
                modes = ["concept", "citation"]
                weights["graph"] = GRAPH_WEIGHT_BACKGROUND
        else:
            modes = []
        kw.setdefault("fusion", "rrf" if name in LOOKUP_STRATEGIES else ADAPTIVE_FUSION)
        s = Strategy(name=name, rule=rule, description=description, weights=weights, graph_modes=modes, **kw)
        if i.temporal:
            s.year_from, s.year_to = i.temporal.year_from, i.temporal.year_to
        return s

    if i.identifiers:
        return build("identifier_lookup", "query contains " + ", ".join(sorted(i.identifiers)),
                     "Exact identifier match first, then lexical matching; no expansion or reranking.",
                     identifier_lookup=True, expansion=False,
                     weights={"identifier": 2.0, "sparse": 1.0, "dense": 0.5})
    if i.intent == "known_item":
        return build("known_item", "quoted or title-like query",
                     "Title-style query: lexical matching dominates; expansion would only add noise.",
                     expansion=False, weights={"sparse": 1.0, "dense": 0.5})
    if i.intent == "citation":
        return build("citation", "citation or related-work cue",
                     "Hybrid retrieval, then citation neighbours of the top hits from the knowledge graph.",
                     graph_modes=["citation", "concept"])
    if i.intent == "comparative":
        return build("comparative", "comparison cue (vs, compared to, difference between)",
                     "Hybrid retrieval with one extra sparse query per compared item and a deeper pool.",
                     subqueries=i.comparison_targets[:3], candidate_depth=150, rerank_depth=80,
                     expansion_kinds=["acronym_long_form", "acronym_short_form", "method_alias"])
    if i.intent == "author":
        return build("author", "author or institution constraint",
                     "Hybrid retrieval; papers by the named author in the knowledge graph are promoted.",
                     graph_modes=["author"])
    if i.intent in ("dataset_discovery", "methodology") or (i.methodologies or i.datasets) and i.intent != "definition":
        return build("structured", f"{i.intent} query" if i.intent != "exploratory" else "named method or dataset",
                     "Hybrid retrieval plus papers linked to the named methods, datasets and concepts in the knowledge graph.",
                     graph_modes=["entity_anchor"])
    if i.intent == "definition" or (i.is_question and i.specificity < 0.3) or "broad_query" in i.ambiguity:
        return build("semantic", "definition, broad or natural-language question",
                     "Dense retrieval leads; lexical matching supports; light expansion.",
                     weights={"dense": 1.0, "sparse": 0.5},
                     expansion_kinds=["acronym_long_form", "acronym_short_form", "synonym"])
    if i.specificity >= 0.3 or i.acronyms:
        return build("hybrid_technical", "specific technical terminology",
                     "Sparse and dense weighted equally, full expansion.")
    return build("hybrid_default", "no specific signal", "Sparse and dense weighted equally.")
