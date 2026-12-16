"""Dense bi-encoder retrieval with a persistent embedding cache.

Encoders: SentenceTransformers (local, CPU by default) or an Ollama embedding
endpoint. Embeddings are L2-normalised, so the inner product is cosine
similarity, and search is exact (brute-force) top-k. That is fast enough for
the corpora here (≤ tens of thousands of abstracts). An ANN index (FAISS, HNSW) is
the documented next step for larger corpora.

Vectors are cached in SQLite keyed by (model id, SHA-256 of the encoded text),
so a paper is encoded once per model and text version.
"""
from __future__ import annotations

import array
import hashlib
import math
import os
import sqlite3
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional, Protocol

import httpx

try:  # NumPy is present whenever SentenceTransformers is; the Ollama path works without it.
    import numpy as np
except ImportError:  # pragma: no cover - exercised only on minimal installs
    np = None


@dataclass(frozen=True)
class ModelSpec:
    name: str
    query_prefix: str = ""
    document_prefix: str = ""
    note: str = ""


MODEL_REGISTRY: dict[str, ModelSpec] = {s.name: s for s in [
    ModelSpec("sentence-transformers/all-MiniLM-L6-v2", note="384-d; base model of experiments/train_biencoder.py; general-domain"),
    ModelSpec("BAAI/bge-small-en-v1.5", "Represent this sentence for searching relevant passages: ", "",
              "384-d; trained for retrieval with a query instruction"),
    ModelSpec("intfloat/e5-small-v2", "query: ", "passage: ", "384-d; requires query/passage prefixes"),
    ModelSpec("nomic-embed-text", "search_query: ", "search_document: ", "768-d via Ollama; requires task prefixes"),
]}
DEFAULT_DENSE_MODEL = "BAAI/bge-small-en-v1.5"


def model_spec(name: str) -> ModelSpec:
    if name in MODEL_REGISTRY:
        return MODEL_REGISTRY[name]
    base = name.split(":")[0]
    return MODEL_REGISTRY.get(base, ModelSpec(name, note="unregistered model: no prefixes applied"))


class Encoder(Protocol):
    model_id: str
    dimension: int

    def encode(self, texts: list[str], *, kind: str) -> list[list[float]]: ...


def _hf_revision(name: str) -> Optional[str]:
    """Commit hash of the locally cached Hugging Face snapshot (None for local paths)."""
    try:
        from huggingface_hub import try_to_load_from_cache
        path = try_to_load_from_cache(name, "config.json")
        if isinstance(path, str):
            return os.path.basename(os.path.dirname(path))
    except Exception:
        pass
    return None


@lru_cache(maxsize=4)
def _load_sentence_transformer(name: str, device: str):
    import torch
    from sentence_transformers import SentenceTransformer
    torch.manual_seed(0)
    return SentenceTransformer(name, device=device)


class SentenceTransformerEncoder:
    provider = "sentence-transformers"

    def __init__(self, name: str, *, device: str = "cpu", batch_size: int = 32):
        self.spec = model_spec(name)
        self.model = _load_sentence_transformer(name, device)
        self.device, self.batch_size = device, batch_size
        self.dimension = int(self.model.get_sentence_embedding_dimension() or 0)
        self.revision = _hf_revision(name)
        self.model_id = f"st:{name}@{self.revision or 'local'}"

    def encode(self, texts: list[str], *, kind: str) -> list[list[float]]:
        prefix = self.spec.query_prefix if kind == "query" else self.spec.document_prefix
        vecs = self.model.encode([prefix + t for t in texts], batch_size=self.batch_size, normalize_embeddings=True,
                                 show_progress_bar=False, convert_to_numpy=True)
        return [v.astype("float32").tolist() for v in vecs]


class OllamaEncoder:
    provider = "ollama"

    def __init__(self, name: str, *, url: Optional[str] = None, timeout: float = 120.0, batch_size: int = 32):
        self.spec = model_spec(name)
        self.name, self.batch_size = name, batch_size
        self.url = (url or os.getenv("NEURIR_OLLAMA_URL", "http://127.0.0.1:11434")).rstrip("/")
        self.timeout = timeout
        probe = self._embed(["dimension probe"])
        self.dimension = len(probe[0])
        self.revision = None
        self.model_id = f"ollama:{name}"

    def _embed(self, inputs: list[str]) -> list[list[float]]:
        with httpx.Client(timeout=self.timeout) as client:
            r = client.post(f"{self.url}/api/embed", json={"model": self.name, "input": inputs, "truncate": True})
            r.raise_for_status()
        vectors = r.json().get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(inputs):
            raise ValueError("ollama_invalid_embedding_response")
        return [_normalise([float(x) for x in v]) for v in vectors]

    def encode(self, texts: list[str], *, kind: str) -> list[list[float]]:
        prefix = self.spec.query_prefix if kind == "query" else self.spec.document_prefix
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            out.extend(self._embed([prefix + t for t in texts[i:i + self.batch_size]]))
        return out


def _normalise(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n > 1e-12 else v


@dataclass
class EncoderStatus:
    available: bool
    status: str
    provider: Optional[str] = None
    model: Optional[str] = None
    model_id: Optional[str] = None
    dimension: Optional[int] = None
    revision: Optional[str] = None
    device: Optional[str] = None
    load_ms: Optional[float] = None

    def as_dict(self) -> dict:
        return dict(self.__dict__)


_FAILED: dict[tuple, str] = {}


def load_encoder(*, provider: Optional[str] = None, model: Optional[str] = None,
                 device: Optional[str] = None) -> tuple[Optional[Encoder], EncoderStatus]:
    """Load the configured encoder, or return why it is unavailable. Never raises."""
    if os.getenv("NEURIR_DENSE_ENABLED", "auto").lower() in {"false", "0", "no", "off"}:
        return None, EncoderStatus(False, "disabled_by_configuration")
    provider = (provider or os.getenv("NEURIR_ADAPTIVE_EMBEDDING_PROVIDER", "sentence-transformers")).lower()
    model = model or os.getenv("NEURIR_ADAPTIVE_EMBEDDING_MODEL", DEFAULT_DENSE_MODEL if provider != "ollama" else "nomic-embed-text")
    device = device or os.getenv("NEURIR_DEVICE", "cpu")
    key = (provider, model, device)
    if key in _FAILED:
        return None, EncoderStatus(False, _FAILED[key], provider, model, device=device)
    started = time.perf_counter()
    try:
        if provider in {"sentence-transformers", "sentence_transformers", "st"}:
            enc = SentenceTransformerEncoder(model, device=device)
        elif provider == "ollama":
            enc = OllamaEncoder(model)
        else:
            return None, EncoderStatus(False, f"unsupported_provider:{provider}", provider, model)
    except ImportError:
        _FAILED[key] = "sentence_transformers_not_installed"
    except httpx.ConnectError:
        return None, EncoderStatus(False, "ollama_not_running", provider, model)
    except Exception as exc:  # model download/load failure: report, never fake
        _FAILED[key] = f"model_load_failed:{type(exc).__name__}"
    if key in _FAILED:
        return None, EncoderStatus(False, _FAILED[key], provider, model, device=device)
    return enc, EncoderStatus(True, "active", provider, model, enc.model_id, enc.dimension,
                              getattr(enc, "revision", None), device, round((time.perf_counter() - started) * 1000, 1))


# --- cache ---------------------------------------------------------------------

def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class EmbeddingCache:
    """Vectors stored as float32 blobs in the ``embedding_cache`` table (migration 0.8.0)."""

    DDL = """CREATE TABLE IF NOT EXISTS embedding_cache (
                 model_id TEXT NOT NULL,
                 text_hash TEXT NOT NULL,
                 dimension INTEGER NOT NULL CHECK (dimension > 0),
                 vector BLOB NOT NULL,
                 created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                 PRIMARY KEY (model_id, text_hash))"""

    def __init__(self, conn: Optional[sqlite3.Connection]):
        self.conn = conn
        self.hits = self.misses = 0

    def get_many(self, model_id: str, hashes: list[str]) -> dict[str, list[float]]:
        if self.conn is None or not hashes:
            return {}
        found: dict[str, list[float]] = {}
        for i in range(0, len(hashes), 500):
            chunk = hashes[i:i + 500]
            rows = self.conn.execute(
                f"SELECT text_hash, vector FROM embedding_cache WHERE model_id = ? AND text_hash IN ({','.join('?' * len(chunk))})",
                [model_id, *chunk]).fetchall()
            for h, blob in rows:
                found[h] = array.array("f", blob).tolist()
        return found

    def put_many(self, model_id: str, items: dict[str, list[float]]) -> None:
        if self.conn is None or not items:
            return
        self.conn.executemany(
            "INSERT OR IGNORE INTO embedding_cache (model_id, text_hash, dimension, vector) VALUES (?, ?, ?, ?)",
            [(model_id, h, len(v), array.array("f", v).tobytes()) for h, v in items.items()])
        self.conn.commit()


def embed_documents(encoder: Encoder, texts: list[str], cache: Optional[EmbeddingCache] = None,
                    *, batch_size: int = 256) -> list[list[float]]:
    """Encode texts, reusing cached vectors; new vectors are written back in batches."""
    cache = cache or EmbeddingCache(None)
    hashes = [text_hash(t) for t in texts]
    cached = cache.get_many(encoder.model_id, list(dict.fromkeys(hashes)))
    missing = [i for i, h in enumerate(hashes) if h not in cached]
    cache.hits += len(texts) - len(missing)
    cache.misses += len(missing)
    for start in range(0, len(missing), batch_size):
        idx = missing[start:start + batch_size]
        vecs = encoder.encode([texts[i] for i in idx], kind="document")
        fresh = {hashes[i]: v for i, v in zip(idx, vecs)}
        cache.put_many(encoder.model_id, fresh)
        cached.update(fresh)
    return [cached[h] for h in hashes]


class DenseIndex:
    """Exact inner-product search over normalised document vectors."""

    def __init__(self, vectors: list[list[float]]):
        self.size = len(vectors)
        self.matrix = np.asarray(vectors, dtype=np.float32) if np is not None and vectors else vectors

    def scores(self, query_vec: list[float]) -> list[float]:
        if not self.size:
            return []
        if np is not None:
            return (self.matrix @ np.asarray(query_vec, dtype=np.float32)).tolist()
        return [sum(a * b for a, b in zip(row, query_vec)) for row in self.matrix]

    def score_one(self, i: int, query_vec: list[float]) -> float:
        if np is not None:
            return float(self.matrix[i] @ np.asarray(query_vec, dtype=np.float32))
        return sum(a * b for a, b in zip(self.matrix[i], query_vec))

    def search(self, query_vec: list[float], k: int = 100) -> list[tuple[int, float]]:
        s = self.scores(query_vec)
        if np is not None and s:
            arr = np.asarray(s)
            k = min(k, len(arr))
            top = np.argpartition(-arr, k - 1)[:k]
            order = sorted(top.tolist(), key=lambda i: (-arr[i], i))
            return [(i, float(arr[i])) for i in order]
        return sorted(enumerate(s), key=lambda x: (-x[1], x[0]))[:k]
