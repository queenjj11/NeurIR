"""REAL model inference (no test doubles). Opt-in: NEURIR_RUN_NEURAL_TESTS=1 with
backend/requirements-neural.txt installed; models download on first use.
These tests are skipped, and reported as skipped, everywhere else."""

import os

import pytest

pytestmark = [pytest.mark.neural,
              pytest.mark.skipif(os.getenv("NEURIR_RUN_NEURAL_TESTS") != "1", reason="set NEURIR_RUN_NEURAL_TESTS=1")]

DOCS = [
    ("mi", "Long-term outcomes after myocardial infarction", "Patients surviving a heart attack were followed for ten years."),
    ("gnn", "Message passing networks for molecular property prediction", "We learn on molecular graphs."),
    ("soil", "Soil erosion in alpine catchments", "Sediment transport was measured during snowmelt."),
]


@pytest.fixture(scope="module")
def models():
    from app.adaptive.dense import load_encoder
    from app.adaptive.rerank import load_reranker
    os.environ["NEURIR_DENSE_ENABLED"] = "auto"
    os.environ["NEURIR_CROSS_ENCODER_ENABLED"] = "auto"
    enc, es = load_encoder()
    rr, rs = load_reranker()
    assert es.available, es.status
    assert rs.available, rs.status
    return enc, es, rr, rs


def test_real_bi_encoder_ranks_paraphrase_without_word_overlap(models):
    from app.adaptive.dense import DenseIndex
    enc, es, _, _ = models
    vecs = enc.encode([f"{t}. {a}" for _, t, a in DOCS], kind="document")
    assert es.dimension == len(vecs[0]) == 384
    assert abs(sum(x * x for x in vecs[0]) - 1.0) < 1e-4  # normalised
    q = enc.encode(["what happens to people after a heart attack"], kind="query")[0]
    assert DenseIndex(vecs).search(q, k=3)[0][0] == 0


def test_real_cross_encoder_scores_relevant_pair_higher(models):
    _, _, rr, _ = models
    s = rr.score("graph neural networks for chemistry", [f"{t}. {a}" for _, t, a in DOCS])
    assert s[1] > s[0] and s[1] > s[2]


def test_real_pipeline_end_to_end(models):
    from app.adaptive.documents import Document
    from app.adaptive.pipeline import RetrievalEngine
    enc, es, rr, rs = models
    e = RetrievalEngine([Document(id=i, title=t, abstract=a) for i, t, a in DOCS], encoder=enc, encoder_status=es,
                        reranker=rr, reranker_status=rs)
    run = e.run("cardiac arrest survivors prognosis", mode="hybrid_rerank", limit=3)
    assert run.fallbacks == [] and run.results[0].doc_id == "mi"
    assert run.results[0].score_type == "cross_encoder_logit"


def test_real_medcpt_loads_pinned_and_scores_relevant_pair_higher(models):
    """MedCPT at the Phase 3.2 pinned revision, from .bin weights. Needs the model in the HF cache or network."""
    from app.adaptive.rerank import BIOMEDICAL_CROSS_ENCODER, PINNED_MODELS, load_reranker
    rr, rs = load_reranker(model=BIOMEDICAL_CROSS_ENCODER)
    assert rs.available, rs.status
    assert rs.revision == PINNED_MODELS[BIOMEDICAL_CROSS_ENCODER]
    s = rr.score("prognosis of heart attack survivors", [f"{t}. {a}" for _, t, a in DOCS])
    assert s[0] > s[1] and s[0] > s[2]
