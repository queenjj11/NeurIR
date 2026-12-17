"""The document representation shared by every retrieval stage."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

FIELDS = ("title", "abstract", "keywords", "concepts", "methodologies", "datasets", "authors")


@dataclass
class Document:
    id: str
    title: str = ""
    abstract: str = ""
    keywords: list[str] = field(default_factory=list)
    concepts: list[str] = field(default_factory=list)
    methodologies: list[str] = field(default_factory=list)
    datasets: list[str] = field(default_factory=list)
    authors: list[str] = field(default_factory=list)
    year: Optional[int] = None
    identifiers: dict[str, str] = field(default_factory=dict)
    graph_node: Optional[str] = None        # "paper:<uuid>" when the paper is in the knowledge graph
    origin: str = "corpus"                   # live | local_graph | corpus
    payload: Any = None                      # e.g. the provider Paper for live results

    def field_text(self, name: str) -> str:
        value = getattr(self, name)
        return " ; ".join(value) if isinstance(value, list) else (value or "")

    def dense_text(self) -> str:
        title, abstract = (self.title or "").strip(), (self.abstract or "").strip()
        return (title + ". " + abstract).strip(" .") if abstract else title

    def missing_metadata(self) -> list[str]:
        return [f for f in ("title", "abstract", "year") if not getattr(self, f)]
