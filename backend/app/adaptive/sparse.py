"""BM25F sparse retrieval over an in-memory inverted index.

Simple BM25F (Robertson, Zaragoza & Taylor 2004; Zaragoza et al. 2004): per-field
term frequencies are length-normalised and weighted, summed into one pseudo
frequency, and saturated once:

    tf~(t,d) = Σ_f w_f · tf(t,f,d) / (1 − b_f + b_f · len(f,d) / avglen_f)
    score(q,d) = Σ_t q_t · idf(t) · tf~ / (k1 + tf~)
    idf(t) = ln(1 + (N − df + 0.5) / (df + 0.5))

This keeps a title match more influential than an abstract match without adding
two separately normalised BM25 scores, and without saturating each field apart.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Optional

from .documents import Document
from .text import ANALYZER_VERSION, analyze

DEFAULT_FIELD_WEIGHTS = {"title": 2.0, "abstract": 1.0, "keywords": 1.5, "concepts": 1.5,
                         "methodologies": 1.5, "datasets": 1.5, "authors": 0.0}


@dataclass
class SparseHit:
    index: int
    score: float
    matched: dict[str, list[str]] = field(default_factory=dict)  # field → matched (stemmed) query terms


class BM25FIndex:
    def __init__(self, documents: list[Document], *, field_weights: Optional[dict[str, float]] = None,
                 k1: float = 1.2, b: float = 0.75):
        self.documents = documents
        self.field_weights = {f: w for f, w in (field_weights or DEFAULT_FIELD_WEIGHTS).items() if w > 0}
        self.k1, self.b = k1, b
        self.postings: dict[str, list[tuple[int, dict[str, int]]]] = defaultdict(list)
        self.lengths: dict[str, list[int]] = {f: [] for f in self.field_weights}
        for i, doc in enumerate(documents):
            per_field: dict[str, Counter] = {}
            for f in self.field_weights:
                toks = analyze(doc.field_text(f))
                self.lengths[f].append(len(toks))
                per_field[f] = Counter(toks)
            terms = set().union(*per_field.values()) if per_field else set()
            for t in terms:
                self.postings[t].append((i, {f: c[t] for f, c in per_field.items() if c.get(t)}))
        n = max(1, len(documents))
        self.avg = {f: (sum(v) / n) or 1.0 for f, v in self.lengths.items()}
        self.n_docs = len(documents)

    def config(self) -> dict:
        return {"model": "BM25F", "k1": self.k1, "b": self.b, "field_weights": self.field_weights,
                "analyzer": ANALYZER_VERSION, "documents": self.n_docs}

    def idf(self, term: str) -> float:
        df = len(self.postings.get(term, ()))
        return math.log(1.0 + (self.n_docs - df + 0.5) / (df + 0.5))

    def score_terms(self, weighted_terms: dict[str, float], *, restrict: Optional[Iterable[int]] = None) -> dict[int, SparseHit]:
        allowed = set(restrict) if restrict is not None else None
        hits: dict[int, SparseHit] = {}
        for term, q_weight in weighted_terms.items():
            postings = self.postings.get(term)
            if not postings or q_weight <= 0:
                continue
            idf = self.idf(term)
            for doc_idx, tfs in postings:
                if allowed is not None and doc_idx not in allowed:
                    continue
                pseudo = 0.0
                for f, tf in tfs.items():
                    norm = 1.0 - self.b + self.b * self.lengths[f][doc_idx] / self.avg[f]
                    pseudo += self.field_weights[f] * tf / norm
                contribution = q_weight * idf * pseudo / (self.k1 + pseudo)
                hit = hits.get(doc_idx)
                if hit is None:
                    hit = hits[doc_idx] = SparseHit(doc_idx, 0.0)
                hit.score += contribution
                for f in tfs:
                    hit.matched.setdefault(f, []).append(term)
        return hits

    def search(self, weighted_terms: dict[str, float], k: int = 100, *,
               restrict: Optional[Iterable[int]] = None) -> list[SparseHit]:
        hits = self.score_terms(weighted_terms, restrict=restrict)
        # Ties are broken by document position, so results are deterministic.
        return sorted(hits.values(), key=lambda h: (-h.score, h.index))[:k]
