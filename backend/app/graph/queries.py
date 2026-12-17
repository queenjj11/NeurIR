"""Graph traversal and analytics over SQLite (recursive CTEs, bounded and cycle-safe)."""

from __future__ import annotations

import json
import sqlite3
from typing import Iterable, Optional

from .store import EDGE_TYPES, NODE_TYPES

MAX_DEPTH = 3
MAX_NODES = 400
MAX_EDGES = 2000
# Hard cap on rows a recursive walk may generate, whatever the graph's shape.
WALK_ROW_CAP = 50000


def _placeholders(values: Iterable) -> str:
    return ",".join("?" for _ in values)


def _validate(edge_types: Optional[list[str]], node_types: Optional[list[str]]) -> None:
    for t in edge_types or []:
        if t not in EDGE_TYPES:
            raise ValueError(f"unknown edge type {t!r}")
    for t in node_types or []:
        if t not in NODE_TYPES:
            raise ValueError(f"unknown node type {t!r}")


def nodes_by_id(conn: sqlite3.Connection, ids: list[str]) -> list[dict]:
    if not ids:
        return []
    rows = conn.execute(
        f"""SELECT n.id, n.node_type, n.entity_id, n.label,
                   p.year, p.record_status, p.doi,
                   (SELECT COUNT(*) FROM graph_edges e WHERE e.src_id = n.id OR e.dst_id = n.id) AS degree
            FROM graph_nodes n LEFT JOIN papers p ON n.node_type = 'paper' AND p.id = n.entity_id
            WHERE n.id IN ({_placeholders(ids)})""",
        ids,
    ).fetchall()
    return [_node(r) for r in rows]


def _node(row) -> dict:
    out = {"id": row["id"], "type": row["node_type"], "label": row["label"] or "(untitled reference)",
           "degree": row["degree"]}
    if row["node_type"] == "paper":
        out.update(year=row["year"], record_status=row["record_status"], doi=row["doi"])
    return out


def edges_between(conn: sqlite3.Connection, ids: list[str], edge_types: Optional[list[str]] = None,
                  limit: int = MAX_EDGES) -> list[dict]:
    if not ids:
        return []
    type_sql = f"AND e.edge_type IN ({_placeholders(edge_types)})" if edge_types else ""
    rows = conn.execute(
        f"""SELECT e.id, e.edge_type, e.src_id, e.dst_id, e.context_paper_id, e.attributes,
                   GROUP_CONCAT(DISTINCT v.evidence_type) AS evidence_types,
                   GROUP_CONCAT(DISTINCT v.source) AS sources, COUNT(v.id) AS evidence_count
            FROM graph_edges e LEFT JOIN graph_edge_evidence v ON v.edge_id = e.id
            WHERE e.src_id IN ({_placeholders(ids)}) AND e.dst_id IN ({_placeholders(ids)}) {type_sql}
            GROUP BY e.id ORDER BY e.id LIMIT ?""",
        [*ids, *ids, *(edge_types or []), limit],
    ).fetchall()
    return [_edge(r) for r in rows]


def _edge(row) -> dict:
    evidence_types = sorted((row["evidence_types"] or "").split(",")) if row["evidence_types"] else []
    return {
        "id": row["id"], "type": row["edge_type"], "source": row["src_id"], "target": row["dst_id"],
        "context_paper_id": row["context_paper_id"], "attributes": json.loads(row["attributes"] or "{}"),
        "evidence_types": evidence_types, "sources": sorted((row["sources"] or "").split(",")) if row["sources"] else [],
        "evidence_count": row["evidence_count"],
        # A relationship backed only by a text mention is not a verified use.
        "verified": any(t != "text_mention" for t in evidence_types),
    }


def neighborhood(conn: sqlite3.Connection, seeds: list[str], *, depth: int = 1,
                 edge_types: Optional[list[str]] = None, node_types: Optional[list[str]] = None,
                 limit: int = 150) -> dict:
    """Nodes within `depth` undirected hops of the seeds, nearest first.

    UNION (not UNION ALL) over (node, depth) plus the depth bound makes the
    walk terminate on cyclic graphs; WALK_ROW_CAP bounds it on dense ones.
    """
    _validate(edge_types, node_types)
    depth = max(0, min(depth, MAX_DEPTH))
    limit = max(1, min(limit, MAX_NODES))
    if not seeds:
        return {"nodes": [], "edges": [], "truncated": False}
    type_sql = f"AND e.edge_type IN ({_placeholders(edge_types)})" if edge_types else ""
    rows = conn.execute(
        f"""WITH RECURSIVE walk(node_id, depth) AS (
                SELECT id, 0 FROM graph_nodes WHERE id IN ({_placeholders(seeds)})
                UNION
                SELECT CASE WHEN e.src_id = w.node_id THEN e.dst_id ELSE e.src_id END, w.depth + 1
                FROM walk w JOIN graph_edges e ON (e.src_id = w.node_id OR e.dst_id = w.node_id)
                WHERE w.depth < ? {type_sql}
                LIMIT {WALK_ROW_CAP}
            )
            SELECT w.node_id, MIN(w.depth) AS d FROM walk w JOIN graph_nodes n ON n.id = w.node_id
            {"WHERE n.node_type IN (" + _placeholders(node_types) + ") OR w.depth = 0" if node_types else ""}
            GROUP BY w.node_id ORDER BY d, w.node_id LIMIT ?""",
        [*seeds, depth, *(edge_types or []), *(node_types or []), limit + 1],
    ).fetchall()
    truncated = len(rows) > limit
    ids = [r[0] for r in rows[:limit]]
    depths = {r[0]: r[1] for r in rows[:limit]}
    nodes = nodes_by_id(conn, ids)
    for n in nodes:
        n["depth"] = depths[n["id"]]
    nodes.sort(key=lambda n: (n["depth"], n["id"]))
    return {"nodes": nodes, "edges": edges_between(conn, ids, edge_types), "truncated": truncated}


def citations(conn: sqlite3.Connection, paper_node: str, *, direction: str = "both", depth: int = 1,
              limit: int = 200) -> dict:
    """Directed CITES walk: 'references' follows citing → cited, 'cited_by' the reverse."""
    if direction not in ("references", "cited_by", "both"):
        raise ValueError("direction must be references, cited_by or both")
    depth = max(1, min(depth, 2))
    limit = max(1, min(limit, MAX_NODES))
    found: dict[str, int] = {paper_node: 0}
    truncated = False
    for walk_dir in (("references", "cited_by") if direction == "both" else (direction,)):
        near, far = ("src_id", "dst_id") if walk_dir == "references" else ("dst_id", "src_id")
        rows = conn.execute(
            f"""WITH RECURSIVE walk(node_id, depth) AS (
                    SELECT ?, 0
                    UNION
                    SELECT e.{far}, w.depth + 1 FROM walk w
                    JOIN graph_edges e ON e.edge_type = 'CITES' AND e.{near} = w.node_id
                    WHERE w.depth < ?
                    LIMIT {WALK_ROW_CAP}
                )
                SELECT node_id, MIN(depth) AS d FROM walk WHERE depth > 0
                GROUP BY node_id ORDER BY d, node_id LIMIT ?""",
            (paper_node, depth, limit + 1),
        ).fetchall()
        truncated = truncated or len(rows) > limit
        for node, d in rows[:limit]:
            found.setdefault(node, d)
    ids = list(found)
    nodes = nodes_by_id(conn, ids)
    for n in nodes:
        n["depth"] = found[n["id"]]
    references = conn.execute(
        "SELECT COUNT(*) FROM graph_edges WHERE edge_type = 'CITES' AND src_id = ?", (paper_node,)).fetchone()[0]
    cited_by = conn.execute(
        "SELECT COUNT(*) FROM graph_edges WHERE edge_type = 'CITES' AND dst_id = ?", (paper_node,)).fetchone()[0]
    return {"nodes": nodes, "edges": edges_between(conn, ids, ["CITES"]), "truncated": truncated,
            "counts": {"references_in_graph": references, "cited_by_in_graph": cited_by}}


def connection(conn: sqlite3.Connection, a: str, b: str, *, max_depth: int = 4,
               edge_types: Optional[list[str]] = None) -> dict:
    """Shortest undirected path from a to b (breadth-first, so the first hit is shortest)."""
    _validate(edge_types, None)
    max_depth = max(1, min(max_depth, 4))
    type_sql = f"AND e.edge_type IN ({_placeholders(edge_types)})" if edge_types else ""
    row = conn.execute(
        f"""WITH RECURSIVE walk(node_id, depth, path, edge_path) AS (
                SELECT ?, 0, ',' || ? || ',', ''
                UNION ALL
                SELECT CASE WHEN e.src_id = w.node_id THEN e.dst_id ELSE e.src_id END, w.depth + 1,
                       w.path || CASE WHEN e.src_id = w.node_id THEN e.dst_id ELSE e.src_id END || ',',
                       w.edge_path || e.id || ','
                FROM walk w JOIN graph_edges e ON (e.src_id = w.node_id OR e.dst_id = w.node_id)
                WHERE w.depth < ? AND w.node_id != ? {type_sql}
                  AND instr(w.path, ',' || CASE WHEN e.src_id = w.node_id THEN e.dst_id ELSE e.src_id END || ',') = 0
                LIMIT {WALK_ROW_CAP}
            )
            SELECT path, edge_path, depth FROM walk WHERE node_id = ? ORDER BY depth LIMIT 1""",
        [a, a, max_depth, b, *(edge_types or []), b],
    ).fetchone()
    if not row:
        return {"found": False, "path": [], "edges": [], "max_depth": max_depth}
    path = row["path"].strip(",").split(",")
    edge_ids = [int(x) for x in row["edge_path"].strip(",").split(",") if x]
    nodes = {n["id"]: n for n in nodes_by_id(conn, path)}
    edges = conn.execute(
        f"""SELECT e.id, e.edge_type, e.src_id, e.dst_id, e.context_paper_id, e.attributes,
                   GROUP_CONCAT(DISTINCT v.evidence_type) AS evidence_types,
                   GROUP_CONCAT(DISTINCT v.source) AS sources, COUNT(v.id) AS evidence_count
            FROM graph_edges e LEFT JOIN graph_edge_evidence v ON v.edge_id = e.id
            WHERE e.id IN ({_placeholders(edge_ids)}) GROUP BY e.id""", edge_ids).fetchall()
    by_id = {r["id"]: _edge(r) for r in edges}
    return {"found": True, "length": row["depth"], "path": [nodes[p] for p in path],
            "edges": [by_id[i] for i in edge_ids], "max_depth": max_depth}


_RELATED_SIGNALS = [  # (signal name, edge type whose shared target counts)
    ("shared_concept", "STUDIES_CONCEPT"),
    ("shared_methodology", "USES_METHODOLOGY"),
    ("shared_dataset", "USES_DATASET"),
]


def related_papers(conn: sqlite3.Connection, paper_node: str, *, limit: int = 20) -> list[dict]:
    """Papers sharing graph neighbours with this one, with each signal counted separately.

    Computed on demand; not stored as RELATED_TO (that type needs explicit evidence).
    """
    limit = max(1, min(limit, 100))
    signals: dict[str, dict[str, int]] = {}

    def add(rows, signal):
        for other, count in rows:
            if other != paper_node:
                signals.setdefault(other, {})[signal] = signals.get(other, {}).get(signal, 0) + count

    for signal, edge_type in _RELATED_SIGNALS:
        add(conn.execute(
            """SELECT b.src_id, COUNT(*) FROM graph_edges a JOIN graph_edges b
                 ON b.dst_id = a.dst_id AND b.edge_type = a.edge_type AND b.src_id != a.src_id
               WHERE a.edge_type = ? AND a.src_id = ? GROUP BY b.src_id""", (edge_type, paper_node)), signal)
    add(conn.execute(  # bibliographic coupling: both cite the same paper
        """SELECT b.src_id, COUNT(*) FROM graph_edges a JOIN graph_edges b
             ON b.dst_id = a.dst_id AND b.edge_type = 'CITES' AND b.src_id != a.src_id
           WHERE a.edge_type = 'CITES' AND a.src_id = ? GROUP BY b.src_id""", (paper_node,)), "shared_reference")
    add(conn.execute(  # co-citation: cited together by the same paper
        """SELECT b.dst_id, COUNT(*) FROM graph_edges a JOIN graph_edges b
             ON b.src_id = a.src_id AND b.edge_type = 'CITES' AND b.dst_id != a.dst_id
           WHERE a.edge_type = 'CITES' AND a.dst_id = ? GROUP BY b.dst_id""", (paper_node,)), "co_cited")
    add(conn.execute(
        """SELECT CASE WHEN src_id = ? THEN dst_id ELSE src_id END, 1 FROM graph_edges
           WHERE edge_type = 'CITES' AND (src_id = ? OR dst_id = ?)""", (paper_node,) * 3), "direct_citation")
    add(conn.execute(
        """SELECT b.src_id, COUNT(*) FROM graph_edges a JOIN graph_edges b
             ON b.dst_id = a.dst_id AND b.edge_type = 'AUTHORED_BY' AND b.src_id != a.src_id
           WHERE a.edge_type = 'AUTHORED_BY' AND a.src_id = ? GROUP BY b.src_id""", (paper_node,)), "shared_author")
    ranked = sorted(signals.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))[:limit]
    nodes = {n["id"]: n for n in nodes_by_id(conn, [k for k, _ in ranked])}
    return [{"paper": nodes[k], "shared_total": sum(v.values()), "signals": v} for k, v in ranked if k in nodes]


def author_network(conn: sqlite3.Connection, author_node: str, *, limit: int = 100) -> dict:
    limit = max(1, min(limit, MAX_NODES))
    papers = [r[0] for r in conn.execute(
        "SELECT src_id FROM graph_edges WHERE edge_type = 'AUTHORED_BY' AND dst_id = ? ORDER BY src_id LIMIT ?",
        (author_node, limit))]
    coauthors = conn.execute(
        f"""SELECT dst_id, COUNT(DISTINCT src_id) AS shared FROM graph_edges
            WHERE edge_type = 'AUTHORED_BY' AND src_id IN ({_placeholders(papers)}) AND dst_id != ?
            GROUP BY dst_id ORDER BY shared DESC, dst_id LIMIT ?""", [*papers, author_node, limit]).fetchall() if papers else []
    affiliations = conn.execute(
        """SELECT e.dst_id, e.context_paper_id FROM graph_edges e
           WHERE e.edge_type = 'AFFILIATED_WITH' AND e.src_id = ? ORDER BY e.dst_id""", (author_node,)).fetchall()
    ids = [author_node, *papers, *[r[0] for r in coauthors], *{r[0] for r in affiliations}]
    ids = list(dict.fromkeys(ids))
    return {
        "nodes": nodes_by_id(conn, ids),
        "edges": edges_between(conn, ids, ["AUTHORED_BY", "AFFILIATED_WITH"]),
        "papers": len(papers),
        "coauthors": [{"id": r[0], "shared_papers": r[1]} for r in coauthors],
        "affiliations": [{"institution": r[0], "paper": f"paper:{r[1]}"} for r in affiliations],
    }


def concept_overview(conn: sqlite3.Connection, concept_node: str, *, limit: int = 50) -> dict:
    limit = max(1, min(limit, 200))
    papers = [r[0] for r in conn.execute(
        "SELECT src_id FROM graph_edges WHERE edge_type = 'STUDIES_CONCEPT' AND dst_id = ? ORDER BY src_id LIMIT ?",
        (concept_node, limit))]
    def co(edge_type):
        if not papers:
            return []
        rows = conn.execute(
            f"""SELECT dst_id, COUNT(DISTINCT src_id) FROM graph_edges
                WHERE edge_type = ? AND src_id IN ({_placeholders(papers)}) AND dst_id != ?
                GROUP BY dst_id ORDER BY 2 DESC, dst_id LIMIT 25""", [edge_type, *papers, concept_node]).fetchall()
        labels = {n["id"]: n["label"] for n in nodes_by_id(conn, [r[0] for r in rows])}
        return [{"id": r[0], "label": labels.get(r[0]), "papers": r[1]} for r in rows]
    return {"papers": nodes_by_id(conn, papers), "co_occurring_concepts": co("STUDIES_CONCEPT"),
            "methodologies": co("USES_METHODOLOGY"), "datasets": co("USES_DATASET")}


def search_nodes(conn: sqlite3.Connection, q: str, *, node_types: Optional[list[str]] = None,
                 limit: int = 20) -> list[dict]:
    _validate(None, node_types)
    limit = max(1, min(limit, 100))
    pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    type_sql = f"AND node_type IN ({_placeholders(node_types)})" if node_types else ""
    ids = [r[0] for r in conn.execute(
        f"""SELECT n.id FROM graph_nodes n
            WHERE n.label LIKE ? ESCAPE '\\' {type_sql}
            ORDER BY (SELECT COUNT(*) FROM graph_edges e WHERE e.src_id = n.id OR e.dst_id = n.id) DESC, n.label
            LIMIT ?""", [pattern, *(node_types or []), limit])]
    order = {k: i for i, k in enumerate(ids)}
    return sorted(nodes_by_id(conn, ids), key=lambda n: order[n["id"]])


def stats(conn: sqlite3.Connection, *, top: int = 10) -> dict:
    top = max(1, min(top, 50))
    node_counts = {t: 0 for t in NODE_TYPES}
    node_counts.update({r[0]: r[1] for r in conn.execute("SELECT node_type, COUNT(*) FROM graph_nodes GROUP BY node_type")})
    edge_counts = {t: 0 for t in EDGE_TYPES}
    edge_counts.update({r[0]: r[1] for r in conn.execute("SELECT edge_type, COUNT(*) FROM graph_edges GROUP BY edge_type")})
    evidence = {r[0]: r[1] for r in conn.execute(
        "SELECT evidence_type, COUNT(*) FROM graph_edge_evidence GROUP BY evidence_type")}
    degree_rows = conn.execute(
        """SELECT node_id, COUNT(*) AS degree FROM (
               SELECT src_id AS node_id FROM graph_edges UNION ALL SELECT dst_id FROM graph_edges)
           GROUP BY node_id ORDER BY degree DESC, node_id LIMIT ?""", (top,)).fetchall()
    cited_rows = conn.execute(
        """SELECT dst_id, COUNT(*) AS c FROM graph_edges WHERE edge_type = 'CITES'
           GROUP BY dst_id ORDER BY c DESC, dst_id LIMIT ?""", (top,)).fetchall()
    labels = {n["id"]: n for n in nodes_by_id(conn, [r[0] for r in degree_rows] + [r[0] for r in cited_rows])}
    status = {r[0]: r[1] for r in conn.execute("SELECT record_status, COUNT(*) FROM papers GROUP BY record_status")}
    return {
        "nodes": node_counts,
        "edges": edge_counts,
        "evidence_types": evidence,
        "papers_by_status": status,
        "total_nodes": sum(node_counts.values()),
        "total_edges": sum(edge_counts.values()),
        "most_connected": [{**labels[r[0]], "degree": r[1]} for r in degree_rows if r[0] in labels],
        "most_cited_in_graph": [{**labels[r[0]], "citations_in_graph": r[1]} for r in cited_rows if r[0] in labels],
        "identity_review_queue": {
            "papers": conn.execute("SELECT COUNT(*) FROM paper_identity_candidates WHERE status = 'unreviewed'").fetchone()[0],
            "authors": conn.execute("SELECT COUNT(*) FROM author_identity_candidates WHERE status = 'unreviewed'").fetchone()[0],
        },
        "provenance": {
            "all_counts": "calculated from the local graph database",
            "citations_in_graph": "CITES edges stored locally; depends on which papers were ingested and whether citation links were fetched",
            "external_citation_count": "reported by the source provider; shown separately on paper details, never mixed into graph counts",
        },
    }


def node_details(conn: sqlite3.Connection, node: str) -> Optional[dict]:
    row = conn.execute("SELECT * FROM graph_nodes WHERE id = ?", (node,)).fetchone()
    if not row:
        return None
    base = nodes_by_id(conn, [node])[0]
    entity = row["entity_id"]
    table = {"paper": "papers", "author": "authors", "institution": "institutions", "concept": "concepts",
             "methodology": "methodologies", "dataset": "datasets"}[row["node_type"]]
    record = dict(conn.execute(f"SELECT * FROM {table} WHERE id = ?", (entity,)).fetchone())
    record.pop("raw_metadata", None)
    degree = {r[0]: r[1] for r in conn.execute(
        """SELECT edge_type || CASE WHEN src_id = ? THEN ':out' ELSE ':in' END, COUNT(*) FROM graph_edges
           WHERE src_id = ? OR dst_id = ? GROUP BY 1""", (node, node, node))}
    details = {**base, "attributes": record, "degree_by_type": degree}
    details["possible_duplicates"] = _possible_duplicates(conn, row["node_type"], entity)
    if row["node_type"] == "paper":
        details["identifiers"] = [dict(r) for r in conn.execute(
            "SELECT scheme, value, source FROM paper_identifiers WHERE paper_id = ? ORDER BY scheme, value", (entity,))]
        details["provenance"] = [dict(r) for r in conn.execute(
            """SELECT source, source_record_id, matched_by, first_seen_at, last_seen_at
               FROM paper_provenance WHERE paper_id = ? ORDER BY id""", (entity,))]
        details["external_citation_counts"] = [
            {"source": r[0], "count": r[1], "provenance": "external"} for r in conn.execute(
                """SELECT source, external_citation_count FROM paper_provenance
                   WHERE paper_id = ? AND external_citation_count IS NOT NULL ORDER BY source""", (entity,))]
        details["citations_in_graph"] = {
            "cited_by": degree.get("CITES:in", 0), "references": degree.get("CITES:out", 0), "provenance": "calculated"}
    elif row["node_type"] == "author":
        details["identifiers"] = [dict(r) for r in conn.execute(
            "SELECT scheme, value, source FROM author_identifiers WHERE author_id = ? ORDER BY scheme", (entity,))]
        details["provenance"] = [dict(r) for r in conn.execute(
            """SELECT raw_name, source, source_record_id, paper_id, affiliation, matched_by, observed_at
               FROM author_provenance WHERE author_id = ? ORDER BY id LIMIT 100""", (entity,))]
    else:
        details["identifiers"] = [dict(r) for r in conn.execute(
            "SELECT scheme, value, source FROM entity_identifiers WHERE node_id = ? ORDER BY scheme", (node,))]
    return details


def _possible_duplicates(conn: sqlite3.Connection, node_type: str, entity: str) -> list[dict]:
    """Unreviewed identity candidates involving this paper or author (never merged)."""
    table = {"paper": ("paper_identity_candidates", "paper_id"), "author": ("author_identity_candidates", "author_id")}
    if node_type not in table:
        return []
    name, col = table[node_type]
    rows = conn.execute(
        f"""SELECT CASE WHEN {col}_a = ? THEN {col}_b ELSE {col}_a END AS other, reason FROM {name}
            WHERE ({col}_a = ? OR {col}_b = ?) AND status = 'unreviewed' ORDER BY other""",
        (entity, entity, entity)).fetchall()
    nodes = {n["id"]: n for n in nodes_by_id(conn, [f"{node_type}:{r['other']}" for r in rows])}
    return [{"node": nodes.get(f"{node_type}:{r['other']}"), "reason": r["reason"]} for r in rows]


def node_edges(conn: sqlite3.Connection, node: str, *, direction: str = "both",
               edge_types: Optional[list[str]] = None, limit: int = 50, offset: int = 0) -> dict:
    _validate(edge_types, None)
    if direction not in ("in", "out", "both"):
        raise ValueError("direction must be in, out or both")
    limit = max(1, min(limit, 200))
    where = {"out": "e.src_id = ?", "in": "e.dst_id = ?", "both": "(e.src_id = ? OR e.dst_id = ?)"}[direction]
    params: list = [node] * (2 if direction == "both" else 1)
    type_sql = f"AND e.edge_type IN ({_placeholders(edge_types)})" if edge_types else ""
    total = conn.execute(f"SELECT COUNT(*) FROM graph_edges e WHERE {where} {type_sql}",
                         [*params, *(edge_types or [])]).fetchone()[0]
    rows = conn.execute(
        f"""SELECT e.id, e.edge_type, e.src_id, e.dst_id, e.context_paper_id, e.attributes,
                   GROUP_CONCAT(DISTINCT v.evidence_type) AS evidence_types,
                   GROUP_CONCAT(DISTINCT v.source) AS sources, COUNT(v.id) AS evidence_count
            FROM graph_edges e LEFT JOIN graph_edge_evidence v ON v.edge_id = e.id
            WHERE {where} {type_sql} GROUP BY e.id ORDER BY e.edge_type, e.id LIMIT ? OFFSET ?""",
        [*params, *(edge_types or []), limit, max(0, offset)]).fetchall()
    edges = [_edge(r) for r in rows]
    for e in edges:
        e["evidence"] = [dict(r) for r in conn.execute(
            """SELECT source, evidence_type, source_record_id, confidence, evidence_text, extraction_method,
                      created_at, updated_at FROM graph_edge_evidence WHERE edge_id = ? ORDER BY id""", (e["id"],))]
    others = {e["target"] if e["source"] == node else e["source"] for e in edges}
    return {"total": total, "edges": edges, "nodes": nodes_by_id(conn, list(others))}
