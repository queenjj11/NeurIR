"""API tests. Literature providers are replaced with in-test fixtures; no network access."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app import sources
from app.graph import adapters
from app.main import app
from app.schemas import AuthorDetail, Paper, Subject

ORCID_A = "0000-0002-1825-0097"


def fixture_papers():
    return [
        Paper(id="arxiv:2101.00001v2", title="Graph neural networks for molecule retrieval",
              abstract="We train a graph neural network. Evaluation uses MS MARCO.", authors=["Ann Lee", "Wei Zhang"],
              year=2021, venue="arXiv preprint", source="arXiv", url="http://arxiv.org/abs/2101.00001v2",
              external_ids={"arxiv": "2101.00001v2"},
              author_details=[AuthorDetail(name="Ann Lee", affiliations=["Example Institute"]), AuthorDetail(name="Wei Zhang")],
              subjects=[Subject(label="Machine Learning (cs.LG)", vocabulary="arxiv_category", code="cs.LG")]),
        Paper(id="pmc:PMC777", title="Graph neural networks for molecule retrieval", abstract="Journal version.",
              authors=["Lee A"], year=2022, venue="J Example", source="Europe PMC",
              url="https://europepmc.org/articles/PMC777", doi="10.1000/GNN.2022", citation_count=12,
              external_ids={"pmcid": "PMC777", "pmid": "555", "europe_pmc": "MED:555"},
              author_details=[AuthorDetail(name="Ann Lee", orcid=ORCID_A)],
              subjects=[Subject(label="Drug Discovery", vocabulary="mesh")]),
        Paper(id="crossref:10.1000/gnn.2022", title="Graph Neural Networks for Molecule Retrieval", source="Crossref",
              url="https://doi.org/10.1000/gnn.2022", doi="10.1000/gnn.2022", citation_count=15,
              author_details=[AuthorDetail(name="Ann Lee", orcid=f"http://orcid.org/{ORCID_A}")]),
        Paper(id="crossref:Untitled", title="Untitled scholarly record", source="Crossref",
              url="https://search.crossref.org/"),
    ]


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


def ingest(client):
    r = client.post("/api/graph/ingest/search", json={"query": "graph neural networks"})
    assert r.status_code == 200, r.text
    return r.json()


def node(client, q, node_type):
    r = client.get("/api/graph/search", params={"q": q, "types": node_type})
    return r.json()["results"][0]["id"]


def test_existing_endpoints_still_work(client):
    assert client.get("/health").json()["status"] == "ok"
    r = client.get("/api/search", params={"q": "graph neural networks"})
    assert r.status_code == 200 and r.json()["total"] == 4
    assert client.get("/api/search", params={"q": "x"}).status_code == 422
    assert client.get("/api/search", params={"q": "graph", "source": "bogus"}).status_code == 400
    lab = client.get("/api/lab", params={"q": "graph neural networks"})
    assert lab.status_code == 200 and lab.json()["candidate_count"] == 4
    assert client.post("/api/similar", json={"text": "graph neural networks for molecule retrieval"}).status_code == 200
    diag = client.get("/api/diagnostics").json()
    assert diag["database"]["schema_version"] == "0.8.0"


def test_search_reports_failed_sources_and_502_when_all_fail(client, monkeypatch):
    async def boom(q, limit): raise httpx.ConnectError("down")
    monkeypatch.setattr(sources, "search_arxiv", boom)
    r = client.get("/api/search", params={"q": "graph neural networks"})
    assert r.status_code == 200 and "ConnectError" in r.json()["note"]
    monkeypatch.setattr(sources, "search_europe_pmc", boom)
    monkeypatch.setattr(sources, "search_crossref", boom)
    assert client.get("/api/search", params={"q": "graph neural networks"}).status_code == 502
    r = client.post("/api/graph/ingest/search", json={"query": "graph neural networks"})
    assert r.status_code == 502 and r.json()["detail"]["source_failures"] == ["arXiv: ConnectError", "Europe PMC: ConnectError", "Crossref: ConnectError"]


def test_ingest_search_deduplicates_across_sources(client):
    summary = ingest(client)
    # Europe PMC and Crossref share the DOI; the placeholder Crossref record has no title or identifier.
    assert summary["papers_ingested"] == 3 and len(summary["errors"]) == 1
    assert summary["papers_created"] == 2 and summary["papers_matched_existing"] == 1
    stats = client.get("/api/graph/stats").json()
    assert stats["nodes"]["paper"] == 2
    # Ann Lee with ORCID (Europe PMC + Crossref, linked by ORCID), Ann Lee without ORCID on the
    # arXiv preprint (a different paper record, so a name alone does not link her), Wei Zhang.
    assert stats["nodes"]["author"] == 3
    authors = client.get("/api/graph/identity-candidates", params={"kind": "authors"}).json()["candidates"]
    assert [(c["reason"], c["a"]["label"], c["b"]["label"]) for c in authors] == [("same_name", "Ann Lee", "Ann Lee")]
    assert stats["nodes"]["institution"] == 1 and stats["edges"]["AFFILIATED_WITH"] == 1
    assert stats["edges"]["USES_METHODOLOGY"] == 1 and stats["edges"]["USES_DATASET"] == 1
    assert stats["evidence_types"]["text_mention"] == 2
    # Same title, different identifiers: flagged for review, not merged.
    queue = client.get("/api/graph/identity-candidates").json()["candidates"]
    assert [c["reason"] for c in queue] == ["same_title"]
    again = ingest(client)
    assert again["papers_created"] == 0 and again["edges_created"] == 0
    assert client.get("/api/graph/stats").json()["total_edges"] == stats["total_edges"]


def test_node_details_edges_and_external_counts(client):
    ingest(client)
    paper = node(client, "Graph Neural", "paper")
    details = client.get(f"/api/graph/nodes/{paper}").json()
    assert details["type"] == "paper" and details["identifiers"]
    edges = client.get(f"/api/graph/nodes/{paper}/edges", params={"direction": "out", "types": "AUTHORED_BY"}).json()
    assert edges["total"] >= 1 and all(e["type"] == "AUTHORED_BY" and e["source"] == paper for e in edges["edges"])
    assert all(e["evidence"] for e in edges["edges"])
    journal = [p for p in client.get("/api/graph/search", params={"q": "graph", "types": "paper"}).json()["results"]
               if p.get("doi")][0]
    counts = client.get(f"/api/graph/nodes/{journal['id']}").json()["external_citation_counts"]
    assert {(c["source"], c["count"], c["provenance"]) for c in counts} == {
        ("Europe PMC", 12, "external"), ("Crossref", 15, "external")}


def test_mentions_are_marked_unverified(client):
    ingest(client)
    method = node(client, "Graph neural network", "methodology")
    edge = client.get(f"/api/graph/nodes/{method}/edges").json()["edges"][0]
    assert edge["evidence_types"] == ["text_mention"] and edge["verified"] is False


def test_traversal_endpoints(client):
    ingest(client)
    journal = [p for p in client.get("/api/graph/search", params={"q": "graph", "types": "paper"}).json()["results"]
               if p.get("doi")][0]["id"]
    author = client.get(f"/api/graph/nodes/{journal}/edges", params={"types": "AUTHORED_BY"}).json()["edges"][0]["target"]
    concept = node(client, "Drug", "concept")
    client.post("/api/graph/ingest/records", json={"records": [{
        "source": "manual", "title": "A second drug discovery study", "doi": "10.1000/second",
        "concepts": [{"name": "drug discovery", "evidence_type": "source_metadata"}],
        "authors": [{"name": "Ann Lee", "orcid": ORCID_A}]}]})
    hood = client.get("/api/graph/neighborhood", params={"seed": journal, "depth": 2}).json()
    assert any(n["id"] == author for n in hood["nodes"])
    assert client.get("/api/graph/overview").json()["nodes"]
    assert client.get(f"/api/graph/authors/{author}/network").json()["papers"] == 2
    assert len(client.get(f"/api/graph/concepts/{concept}").json()["papers"]) == 2
    related = client.get(f"/api/graph/papers/{journal}/related").json()
    assert related["results"][0]["signals"] == {"shared_concept": 1, "shared_author": 1}
    paper = journal
    path = client.get("/api/graph/connection", params={"source": author, "target": concept}).json()
    assert path["found"] and path["path"][0]["id"] == author
    cites = client.get(f"/api/graph/papers/{paper}/citations").json()
    assert cites["counts"] == {"references_in_graph": 0, "cited_by_in_graph": 0}
    schema = client.get("/api/graph/schema").json()
    assert len(schema["edge_types"]) == 9 and len(schema["node_types"]) == 6


@pytest.mark.parametrize("path,params,status", [
    ("/api/graph/nodes/paper:missing", {}, 404),
    ("/api/graph/nodes/planet:x", {}, 422),
    ("/api/graph/nodes/nocolon", {}, 422),
    ("/api/graph/neighborhood", {}, 422),
    ("/api/graph/neighborhood", {"seed": "paper:missing"}, 404),
    ("/api/graph/neighborhood", {"seed": "paper:x", "depth": 9}, 422),
    ("/api/graph/neighborhood", {"seed": "paper:x", "edge_types": "LIKES"}, 422),
    ("/api/graph/search", {"q": ""}, 422),
    ("/api/graph/search", {"q": "a", "types": "planet"}, 422),
    ("/api/graph/stats", {"top": 0}, 422),
    ("/api/graph/connection", {"source": "paper:a"}, 422),
])
def test_validation_and_not_found(client, path, params, status):
    assert client.get(path, params=params).status_code == status


def test_typed_endpoints_reject_wrong_node_type(client):
    ingest(client)
    author = node(client, "Wei Zhang", "author")
    paper = node(client, "Graph Neural", "paper")
    assert client.get(f"/api/graph/papers/{author}/citations").status_code == 422
    assert client.get(f"/api/graph/authors/{paper}/network").status_code == 422
    assert client.get("/api/graph/connection", params={"source": paper, "target": paper}).status_code == 422


def test_ingest_records_validates_and_reports_per_record_errors(client):
    body = {"records": [
        {"source": "manual", "title": "A manual record", "doi": "10.1000/m1",
         "references": [{"doi": "10.1000/m2"}, {"title": "no identifier"}]},
        {"source": "manual", "doi": "not-a-doi"},
    ]}
    r = client.post("/api/graph/ingest/records", json=body)
    assert r.status_code == 200
    out = r.json()
    assert out["papers_ingested"] == 1 and len(out["errors"]) == 1
    assert out["results"][0]["references_linked"] == 1 and out["results"][0]["references_skipped"] == 1
    assert client.post("/api/graph/ingest/records", json={"records": []}).status_code == 422
    assert client.post("/api/graph/ingest/records", json={"records": [{"source": " "}]}).status_code == 422


def test_fetch_citations_uses_providers_and_reports_unavailable(client, monkeypatch):
    ingest(client)
    journal = [p for p in client.get("/api/graph/search", params={"q": "graph", "types": "paper"}).json()["results"]
               if p.get("doi")][0]["id"]

    async def epmc_links(source, ident, http):
        assert (source, ident) == ("MED", "555")
        return ([adapters.PaperRef(pmid="100", title="Cited work"), adapters.PaperRef(title="no id")],
                [adapters.PaperRef(doi="10.1000/citer")])

    async def crossref_refs(doi, http):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(adapters, "europe_pmc_links", epmc_links)
    monkeypatch.setattr(adapters, "crossref_references", crossref_refs)
    out = client.post(f"/api/graph/papers/{journal}/citations/fetch").json()
    status = {p["provider"]: p["status"] for p in out["providers"]}
    assert status == {"Europe PMC": "ok", "Crossref": "unavailable"}
    assert out["new_edges"] == 2 and out["skipped_without_identifier"] == 1
    cites = client.get(f"/api/graph/papers/{journal}/citations").json()
    assert cites["counts"] == {"references_in_graph": 1, "cited_by_in_graph": 1}
    arxiv_only = [p for p in client.get("/api/graph/search", params={"q": "graph", "types": "paper"}).json()["results"]
                  if not p.get("doi")][0]["id"]
    out = client.post(f"/api/graph/papers/{arxiv_only}/citations/fetch").json()
    assert {p["status"] for p in out["providers"]} == {"not_applicable"} and out["new_edges"] == 0


def test_crosswalk_links_europe_pmc_and_crossref_references(client, monkeypatch):
    """A PMID-only Europe PMC reference and a DOI-only Crossref reference to the same work become one paper."""
    import asyncio
    ingest(client)
    journal = [p for p in client.get("/api/graph/search", params={"q": "graph", "types": "paper"}).json()["results"]
               if p.get("doi")][0]["id"]

    def handler(request):
        path = request.url.path
        if path.endswith("/MED/555/references"):
            return httpx.Response(200, json={"referenceList": {"reference": [
                {"id": "900", "source": "MED", "title": "Shared cited work"},
                {"id": "901", "source": "MED", "title": "Only in Europe PMC"}]}})
        if path.endswith("/MED/555/citations"):
            return httpx.Response(200, json={"citationList": {"citation": []}})
        if path.endswith("/search"):
            assert "EXT_ID:900" in request.url.params["query"]
            return httpx.Response(200, json={"resultList": {"result": [
                {"id": "900", "source": "MED", "pmid": "900", "doi": "10.1000/SHARED", "pmcid": "PMC900"}]}})
        if "api.crossref.org" in str(request.url):
            return httpx.Response(200, json={"message": {"reference": [
                {"DOI": "10.1000/shared", "article-title": "Shared cited work"},
                {"unstructured": "A reference without any identifier"}]}})
        return httpx.Response(404)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(handler), **{
        k: v for k, v in kw.items() if k != "follow_redirects"}))
    out = client.post(f"/api/graph/papers/{journal}/citations/fetch").json()
    assert {p["provider"]: p["status"] for p in out["providers"]} == {"Europe PMC": "ok", "Crossref": "ok"}
    cites = client.get(f"/api/graph/papers/{journal}/citations").json()
    assert cites["counts"]["references_in_graph"] == 2  # not 3: the shared work is one paper
    shared = [e for e in cites["edges"] if len(e["sources"]) == 2]
    assert len(shared) == 1 and shared[0]["sources"] == ["Crossref", "Europe PMC"]
    assert out["skipped_without_identifier"] == 1
