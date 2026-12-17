"""Knowledge-graph relevance signals for retrieval.

Four signals, each computed from typed Phase 2 edges and reported per paper:

* ``entity_anchor`` – papers linked (STUDIES_CONCEPT, USES_METHODOLOGY, USES_DATASET)
  to an entity the query names exactly. Specific entities weigh more: 1/log2(1+degree).
* ``author`` – papers AUTHORED_BY an author whose normalised name equals a name in the query.
* ``citation`` – papers that cite, or are cited by, the top direct hits. Seeds are
  weighted 1/rank, so the first hit counts most.
* ``concept`` – papers sharing a *specific* concept, method or dataset with the top
  direct hits. Concepts attached to more than ``max_concept_share`` of papers
  (e.g. the MeSH heading "Humans") carry no signal and are skipped.

The result is a separate ranked list; the pipeline fuses it with a weight below
the direct lists, so graph proximity can support but not override text relevance.
"""
from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass, field
from typing import Iterable

from ..database.identity import comparison_key
from .understanding import QueryInterpretation

ENTITY_EDGES = ("STUDIES_CONCEPT", "USES_METHODOLOGY", "USES_DATASET")


@dataclass
class GraphSignal:
    node: str
    score: float = 0.0
    reasons: list[dict] = field(default_factory=list)

    def add(self, amount: float, **reason) -> None:
        self.score += amount
        if len(self.reasons) < 6:
            self.reasons.append({**reason, "weight": round(amount, 4)})


def _in(values: Iterable) -> str:
    return ",".join("?" * len(list(values)))


class GraphSignalProvider:
    def __init__(self, conn: sqlite3.Connection, *, seed_count: int = 10, max_concept_share: float = 0.05,
                 max_per_signal: int = 300):
        self.conn = conn
        self.seed_count, self.max_concept_share, self.max_per_signal = seed_count, max_concept_share, max_per_signal
        self.paper_count = conn.execute("SELECT COUNT(*) FROM graph_nodes WHERE node_type = 'paper'").fetchone()[0] or 1

    def _degree(self, nodes: list[str]) -> dict[str, int]:
        if not nodes:
            return {}
        rows = self.conn.execute(
            f"SELECT dst_id, COUNT(*) FROM graph_edges WHERE dst_id IN ({_in(nodes)}) GROUP BY dst_id", nodes)
        return {r[0]: r[1] for r in rows}

    def entity_nodes(self, interp: QueryInterpretation) -> list[tuple[str, str]]:
        """(node id, label) of concepts, methods and datasets the query names exactly."""
        names = set(interp.methodologies) | set(interp.datasets) | set(interp.concepts)
        names |= {e.normalized for e in interp.entities if e.kind == "acronym" and e.normalized}
        found: list[tuple[str, str]] = []
        for table, ntype in (("concepts", "concept"), ("methodologies", "methodology"), ("datasets", "dataset")):
            keys = sorted({comparison_key(n) for n in names if n})
            if not keys:
                continue
            for row in self.conn.execute(
                    f"SELECT n.id, n.label FROM {table} t JOIN graph_nodes n ON n.id = '{ntype}:' || t.id "
                    f"WHERE t.name_key IN ({_in(keys)})", keys):
                found.append((row[0], row[1]))
        return found

    def compute(self, interp: QueryInterpretation, modes: list[str], seeds: list[str]) -> dict[str, GraphSignal]:
        signals: dict[str, GraphSignal] = {}

        def sig(node: str) -> GraphSignal:
            return signals.setdefault(node, GraphSignal(node))

        if "entity_anchor" in modes:
            anchors = self.entity_nodes(interp)
            degrees = self._degree([a for a, _ in anchors])
            for node, label in anchors:
                weight = 1.0 / math.log2(1 + max(1, degrees.get(node, 1)))
                for (paper,) in self.conn.execute(
                        f"SELECT src_id FROM graph_edges WHERE dst_id = ? AND edge_type IN ({_in(ENTITY_EDGES)}) LIMIT ?",
                        [node, *ENTITY_EDGES, self.max_per_signal]):
                    sig(paper).add(weight, signal="entity_anchor", via=label, via_node=node)

        if "author" in modes and interp.authors:
            keys = [comparison_key(a) for a in interp.authors]
            for paper, author_label in self.conn.execute(
                    f"""SELECT e.src_id, n.label FROM authors a JOIN graph_nodes n ON n.id = 'author:' || a.id
                        JOIN graph_edges e ON e.dst_id = n.id AND e.edge_type = 'AUTHORED_BY'
                        WHERE a.normalized_name IN ({_in(keys)}) LIMIT ?""", [*keys, self.max_per_signal]):
                sig(paper).add(1.0, signal="author", via=author_label)

        top = seeds[:self.seed_count]
        seed_weight = {s: 1.0 / r for r, s in enumerate(top, 1)}
        if "citation" in modes and top:
            for src, dst in self.conn.execute(
                    f"""SELECT src_id, dst_id FROM graph_edges WHERE edge_type = 'CITES'
                        AND (src_id IN ({_in(top)}) OR dst_id IN ({_in(top)}))""", [*top, *top]):
                if src in seed_weight and dst not in seed_weight:
                    sig(dst).add(seed_weight[src], signal="citation", relation="cited_by_top_hit", via_node=src)
                elif dst in seed_weight and src not in seed_weight:
                    sig(src).add(seed_weight[dst], signal="citation", relation="cites_top_hit", via_node=dst)
                elif src in seed_weight and dst in seed_weight:  # both already hits: mutual support
                    sig(dst).add(0.5 * seed_weight[src], signal="citation", relation="cited_by_top_hit", via_node=src)

        if "concept" in modes and top:
            limit = max(2, int(self.max_concept_share * self.paper_count))
            rows = self.conn.execute(
                f"""SELECT e.src_id, e.dst_id, n.label FROM graph_edges e JOIN graph_nodes n ON n.id = e.dst_id
                    WHERE e.src_id IN ({_in(top)}) AND e.edge_type IN ({_in(ENTITY_EDGES)})""", [*top, *ENTITY_EDGES]).fetchall()
            degrees = self._degree(sorted({r[1] for r in rows}))
            for seed, concept, label in rows:
                degree = degrees.get(concept, 0)
                if degree < 2 or degree > limit:
                    continue
                weight = seed_weight[seed] / math.log2(1 + degree)
                for (paper,) in self.conn.execute(
                        f"SELECT src_id FROM graph_edges WHERE dst_id = ? AND edge_type IN ({_in(ENTITY_EDGES)}) AND src_id != ?",
                        [concept, *ENTITY_EDGES, seed]):
                    sig(paper).add(weight, signal="concept", via=label, via_node=concept, seed=seed)
        return signals
