"""Optional approximate nearest-neighbour (ANN) index for dense retrieval.

HNSW graph search (Malkov & Yashunin) via ``hnswlib`` with inner-product space over
normalised vectors (= cosine). Every vector carries an explicit integer label; a manifest
records the document id for every label, the model id and the vector dimension, so a
saved index is checked against the corpus and model before use. A mismatch means
"rebuild", never "use anyway".

Why hnswlib rather than FAISS: the PyPI wheels of PyTorch and faiss-cpu both bundle their
own OpenMP runtime on macOS, and initialising both aborts the process ("OMP: Error #15").
The bi-encoder runs on PyTorch, so FAISS cannot share the process safely; the only escape
hatch (KMP_DUPLICATE_LIB_OK) is documented as unsafe. hnswlib implements the same HNSW
algorithm without OpenMP and supports deletion natively.

Removal uses hnswlib's deletion marks (excluded from results). Space is reclaimed by
``compact`` once deleted vectors exceed ``COMPACT_FRACTION`` of the index. Builds use a
fixed random seed, so the same vectors give the same graph.

hnswlib is optional (``backend/requirements-neural.txt``); ``ann_available()`` reports
whether it can be imported and callers fall back to exact search when it cannot.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Iterable, Optional

ANN_VERSION = "neurir-hnsw:v1"
COMPACT_FRACTION = 0.10
SEED = 42


def ann_available() -> tuple[bool, str]:
    try:
        import hnswlib  # noqa: F401
        return True, "available"
    except ImportError:
        return False, "hnswlib_not_installed"


def _ids_hash(doc_ids: Iterable[str]) -> str:
    h = hashlib.sha256()
    for d in doc_ids:
        h.update(d.encode())
        h.update(b"\0")
    return h.hexdigest()


class HnswIndex:
    def __init__(self, dimension: int, *, model_id: str, m: int = 32, ef_construction: int = 200, ef_search: int = 128,
                 capacity: int = 1024, threads: Optional[int] = None):
        import hnswlib
        self.hnswlib = hnswlib
        self.dimension, self.model_id = dimension, model_id
        self.m, self.ef_construction, self.ef_search = m, ef_construction, ef_search
        self.threads = threads or int(os.getenv("NEURIR_ANN_THREADS", "1"))
        self.index = self._new_index(capacity)
        self.doc_ids: dict[int, str] = {}     # label → document id
        self.by_doc: dict[str, int] = {}      # document id → label (live documents only)
        self.removed: set[int] = set()
        self.next_id = 0
        self.build_ms: Optional[float] = None

    def _new_index(self, capacity: int):
        idx = self.hnswlib.Index(space="ip", dim=self.dimension)
        idx.init_index(max_elements=max(1, capacity), ef_construction=self.ef_construction, M=self.m, random_seed=SEED)
        idx.set_ef(self.ef_search)
        idx.set_num_threads(self.threads)
        return idx

    # -- construction --------------------------------------------------------------------
    @classmethod
    def build(cls, vectors, doc_ids: list[str], *, model_id: str, **params) -> "HnswIndex":
        import numpy as np
        mat = np.asarray(vectors, dtype=np.float32)
        if mat.ndim != 2 or mat.shape[0] != len(doc_ids):
            raise ValueError("vectors and doc_ids must align")
        idx = cls(mat.shape[1], model_id=model_id, capacity=len(doc_ids), **params)
        t = time.perf_counter()
        idx.add(mat, doc_ids)
        idx.build_ms = round((time.perf_counter() - t) * 1000, 1)
        return idx

    def add(self, vectors, doc_ids: list[str]) -> None:
        import numpy as np
        mat = np.asarray(vectors, dtype=np.float32).reshape(-1, self.dimension)
        if len(doc_ids) != mat.shape[0]:
            raise ValueError("vectors and doc_ids must align")
        dup = [d for d in doc_ids if d in self.by_doc]
        if dup:
            raise ValueError(f"documents already indexed: {dup[:3]} (remove them first)")
        needed = self.index.get_current_count() + len(doc_ids)
        if needed > self.index.get_max_elements():
            self.index.resize_index(max(needed, 2 * self.index.get_max_elements()))
        labels = np.arange(self.next_id, self.next_id + len(doc_ids), dtype=np.int64)
        self.index.add_items(mat, labels)
        for label, d in zip(labels.tolist(), doc_ids):
            self.doc_ids[label] = d
            self.by_doc[d] = label
        self.next_id += len(doc_ids)

    def remove(self, doc_ids: Iterable[str]) -> int:
        n = 0
        for d in doc_ids:
            label = self.by_doc.pop(d, None)
            if label is not None:
                self.index.mark_deleted(label)
                self.removed.add(label)
                n += 1
        return n

    @property
    def size(self) -> int:
        return len(self.by_doc)

    def needs_compaction(self) -> bool:
        return len(self.removed) > COMPACT_FRACTION * max(1, len(self.doc_ids))

    def compact(self) -> None:
        """Rebuild the graph from live vectors only (labels of live documents are kept)."""
        import numpy as np
        live = sorted(label for label in self.doc_ids if label not in self.removed)
        vecs = np.asarray(self.index.get_items(live), dtype=np.float32) if live else np.zeros((0, self.dimension), np.float32)
        self.index = self._new_index(max(1, len(live)))
        if live:
            self.index.add_items(vecs, np.asarray(live, dtype=np.int64))
        self.doc_ids = {label: self.doc_ids[label] for label in live}
        self.removed = set()

    # -- search ------------------------------------------------------------------------------
    def search(self, query_vec, k: int) -> list[tuple[str, float]]:
        import numpy as np
        k = min(k, self.size)
        if k <= 0:
            return []
        self.index.set_ef(max(self.ef_search, k))
        labels, dist = self.index.knn_query(np.asarray(query_vec, dtype=np.float32).reshape(1, -1), k=k)
        # hnswlib's "ip" space returns 1 - <q, x>; convert back to cosine similarity.
        return [(self.doc_ids[int(lab)], float(1.0 - d)) for lab, d in zip(labels[0].tolist(), dist[0].tolist())]

    def memory_bytes(self) -> int:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "i.bin"
            self.index.save_index(str(p))
            return p.stat().st_size

    # -- persistence -------------------------------------------------------------------------
    def manifest(self) -> dict:
        live = [self.doc_ids[v] for v in sorted(self.doc_ids) if v not in self.removed]
        return {"version": ANN_VERSION, "library": "hnswlib", "model_id": self.model_id, "dimension": self.dimension,
                "params": {"m": self.m, "ef_construction": self.ef_construction, "ef_search": self.ef_search, "seed": SEED},
                "count": len(live), "doc_ids_sha256": _ids_hash(sorted(live)),
                "id_map": {str(v): d for v, d in self.doc_ids.items()}, "removed": sorted(self.removed),
                "next_id": self.next_id}

    def save(self, directory: str | Path) -> None:
        d = Path(directory)
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "index.hnsw.tmp"
        self.index.save_index(str(tmp))
        tmp.replace(d / "index.hnsw")
        (d / "manifest.json").write_text(json.dumps(self.manifest()))

    @classmethod
    def load(cls, directory: str | Path, *, model_id: str, doc_ids: Optional[list[str]] = None) -> tuple[Optional["HnswIndex"], str]:
        """Load a saved index, or return (None, reason) when it is missing or does not match."""
        d = Path(directory)
        ok, why = ann_available()
        if not ok:
            return None, why
        if not (d / "index.hnsw").exists() or not (d / "manifest.json").exists():
            return None, "no_saved_index"
        man = json.loads((d / "manifest.json").read_text())
        if man.get("version") != ANN_VERSION:
            return None, "index_version_mismatch"
        if man.get("model_id") != model_id:
            return None, "model_mismatch"
        if doc_ids is not None and man.get("doc_ids_sha256") != _ids_hash(sorted(doc_ids)):
            return None, "corpus_mismatch"
        p = man["params"]
        idx = cls(man["dimension"], model_id=model_id, m=p["m"], ef_construction=p["ef_construction"], ef_search=p["ef_search"])
        idx.index = idx.hnswlib.Index(space="ip", dim=man["dimension"])
        idx.index.load_index(str(d / "index.hnsw"), max_elements=max(1, len(man["id_map"])))
        idx.index.set_ef(idx.ef_search)
        idx.index.set_num_threads(idx.threads)
        if idx.index.get_current_count() != len(man["id_map"]):
            return None, "index_manifest_size_mismatch"
        idx.doc_ids = {int(v): doc for v, doc in man["id_map"].items()}
        idx.removed = set(man["removed"])
        idx.by_doc = {doc: v for v, doc in idx.doc_ids.items() if v not in idx.removed}
        idx.next_id = man["next_id"]
        return idx, "loaded"
