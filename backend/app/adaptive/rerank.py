"""Cross-encoder reranking of a fused candidate list.

A cross-encoder reads the query and one document together and outputs a
relevance logit. It is much more accurate than a bi-encoder per pair but far
slower, so it only reorders the top-N fused candidates. The default is
``cross-encoder/ms-marco-MiniLM-L-6-v2``, the base model of
``experiments/train_cross_encoder.py``, so a fine-tuned checkpoint is a drop-in.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

DEFAULT_CROSS_ENCODER = "cross-encoder/ms-marco-MiniLM-L-6-v2"
BIOMEDICAL_CROSS_ENCODER = "ncbi/MedCPT-Cross-Encoder"

# Models loaded at a pinned revision from their PyTorch .bin weights. MedCPT's repository also has
# auto-converted safetensors on another revision, and fetching those stalled in Phase 3.1; the pinned
# revision is the one evaluated in Phase 3.2 (eval/results/phase3_2-validation.md). MedCPT is public
# domain (NCBI/NLM); input is [query, "title. abstract"], one logit, higher = more relevant.
PINNED_MODELS = {BIOMEDICAL_CROSS_ENCODER: "71caf65d4927987813984f54c284405a13fcca49"}


@lru_cache(maxsize=2)
def _load(name: str, device: str):
    import torch
    from sentence_transformers import CrossEncoder
    torch.manual_seed(0)
    if name in PINNED_MODELS:
        return CrossEncoder(name, device=device, max_length=512, revision=PINNED_MODELS[name],
                            model_kwargs={"use_safetensors": False})
    return CrossEncoder(name, device=device, max_length=512)


@dataclass
class RerankerStatus:
    available: bool
    status: str
    model: Optional[str] = None
    revision: Optional[str] = None
    device: Optional[str] = None
    load_ms: Optional[float] = None

    def as_dict(self) -> dict:
        return dict(self.__dict__)


class CrossEncoderReranker:
    def __init__(self, model, name: str, device: str, batch_size: int, max_chars: int, revision: Optional[str]):
        self.model, self.name, self.device = model, name, device
        self.batch_size, self.max_chars, self.revision = batch_size, max_chars, revision

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        pairs = [(query, t[:self.max_chars]) for t in texts]
        out = self.model.predict(pairs, batch_size=self.batch_size, show_progress_bar=False)
        return [float(x) for x in out]


_FAILED: dict[tuple, str] = {}


def load_reranker(*, model: Optional[str] = None, device: Optional[str] = None,
                  batch_size: int = 32, max_chars: int = 2000) -> tuple[Optional[CrossEncoderReranker], RerankerStatus]:
    """Load the cross-encoder or report why it is unavailable. Never raises."""
    if os.getenv("NEURIR_CROSS_ENCODER_ENABLED", "auto").lower() in {"false", "0", "no", "off"}:
        return None, RerankerStatus(False, "disabled_by_configuration")
    name = model or os.getenv("NEURIR_ADAPTIVE_CROSS_ENCODER_MODEL", DEFAULT_CROSS_ENCODER)
    device = device or os.getenv("NEURIR_DEVICE", "cpu")
    key = (name, device)
    if key in _FAILED:
        return None, RerankerStatus(False, _FAILED[key], name, device=device)
    started = time.perf_counter()
    try:
        model_obj = _load(name, device)
    except ImportError:
        _FAILED[key] = "sentence_transformers_not_installed"
    except Exception as exc:
        _FAILED[key] = f"model_load_failed:{type(exc).__name__}"
    if key in _FAILED:
        return None, RerankerStatus(False, _FAILED[key], name, device=device)
    from .dense import _hf_revision
    revision = PINNED_MODELS.get(name) or _hf_revision(name)
    return (CrossEncoderReranker(model_obj, name, device, batch_size, max_chars, revision),
            RerankerStatus(True, "active", name, revision, device, round((time.perf_counter() - started) * 1000, 1)))
