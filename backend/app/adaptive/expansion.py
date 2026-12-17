"""Controlled query expansion.

Expansions come from four sources: acronym long/short forms, curated synonym
sets, methodology aliases, and (optionally) concepts that co-occur in the
knowledge graph. Drift is limited by construction:

* original terms keep weight 1.0; every expansion is weighted below it;
* ambiguous acronyms expand only when the query contains a context word;
* at most ``max_per_term`` expansions per source term and ``max_total`` overall;
* graph concepts need minimum support and positive association (NPMI), and
  only expand concepts the query names exactly;
* expansions that add no new index term are dropped as redundant.

Rejected candidates are returned with the reason, so drift control is visible.
"""
from __future__ import annotations

import math
import re
import sqlite3
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .text import analyze, content_words, fold
from .understanding import QueryInterpretation
from .vocabulary import ACRONYMS, METHOD_ALIASES, SYNONYM_SETS, VOCABULARY_VERSION

ExpansionKind = Literal["acronym_long_form", "acronym_short_form", "synonym", "method_alias", "graph_concept"]

WEIGHTS: dict[str, float] = {
    "acronym_long_form": 0.5, "acronym_short_form": 0.5, "synonym": 0.4, "method_alias": 0.4, "graph_concept": 0.25,
}


class ExpansionConfig(BaseModel):
    enabled_kinds: list[ExpansionKind] = Field(default_factory=lambda: list(WEIGHTS))
    max_per_term: int = Field(3, ge=0, le=10)
    max_total: int = Field(12, ge=0, le=50)
    graph_min_support: int = Field(3, ge=1)
    graph_min_npmi: float = Field(0.2, ge=-1.0, le=1.0)
    graph_max_per_concept: int = Field(2, ge=0, le=10)


class ExpansionTerm(BaseModel):
    term: str
    kind: ExpansionKind
    source_term: str
    weight: float = Field(gt=0.0, lt=1.0)
    provenance: str


class RejectedExpansion(BaseModel):
    term: str
    source_term: str
    reason: str


class ExpandedQuery(BaseModel):
    original_text: str
    original_terms: list[str] = Field(description="Analysed (stemmed) terms of the original query; weight 1.0")
    display_terms: list[str] = Field(default_factory=list, description="The query's content words as written, for display")
    expansions: list[ExpansionTerm] = Field(default_factory=list)
    rejected: list[RejectedExpansion] = Field(default_factory=list)
    weighted_terms: dict[str, float] = Field(description="Index term → weight used by sparse retrieval")
    dense_text: str = Field(description="Text given to the bi-encoder: original query plus acronym long forms")
    expansion_mass: float = Field(description="Sum of expansion weights ÷ number of original terms")


_KNOWN_PHRASES = sorted({a.long for a in ACRONYMS.values()} | {t for s in SYNONYM_SETS for t in s}
                        | {a for aliases in METHOD_ALIASES.values() for a in aliases if " " in a}, key=len, reverse=True)


def _contains(folded_query: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(fold(phrase))}s?(?![a-z0-9])", folded_query) is not None


def _graph_concepts(conn: sqlite3.Connection, phrase: str, cfg: ExpansionConfig) -> list[tuple[str, str, float]]:
    """Concepts co-occurring with the concept named exactly ``phrase``: (label, node id, npmi)."""
    from ..database.identity import comparison_key
    row = conn.execute("SELECT id FROM concepts WHERE name_key = ?", (comparison_key(phrase),)).fetchone()
    if not row:
        return []
    node = f"concept:{row[0]}"
    total = conn.execute("SELECT COUNT(DISTINCT src_id) FROM graph_edges WHERE edge_type = 'STUDIES_CONCEPT'").fetchone()[0]
    n_a = conn.execute("SELECT COUNT(*) FROM graph_edges WHERE edge_type = 'STUDIES_CONCEPT' AND dst_id = ?", (node,)).fetchone()[0]
    if not total or not n_a:
        return []
    rows = conn.execute(
        """SELECT b.dst_id, n.label, COUNT(*) AS co,
                  (SELECT COUNT(*) FROM graph_edges x WHERE x.edge_type = 'STUDIES_CONCEPT' AND x.dst_id = b.dst_id) AS n_b
           FROM graph_edges a JOIN graph_edges b ON a.src_id = b.src_id AND b.edge_type = 'STUDIES_CONCEPT'
           JOIN graph_nodes n ON n.id = b.dst_id
           WHERE a.edge_type = 'STUDIES_CONCEPT' AND a.dst_id = ? AND b.dst_id != ?
           GROUP BY b.dst_id HAVING co >= ?""", (node, node, cfg.graph_min_support)).fetchall()
    scored = []
    for dst, label, co, n_b in rows:
        p_ab, p_a, p_b = co / total, n_a / total, n_b / total
        if p_ab >= 1.0:
            continue
        npmi = math.log(p_ab / (p_a * p_b)) / -math.log(p_ab)
        if npmi >= cfg.graph_min_npmi:
            scored.append((label, dst, round(npmi, 4)))
    scored.sort(key=lambda x: (-x[2], x[0]))
    return scored[:cfg.graph_max_per_concept]


def expand(interp: QueryInterpretation, *, config: Optional[ExpansionConfig] = None,
           graph_conn: Optional[sqlite3.Connection] = None) -> ExpandedQuery:
    cfg = config or ExpansionConfig()
    base_text = interp.retrieval_text
    folded = fold(base_text)
    words = set(re.findall(r"[a-z0-9]+", fold(interp.normalized)))
    original_terms = list(dict.fromkeys(analyze(base_text)))
    original_set = set(original_terms)
    candidates: list[ExpansionTerm] = []
    rejected: list[RejectedExpansion] = []
    kinds = set(cfg.enabled_kinds)

    def offer(term: str, kind: ExpansionKind, source: str, provenance: str) -> None:
        if kind not in kinds:
            return
        candidates.append(ExpansionTerm(term=term, kind=kind, source_term=source, weight=WEIGHTS[kind], provenance=provenance))

    # Acronyms written in the query → long forms.
    for short in interp.acronyms:
        entry = ACRONYMS[short.lower()]
        if entry.contexts and not (entry.contexts & words):
            rejected.append(RejectedExpansion(term=entry.long, source_term=short, reason="ambiguous_acronym_without_context"))
            continue
        offer(entry.long, "acronym_long_form", short, VOCABULARY_VERSION)
    # Long forms written in the query → acronyms (only unambiguous ones, or with context).
    for entry in ACRONYMS.values():
        if entry.short in interp.acronyms or not _contains(folded, entry.long):
            continue
        if entry.contexts and not (entry.contexts & words):
            rejected.append(RejectedExpansion(term=entry.short, source_term=entry.long, reason="ambiguous_acronym_without_context"))
            continue
        offer(entry.short, "acronym_short_form", entry.long, VOCABULARY_VERSION)
    # Synonym sets. A phrase inside a longer known term ("neural network" in
    # "graph neural network") is not expanded: the longer term means something else.
    for synset in SYNONYM_SETS:
        present = [t for t in synset if _contains(folded, t)]
        for source in present:
            longer = next((p for p in _KNOWN_PHRASES if len(p) > len(source) and fold(source) in fold(p)
                           and _contains(folded, p)), None)
            for other in sorted(synset - set(present)):
                if longer:
                    rejected.append(RejectedExpansion(term=other, source_term=source, reason=f"part_of_longer_term:{longer}"))
                else:
                    offer(other, "synonym", source, VOCABULARY_VERSION)
    # Methodology aliases, unless the method was recognised only through an ambiguous acronym.
    ambiguous = {r.source_term for r in rejected if r.reason == "ambiguous_acronym_without_context"}
    for method in interp.methodologies:
        aliases = METHOD_ALIASES.get(method, [])
        spelled = [a for a in aliases if a not in ambiguous and _contains(folded, a)]
        if not spelled and any(a in ambiguous for a in aliases):
            rejected.append(RejectedExpansion(term=method, source_term=method, reason="method_named_by_ambiguous_acronym"))
            continue
        for alias in aliases:
            if not _contains(folded, alias) and alias not in interp.acronyms:
                offer(alias, "method_alias", method, VOCABULARY_VERSION)
    # Knowledge-graph concept co-occurrence.
    if graph_conn is not None and "graph_concept" in kinds:
        for phrase in interp.concepts:
            for label, node, npmi in _graph_concepts(graph_conn, phrase, cfg):
                offer(label, "graph_concept", phrase, f"{node} (npmi={npmi})")

    # Drift guards: redundancy, per-term and total caps.
    accepted: list[ExpansionTerm] = []
    per_source: dict[str, int] = {}
    seen_terms: set[str] = set()
    covered = set(original_set)
    for cand in candidates:
        key = fold(cand.term)
        new_terms = [t for t in analyze(cand.term) if t not in covered]
        if key in seen_terms:
            continue
        if not new_terms:
            rejected.append(RejectedExpansion(term=cand.term, source_term=cand.source_term, reason="adds_no_new_terms"))
            continue
        if len(cand.term.split()) > 6:
            rejected.append(RejectedExpansion(term=cand.term, source_term=cand.source_term, reason="too_long"))
            continue
        if per_source.get(cand.source_term, 0) >= cfg.max_per_term:
            rejected.append(RejectedExpansion(term=cand.term, source_term=cand.source_term, reason="per_term_cap"))
            continue
        if len(accepted) >= cfg.max_total:
            rejected.append(RejectedExpansion(term=cand.term, source_term=cand.source_term, reason="total_cap"))
            continue
        accepted.append(cand)
        seen_terms.add(key)
        per_source[cand.source_term] = per_source.get(cand.source_term, 0) + 1
        covered.update(new_terms)

    weighted = {t: 1.0 for t in original_terms}
    for exp in accepted:
        for t in analyze(exp.term):
            if t not in original_set:
                weighted[t] = max(weighted.get(t, 0.0), exp.weight)
    long_forms = [e.term for e in accepted if e.kind == "acronym_long_form"]
    dense_text = base_text + (" (" + "; ".join(long_forms) + ")" if long_forms else "")
    mass = sum(e.weight for e in accepted) / max(1, len(original_terms))
    return ExpandedQuery(original_text=base_text, original_terms=original_terms, expansions=accepted, rejected=rejected,
                         display_terms=list(dict.fromkeys(content_words(base_text))),
                         weighted_terms=weighted, dense_text=dense_text, expansion_mass=round(mass, 4))
