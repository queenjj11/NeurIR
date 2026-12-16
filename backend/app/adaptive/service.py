"""Corpus assembly for the live API: provider results merged with stored graph papers.

Live search returns 20–120 provider records per query. The local knowledge
graph holds papers ingested earlier, with typed concepts, methods, datasets,
authors and citations. Both become ``Document``s. Live records that are already
in the graph (matched by DOI, arXiv ID, PMID or PMCID, never by title) are
merged with their stored version instead of appearing twice.
"""
from __future__ import annotations

import sqlite3
import threading
from typing import Optional

from ..database.identity import collect_paper_identifiers
from ..graph.adapters import PLACEHOLDER_URLS
from ..graph.gazetteer import find_mentions
from ..schemas import Paper
from .documents import Document

_STRONG = ("doi", "arxiv", "pmid", "pmcid")
_local_cache: dict[str, tuple[tuple, list[Document]]] = {}
_lock = threading.Lock()


def paper_identifiers(paper: Paper) -> dict[str, str]:
    """Normalised strong identifiers of a provider record (malformed values are skipped)."""
    found: dict[str, str] = {}
    candidates = {"doi": paper.doi, **{k: v for k, v in paper.external_ids.items() if k in _STRONG}}
    for scheme, value in candidates.items():
        if not value:
            continue
        try:
            pairs = collect_paper_identifiers(**{"arxiv_id" if scheme == "arxiv" else scheme: value})
        except (ValueError, TypeError):
            continue
        for s, v in pairs:
            found.setdefault(s, v)
    if paper.url and paper.url not in PLACEHOLDER_URLS:
        try:
            for s, v in collect_paper_identifiers(url=paper.url):
                if s in _STRONG:
                    found.setdefault(s, v)
        except ValueError:
            pass
    return found


def paper_to_document(paper: Paper) -> Document:
    text = f"{paper.title}. {paper.abstract}"
    return Document(
        id=paper.id, title=paper.title or "", abstract=paper.abstract or "",
        keywords=[s.label for s in paper.subjects],
        methodologies=[n for n, _ in find_mentions(text, "methodology")],
        datasets=[n for n, _ in find_mentions(text, "dataset")],
        authors=list(paper.authors), year=paper.year, identifiers=paper_identifiers(paper),
        origin="live", payload=paper,
    )


def _local_version(conn: sqlite3.Connection) -> tuple:
    return tuple(conn.execute(
        """SELECT (SELECT COUNT(*) FROM papers), (SELECT MAX(updated_at) FROM papers),
                  (SELECT COUNT(*) FROM graph_edges), (SELECT MAX(updated_at) FROM graph_edges)""").fetchone())


def local_documents(conn: sqlite3.Connection, *, db_key: str, limit: int = 20000) -> list[Document]:
    """Complete papers stored in the knowledge graph, with their typed metadata. Cached per data version."""
    version = _local_version(conn)
    with _lock:
        hit = _local_cache.get(db_key)
        if hit and hit[0] == version:
            return hit[1]
    rows = conn.execute(
        """SELECT id, title, abstract, year, source FROM papers
           WHERE record_status = 'complete' AND title IS NOT NULL ORDER BY year DESC, id LIMIT ?""", (limit,)).fetchall()
    docs: dict[str, Document] = {}
    for pid, title, abstract, year, source in rows:
        docs[f"paper:{pid}"] = Document(id=f"graph:{pid}", title=title or "", abstract=abstract or "", year=year,
                                        graph_node=f"paper:{pid}", origin="local_graph",
                                        payload={"paper_id": pid, "source": source})
    if docs:
        field_for = {"STUDIES_CONCEPT": "concepts", "USES_METHODOLOGY": "methodologies",
                     "USES_DATASET": "datasets", "AUTHORED_BY": "authors"}
        for src, etype, label in conn.execute(
                """SELECT e.src_id, e.edge_type, n.label FROM graph_edges e JOIN graph_nodes n ON n.id = e.dst_id
                   WHERE e.edge_type IN ('STUDIES_CONCEPT', 'USES_METHODOLOGY', 'USES_DATASET', 'AUTHORED_BY')
                   ORDER BY e.src_id, CAST(json_extract(e.attributes, '$.position') AS INTEGER), n.label"""):
            doc = docs.get(src)
            if doc is not None:
                getattr(doc, field_for[etype]).append(label)
        for pid, scheme, value in conn.execute(
                "SELECT paper_id, scheme, value FROM paper_identifiers WHERE scheme IN ('doi','arxiv','pmid','pmcid')"):
            doc = docs.get(f"paper:{pid}")
            if doc is not None:
                doc.identifiers.setdefault(scheme, value)
    out = list(docs.values())
    with _lock:
        _local_cache[db_key] = (version, out)
    return out


def merge_corpus(live: list[Document], local: list[Document]) -> tuple[list[Document], dict]:
    """Deduplicate by strong identifier. Live wins for display; the stored paper supplies graph metadata."""
    index: dict[tuple[str, str], int] = {}
    merged: list[Document] = []
    stats = {"live": len(live), "local": len(local), "live_duplicates": 0, "live_matched_to_graph": 0}

    def find(doc: Document) -> Optional[int]:
        for item in doc.identifiers.items():
            if item in index:
                return index[item]
        return None

    for doc in live:
        pos = find(doc)
        if pos is not None:
            stats["live_duplicates"] += 1
            kept = merged[pos]
            kept.abstract = kept.abstract or doc.abstract
            kept.keywords = list(dict.fromkeys(kept.keywords + doc.keywords))
            for item in doc.identifiers.items():
                index.setdefault(item, pos)
            continue
        index.update({item: len(merged) for item in doc.identifiers.items()})
        merged.append(doc)
    for doc in local:
        pos = find(doc)
        if pos is not None:
            kept = merged[pos]
            if kept.graph_node is None:
                stats["live_matched_to_graph"] += 1
            kept.graph_node = doc.graph_node
            kept.origin = "live+graph"
            for name in ("concepts", "methodologies", "datasets"):
                setattr(kept, name, list(dict.fromkeys(getattr(kept, name) + getattr(doc, name))))
            continue
        index.update({item: len(merged) for item in doc.identifiers.items()})
        merged.append(doc)
    stats["corpus"] = len(merged)
    return merged, stats
