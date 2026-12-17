"""Adaptive retrieval API. Providers are in-test fixtures; models are test doubles or disabled."""

import pytest
from fastapi.testclient import TestClient

from app import sources
from app.adaptive import api as adaptive_api
from app.adaptive.dense import EncoderStatus
from app.adaptive.rerank import RerankerStatus
from app.main import app
from test_adaptive_retrieval import HashingEncoder, OverlapReranker
from test_graph_api import fixture_papers


@pytest.fixture
def client(temp_db, monkeypatch):
    papers = fixture_papers()

    async def arxiv(q, limit): return [p for p in papers if p.source == "arXiv"]
    async def epmc(q, limit): return [p for p in papers if p.source == "Europe PMC"]
    async def crossref(q, limit): return [p for p in papers if p.source == "Crossref"]
    monkeypatch.setattr(sources, "search_arxiv", arxiv)
    monkeypatch.setattr(sources, "search_europe_pmc", epmc)
    monkeypatch.setattr(sources, "search_crossref", crossref)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def with_models(monkeypatch):
    monkeypatch.setattr(adaptive_api, "load_encoder", lambda **k: (HashingEncoder(), EncoderStatus(True, "active", model_id="test")))
    monkeypatch.setattr(adaptive_api, "load_reranker", lambda **k: (OverlapReranker(), RerankerStatus(True, "active", "test")))


def test_interpret_endpoint(client):
    r = client.get("/api/adaptive/interpret", params={"q": "GNN vs CNN for molecular property prediction"})
    assert r.status_code == 200
    body = r.json()
    assert body["interpretation"]["intent"] == "comparative" and body["strategy"]["name"] == "comparative"
    assert [e["term"] for e in body["expansion"]["expansions"]] == ["graph neural network"]
    assert client.get("/api/adaptive/interpret", params={"q": ""}).status_code == 422


def test_adaptive_search_without_models_falls_back_honestly(client):
    r = client.get("/api/adaptive/search", params={"q": "graph neural networks applied to molecules"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "dense_unavailable:disabled_by_configuration" in body["fallbacks"]
    assert not any(f.startswith("rerank_unavailable") for f in body["fallbacks"])  # reranking is off by default
    asked = client.get("/api/adaptive/search", params={"q": "graph neural networks applied to molecules", "rerank": True}).json()
    assert "rerank_unavailable:disabled_by_configuration" in asked["fallbacks"]
    # Four provider records, two of which share DOI 10.1000/gnn.2022 → three documents; the placeholder record stays.
    assert body["corpus"]["live"] == 4 and body["corpus"]["live_duplicates"] == 1
    top = body["results"][0]
    assert top["retrieval"]["dense"] is None and top["retrieval"]["rerank_score"] is None
    assert top["retrieval"]["score_type"] == "combsum_minmax" and top["retrieval"]["explanation"]
    names = [s["name"] for s in body["stages"]]
    assert names[:3] == ["provider_fetch", "query_understanding", "expansion"]


def test_adaptive_search_with_models_and_graph(client, with_models):
    assert client.post("/api/graph/ingest/search", json={"query": "graph neural networks"}).status_code == 200
    r = client.get("/api/adaptive/search", params={"q": "graph neural networks applied to molecules", "limit": 5,
                                                   "rerank": True})
    body = r.json()
    assert r.status_code == 200 and body["fallbacks"] == []
    assert body["corpus"]["live_matched_to_graph"] >= 1  # live records resolved to stored graph papers
    top = body["results"][0]["retrieval"]
    assert top["dense"]["rank"] and top["rerank_score"] is not None and top["score_type"] == "cross_encoder_logit"
    assert body["models"]["dense"]["status"] == "active"
    assert {s["name"] for s in body["stages"] if s["executed"]} >= {"sparse_bm25f", "dense_biencoder", "cross_encoder_rerank"}
    ids = [x["paper"]["id"] for x in body["results"]]
    assert len(ids) == len(set(ids))  # no duplicates across live and stored papers
    sparse_only = client.get("/api/adaptive/search", params={"q": "graph neural networks", "mode": "sparse"}).json()
    assert sparse_only["strategy"]["name"] == "fixed:sparse" and sparse_only["results"][0]["retrieval"]["dense"] is None


def test_adaptive_search_validation_and_errors(client, monkeypatch):
    bad = [{"q": "x"}, {"q": "ok query", "limit": 0}, {"q": "ok query", "limit": 51}, {"q": "ok query", "mode": "magic"},
           {"q": "ok query", "source": "bogus"}, {"q": "ok query", "year_from": 2020, "year_to": 2010}]
    for params in bad:
        assert client.get("/api/adaptive/search", params=params).status_code == 422, params

    async def nothing(query, source, limit): return [], ["arXiv: timeout"]
    monkeypatch.setattr(sources, "fetch_candidates", nothing)
    r = client.get("/api/adaptive/search", params={"q": "anything at all"})
    assert r.status_code == 502 and "arXiv: timeout" in r.json()["detail"]

    async def empty(query, source, limit): return [], []
    monkeypatch.setattr(sources, "fetch_candidates", empty)
    r = client.get("/api/adaptive/search", params={"q": "anything at all"})
    assert r.status_code == 404 and "No papers matched" in r.json()["detail"]


def test_explicit_year_filter_overrides_query(client):
    r = client.get("/api/adaptive/search", params={"q": "graph neural networks", "year_from": 2022, "year_to": 2022})
    body = r.json()
    assert body["strategy"]["year_from"] == 2022
    assert all(x["paper"]["year"] == 2022 for x in body["results"])


def test_existing_endpoints_unchanged(client):
    assert client.get("/api/search", params={"q": "graph neural networks"}).json()["total"] == 4
    assert client.get("/api/lab", params={"q": "graph neural networks"}).status_code == 200
    assert client.get("/api/graph/stats").status_code == 200
    assert client.get("/api/adaptive/status").json()["local_graph_papers"] == 0


def test_exact_title_routes_to_known_item(client, with_models):
    body = client.get("/api/adaptive/search", params={"q": "Graph Neural Networks for Molecule Retrieval."}).json()
    assert body["interpretation"]["intent"] == "known_item"
    assert "known_item:exact_title_match" in body["interpretation"]["rules_fired"]
    assert body["strategy"]["name"] == "known_item" and body["strategy"]["rerank"] is False
    top = body["results"][0]
    assert "title_match" in top["retrieval"]["retrieved_by"]
    assert top["paper"]["title"].lower().startswith("graph neural networks for molecule retrieval")
    assert any(s["name"] == "title_match" and s["executed"] for s in body["stages"])


def test_cross_encoder_loaded_only_when_requested(client, with_models, monkeypatch):
    calls = []
    monkeypatch.setattr(adaptive_api, "load_reranker",
                        lambda **k: calls.append(1) or (OverlapReranker(), RerankerStatus(True, "active", "test")))
    r = client.get("/api/adaptive/search", params={"q": "graph neural networks"})
    assert r.status_code == 200 and calls == []  # no strategy reranks by default: the model is not loaded
    r = client.get("/api/adaptive/search", params={"q": "graph neural networks", "rerank": True})
    assert r.status_code == 200 and calls == [1]


def test_identifier_query_fetches_the_record_directly(client, monkeypatch):
    """A DOI query whose keyword search returns nothing still finds the paper through the direct identifier fetch."""
    target = [p for p in fixture_papers() if p.doi == "10.1000/GNN.2022"]
    seen = []

    async def keyword(query, source, limit): return [], []

    async def by_id(identifiers):
        seen.append(identifiers)
        return target, []
    monkeypatch.setattr(sources, "fetch_candidates", keyword)
    monkeypatch.setattr(sources, "fetch_by_identifiers", by_id)
    r = client.get("/api/adaptive/search", params={"q": "doi:10.1000/gnn.2022"})
    body = r.json()
    assert r.status_code == 200 and seen == [{"doi": "10.1000/gnn.2022"}]
    assert body["strategy"]["name"] == "identifier_lookup" and body["results"][0]["paper"]["doi"] == "10.1000/GNN.2022"
    client.get("/api/adaptive/search", params={"q": "graph neural networks"})
    assert len(seen) == 1  # a query without an identifier does not trigger the direct fetch


def test_source_filter_applies_to_stored_papers(client, monkeypatch):
    """With one source selected and that source down, stored papers from other sources are not shown."""
    assert client.post("/api/graph/ingest/search", json={"query": "graph neural networks"}).status_code == 200

    async def europe_pmc_down(query, source, limit): return [], ["Europe PMC: ReadTimeout"]
    monkeypatch.setattr(sources, "fetch_candidates", europe_pmc_down)
    body = client.get("/api/adaptive/search", params={"q": "graph neural networks", "source": "europe-pmc"}).json()
    assert body["results"] and {r["paper"]["source"] for r in body["results"]} == {"Europe PMC"}
    assert {r["paper"]["origin"] for r in body["results"]} == {"local_graph"}
