from app.schemas import Paper
from app.retrieval import make_evidence, rerank

def paper(i, title, abstract):
    return Paper(id=i, title=title, abstract=abstract, source="arXiv", url="https://arxiv.org/abs/1234.5678")

def test_lexical_retrieval_prefers_relevant():
    papers = [
        paper("1", "Cancer drug resistance", "Tumor cells develop resistance to targeted therapy."),
        paper("2", "Ocean wave modelling", "We study ocean wave dynamics and forecasting."),
    ]
    results, mode, diagnostics = rerank("cancer drug resistance", papers)
    assert results[0].id == "1"
    assert "lexical" in mode
    assert results[0].lexical_score is not None
    assert results[0].rrf_score is not None
    assert diagnostics["candidate_count"] == 2

def test_evidence_empty_abstract():
    assert "No abstract" in make_evidence("", "cancer")

def test_evidence_prefers_matching_sentence():
    evidence = make_evidence("Birds migrate seasonally. Cancer cells resist drug treatment.", "cancer drug resistance")
    assert "Cancer cells" in evidence

def test_lexical_explanation_has_query_term_audit():
    results, _, _ = rerank("cancer drug resistance", [
        paper("1", "Cancer drug resistance", "Tumor cells develop resistance to targeted therapy."),
        paper("2", "Ocean wave modelling", "We study ocean wave dynamics and forecasting."),
    ])
    relevant = next(p for p in results if p.id == "1")
    irrelevant = next(p for p in results if p.id == "2")
    assert relevant.score_components["matched_query_terms"]
    assert relevant.score_components["query_coverage"] > irrelevant.score_components["query_coverage"]
    assert relevant.lexical_score > irrelevant.lexical_score
    assert relevant.rank_details["lexical_rank"] == 1


def test_compare_rankers_reports_lexical_and_hybrid():
    from app.retrieval import compare_rankers
    report = compare_rankers("cancer drug resistance", [
        paper("1", "Cancer drug resistance", "Tumor cells develop resistance to targeted therapy."),
        paper("2", "Ocean wave modelling", "We study ocean wave dynamics and forecasting."),
    ])
    names = [item["name"] for item in report["variants"]]
    assert "Lexical (BM25 + coverage)" in names
    assert "Hybrid RRF" in names
    assert report["candidate_count"] == 2
    assert report["variants"][0]["top_results"][0]["matched_query_terms"]


def test_compare_rankers_exposes_mocked_neural_models(monkeypatch):
    import app.retrieval as retrieval
    monkeypatch.setattr(retrieval, "dense_scores", lambda query, papers: ([0.2, 0.9], None, "mock-bi-encoder"))
    monkeypatch.setattr(retrieval, "cross_encoder_scores", lambda query, papers: ([0.1, 3.2], None, "mock-cross-encoder"))
    docs = [
        paper("1", "Cancer drug resistance", "Tumor cells develop resistance to targeted therapy."),
        paper("2", "Drug discovery with graph models", "Graph learning helps discover molecules."),
    ]
    report = retrieval.compare_rankers("graph learning drug discovery", docs)
    names = [item["name"] for item in report["variants"]]
    assert "Dense bi-encoder" in names
    assert "Cross-encoder reranker" in names
    assert "Hybrid RRF" in names
    assert docs[1].dense_score == 0.9
    assert docs[1].cross_encoder_score == 3.2


def test_cosine_similarity_is_real_vector_similarity():
    from app.retrieval import _cosine_similarity
    assert _cosine_similarity([1.0, 0.0], [1.0, 0.0]) == 1.0
    assert _cosine_similarity([1.0, 0.0], [0.0, 1.0]) == 0.0
    assert _cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == -1.0

def test_ollama_embedding_batches_query_and_documents(monkeypatch):
    import app.retrieval as retrieval

    captured = {}
    class FakeResponse:
        def raise_for_status(self):
            pass
        def json(self):
            # Query, relevant paper, unrelated paper; 2-D unit-like vectors.
            return {"embeddings": [[1.0, 0.0], [0.9, 0.1], [0.0, 1.0]]}
    class FakeClient:
        def __init__(self, timeout):
            captured["timeout"] = timeout
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def post(self, url, json):
            captured["url"] = url
            captured["json"] = json
            return FakeResponse()

    monkeypatch.setattr(retrieval.httpx, "Client", FakeClient)
    docs = [
        paper("1", "Cancer therapy", "Drug resistance in tumors."),
        paper("2", "Ocean waves", "Fluid dynamics."),
    ]
    scores = retrieval._ollama_dense_scores("cancer drug resistance", docs, "nomic-embed-text")
    assert len(scores) == 2
    assert scores[0] > scores[1]
    assert captured["url"].endswith("/api/embed")
    assert captured["json"]["model"] == "nomic-embed-text"
    assert captured["json"]["input"][0].startswith("search_query: ")
    assert captured["json"]["input"][1].startswith("search_document: ")

def test_dense_scores_selects_ollama_without_torch(monkeypatch):
    import app.retrieval as retrieval
    monkeypatch.setenv("NEURIR_EMBEDDING_PROVIDER", "ollama")
    monkeypatch.setenv("NEURIR_EMBEDDING_MODEL", "nomic-embed-text")
    monkeypatch.setattr(retrieval, "_ollama_dense_scores", lambda q, p, m: [0.73 for _ in p])
    scores, error, model = retrieval.dense_scores("semantic search", [paper("1", "Semantic search", "Embedding retrieval")])
    assert scores == [0.73]
    assert error is None
    assert model == "ollama:nomic-embed-text"
