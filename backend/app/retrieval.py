"""Explainable hybrid retrieval for scholarly records.

The lexical score is a transparent weighted combination of title BM25, abstract BM25,
and query-term coverage. Optional SentenceTransformer and CrossEncoder models add
semantic retrieval and query-document relevance scoring. RRF fuses *ranks*, not raw
scores, because these score families are not calibrated to the same scale.
"""
from __future__ import annotations
import math, os, re, time
import httpx
from functools import lru_cache
from collections import defaultdict
from .schemas import Paper

TOKEN_RE = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9+.#_-]*")


def tokens(text: str) -> list[str]:
    return [t.lower() for t in TOKEN_RE.findall(text or "")]


def _scale(values: list[float]) -> list[float]:
    """Min-max scale to [0, 1], preserving ties and avoiding divide-by-zero."""
    if not values:
        return []
    lo, hi = min(values), max(values)
    if hi - lo < 1e-12:
        return [0.0 for _ in values]
    return [(v - lo) / (hi - lo) for v in values]


def _bm25_raw(query_tokens: list[str], documents: list[list[str]]) -> list[float]:
    """Dependency-free BM25 implementation (Okapi form).

    Keeping this small implementation in the project avoids NumPy and compiled
    optional dependencies in the default install, including on newer Python builds.
    Repeated query terms are counted once, as is common for short web queries.
    """
    if not documents or not query_tokens:
        return [0.0] * len(documents)
    n_docs = len(documents)
    avgdl = sum(len(doc) for doc in documents) / max(1, n_docs)
    if avgdl <= 0:
        return [0.0] * n_docs
    qterms = set(query_tokens)
    doc_terms = [set(doc) for doc in documents]
    df = {term: sum(1 for terms in doc_terms if term in terms) for term in qterms}
    # Positive IDF avoids negative relevance values on small/live candidate sets.
    idf = {term: math.log(1.0 + (n_docs - df[term] + 0.5) / (df[term] + 0.5)) for term in qterms}
    k1, b = 1.5, 0.75
    scores = []
    for doc in documents:
        counts = defaultdict(int)
        for term in doc:
            counts[term] += 1
        dl = len(doc)
        score = 0.0
        for term in qterms:
            tf = counts.get(term, 0)
            if tf:
                denom = tf + k1 * (1.0 - b + b * dl / avgdl)
                score += idf[term] * (tf * (k1 + 1.0)) / denom
        scores.append(float(score))
    return scores


def lexical_components(query: str, papers: list[Paper]) -> list[dict]:
    """Compute per-paper lexical features, including why a score is non-zero/zero."""
    qtokens = tokens(query)
    qset = set(qtokens)
    titles = [tokens(p.title) for p in papers]
    abstracts = [tokens(p.abstract) for p in papers]
    title_raw = _bm25_raw(qtokens, titles)
    abstract_raw = _bm25_raw(qtokens, abstracts)
    # BM25 can produce negative values for frequent terms in a small live corpus.
    # Clamp before scaling, then add an explicit coverage signal so exact overlap is
    # still visible even when a small corpus gives BM25 near-zero/negative IDF.
    title_positive = [max(0.0, x) for x in title_raw]
    abstract_positive = [max(0.0, x) for x in abstract_raw]
    title_norm = _scale(title_positive)
    abstract_norm = _scale(abstract_positive)
    out = []
    for i, paper in enumerate(papers):
        title_set, abstract_set = set(titles[i]), set(abstracts[i])
        matched_title = sorted(qset & title_set)
        matched_abstract = sorted(qset & abstract_set)
        matched = sorted(qset & (title_set | abstract_set))
        coverage = len(matched) / max(1, len(qset))
        # A title is usually a stronger relevance signal than an abstract mention.
        score = 0.55 * title_norm[i] + 0.30 * abstract_norm[i] + 0.15 * coverage
        out.append({
            "score": round(float(score), 6),
            "title_bm25_raw": round(float(title_raw[i]), 6),
            "abstract_bm25_raw": round(float(abstract_raw[i]), 6),
            "title_bm25_scaled": round(float(title_norm[i]), 6),
            "abstract_bm25_scaled": round(float(abstract_norm[i]), 6),
            "query_coverage": round(float(coverage), 6),
            "matched_query_terms": matched,
            "title_matched_terms": matched_title,
            "abstract_matched_terms": matched_abstract,
            "unmatched_query_terms": sorted(qset - set(matched)),
            "unique_query_terms": len(qset),
        })
    return out


@lru_cache(maxsize=2)
def _embedding_model(model_name: str):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(model_name)


@lru_cache(maxsize=2)
def _cross_encoder_model(model_name: str):
    from sentence_transformers import CrossEncoder
    return CrossEncoder(model_name)


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity without NumPy, so the Ollama path works on new Python builds."""
    if not a or len(a) != len(b):
        raise ValueError("embedding_dimensions_mismatch")
    dot = sum(float(x) * float(y) for x, y in zip(a, b))
    norm_a = math.sqrt(sum(float(x) * float(x) for x in a))
    norm_b = math.sqrt(sum(float(y) * float(y) for y in b))
    if norm_a <= 1e-12 or norm_b <= 1e-12:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def _ollama_dense_scores(query: str, papers: list[Paper], model_name: str) -> list[float]:
    """Call Ollama's local HTTP embedding API; no PyTorch/NumPy Python packages needed."""
    base_url = os.getenv("NEURIR_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    timeout = float(os.getenv("NEURIR_OLLAMA_TIMEOUT", "120"))
    # Nomic's retrieval model card recommends role prefixes for query/document inputs.
    is_nomic = model_name.lower().startswith("nomic-embed-text")
    query_input = f"search_query: {query}" if is_nomic else query
    doc_inputs = []
    for paper in papers:
        text = ((paper.title or "").strip() + ". " + (paper.abstract or "").strip()).strip(" .")
        if not text:
            text = paper.title or "Untitled paper"
        doc_inputs.append(f"search_document: {text}" if is_nomic else text)
    with httpx.Client(timeout=timeout) as client:
        response = client.post(
            f"{base_url}/api/embed",
            json={"model": model_name, "input": [query_input, *doc_inputs], "truncate": True},
        )
        response.raise_for_status()
        payload = response.json()
    vectors = payload.get("embeddings")
    if not isinstance(vectors, list) or len(vectors) != len(papers) + 1:
        raise ValueError("ollama_invalid_embedding_response")
    query_vec = [float(v) for v in vectors[0]]
    return [_cosine_similarity(query_vec, [float(v) for v in vector]) for vector in vectors[1:]]


def dense_scores(query: str, papers: list[Paper]) -> tuple[list[float] | None, str | None, str | None]:
    enabled = os.getenv("NEURIR_DENSE_ENABLED", "auto").lower()
    if enabled in {"false", "0", "no", "off"}:
        return None, "disabled_by_configuration", None
    provider = os.getenv("NEURIR_EMBEDDING_PROVIDER", "ollama").strip().lower()
    model_name = os.getenv(
        "NEURIR_EMBEDDING_MODEL",
        "nomic-embed-text" if provider == "ollama" else "sentence-transformers/all-MiniLM-L6-v2",
    )
    try:
        if provider == "ollama":
            scores = _ollama_dense_scores(query, papers, model_name)
            return scores, None, f"ollama:{model_name}"
        if provider not in {"sentence-transformers", "sentence_transformers", "st"}:
            return None, "unsupported_embedding_provider:" + provider, model_name
        import numpy as np
        model = _embedding_model(model_name)
        texts = [(p.title or "") + ". " + (p.abstract or "") for p in papers]
        doc_vecs = model.encode(texts, normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True)
        query_vec = model.encode([query], normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True)[0]
        scores = np.dot(doc_vecs, query_vec)
        return [float(s) for s in scores], None, model_name
    except ImportError:
        return None, "sentence_transformers_not_installed", model_name
    except httpx.ConnectError:
        return None, "ollama_not_running_start_ollama_and_pull_model" if provider == "ollama" else "embedding_service_connection_failed", model_name
    except httpx.TimeoutException:
        return None, "ollama_embedding_timeout_check_model_and_memory" if provider == "ollama" else "embedding_service_timeout", model_name
    except httpx.HTTPStatusError as exc:
        if provider == "ollama" and exc.response.status_code == 404:
            return None, "ollama_model_not_found_run_ollama_pull_" + model_name.replace(":", "_"), model_name
        return None, "embedding_http_error:" + str(exc.response.status_code), model_name
    except Exception as exc:
        return None, "embedding_model_unavailable: " + type(exc).__name__, model_name


def cross_encoder_scores(query: str, papers: list[Paper]) -> tuple[list[float] | None, str | None, str | None]:
    enabled = os.getenv("NEURIR_CROSS_ENCODER_ENABLED", "auto").lower()
    if enabled in {"false", "0", "no", "off"}:
        return None, "disabled_by_configuration", None
    model_name = os.getenv("NEURIR_CROSS_ENCODER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
    try:
        model = _cross_encoder_model(model_name)
        pairs = [(query, ((p.title or "") + ". " + (p.abstract or ""))[:5000]) for p in papers]
        scores = model.predict(pairs, show_progress_bar=False, batch_size=16)
        return [float(s) for s in scores], None, model_name
    except ImportError:
        return None, "sentence_transformers_not_installed", model_name
    except Exception as exc:
        return None, "cross_encoder_unavailable: " + type(exc).__name__, model_name


def make_evidence(abstract: str, query: str, max_chars: int = 420) -> str:
    text = re.sub(r"\s+", " ", abstract or "").strip()
    if not text:
        return "No abstract was supplied by the source."
    terms = set(tokens(query))
    sentences = re.split(r"(?<=[.!?])\s+", text)
    if terms:
        def relevance(sentence: str) -> tuple[float, int]:
            st = set(tokens(sentence))
            return (len(terms & st) / max(1, len(terms)), -len(sentence))
        chosen = max(enumerate(sentences), key=lambda pair: (relevance(pair[1]), -pair[0]))[1] if sentences else text
    else:
        chosen = sentences[0] if sentences else text
    return chosen[:max_chars].rstrip() + ("…" if len(chosen) > max_chars else "")


def _rank_index(papers: list[Paper], scores: list[float]) -> dict[str, tuple[int, float]]:
    order = sorted(range(len(papers)), key=lambda i: scores[i], reverse=True)
    return {papers[i].id: (rank, float(scores[i])) for rank, i in enumerate(order, 1)}


def score_candidates(query: str, papers: list[Paper]) -> dict:
    started = time.perf_counter()
    stage_started = time.perf_counter()
    lex_parts = lexical_components(query, papers)
    lex_values = [x["score"] for x in lex_parts]
    timings = {"lexical_ms": round((time.perf_counter() - stage_started) * 1000, 2)}
    stage_started = time.perf_counter()
    dense_values, dense_error, dense_model = dense_scores(query, papers)
    timings["dense_ms"] = round((time.perf_counter() - stage_started) * 1000, 2)
    stage_started = time.perf_counter()
    cross_values, cross_error, cross_model = cross_encoder_scores(query, papers)
    timings["cross_encoder_ms"] = round((time.perf_counter() - stage_started) * 1000, 2)
    stage_started = time.perf_counter()
    lex_rank = _rank_index(papers, lex_values)
    dense_rank = _rank_index(papers, dense_values) if dense_values is not None else {}
    cross_rank = _rank_index(papers, cross_values) if cross_values is not None else {}
    # RRF combines rank lists only. Raw cosine and cross-encoder logits are not added
    # directly because their scales and calibration differ.
    k = 60
    rrf_by_id: dict[str, float] = defaultdict(float)
    rankings: list[dict[str, tuple[int, float]]] = [lex_rank]
    if dense_values is not None: rankings.append(dense_rank)
    if cross_values is not None: rankings.append(cross_rank)
    for ranking in rankings:
        for pid, (rank, _) in ranking.items():
            rrf_by_id[pid] += 1.0 / (k + rank)
    fused_order = sorted(papers, key=lambda p: rrf_by_id[p.id], reverse=True)
    max_rrf = max((rrf_by_id[p.id] for p in fused_order), default=1.0) or 1.0
    for paper_index, p in enumerate(papers):
        p.lexical_score = round(lex_rank[p.id][1], 6)
        p.dense_score = round(dense_rank[p.id][1], 6) if p.id in dense_rank else None
        p.cross_encoder_score = round(cross_rank[p.id][1], 6) if p.id in cross_rank else None
        p.rrf_score = round(rrf_by_id[p.id], 7)
        p.score = round(rrf_by_id[p.id] / max_rrf, 4)
        part = lex_parts[paper_index]
        p.score_components = part
        p.rank_details = {
            "lexical_rank": lex_rank[p.id][0],
            "dense_rank": dense_rank[p.id][0] if p.id in dense_rank else None,
            "cross_encoder_rank": cross_rank[p.id][0] if p.id in cross_rank else None,
            "rrf_contributions": [round(1.0 / (k + rankmap[p.id][0]), 7) for rankmap in rankings if p.id in rankmap],
        }
        p.evidence = make_evidence(p.abstract, query)
    timings["fusion_ms"] = round((time.perf_counter() - stage_started) * 1000, 2)
    timings["scoring_ms"] = round((time.perf_counter() - started) * 1000, 2)
    return {
        "lexical": lex_rank, "dense": dense_rank, "cross_encoder": cross_rank,
        "rrf": rrf_by_id, "rankings": rankings, "papers_by_id": {p.id: p for p in papers},
        "dense_error": dense_error, "dense_model": dense_model,
        "cross_encoder_error": cross_error, "cross_encoder_model": cross_model,
        "timings": timings, "rrf_constant_k": k,
    }


def _ordered(papers: list[Paper], score_map: dict[str, tuple[int, float]]) -> list[Paper]:
    return sorted(papers, key=lambda p: score_map.get(p.id, (10**9, 0.0))[0])


def rerank(query: str, papers: list[Paper]) -> tuple[list[Paper], str, dict]:
    result = score_candidates(query, papers)
    ordered = sorted(papers, key=lambda p: p.rrf_score or 0.0, reverse=True)
    enabled_models = []
    if result["dense"]: enabled_models.append("dense embeddings")
    if result["cross_encoder"]: enabled_models.append("cross-encoder")
    mode = "lexical BM25 + " + " + ".join(enabled_models) + " + RRF" if enabled_models else "lexical BM25 + query coverage + RRF"
    diagnostics = {
        "candidate_count": len(papers),
        "lexical_candidates": len(result["lexical"]),
        "dense_enabled": bool(result["dense"]),
        "dense_candidates": len(result["dense"]),
        "dense_model": result["dense_model"],
        "dense_status": "active" if result["dense"] else result["dense_error"],
        "cross_encoder_enabled": bool(result["cross_encoder"]),
        "cross_encoder_candidates": len(result["cross_encoder"]),
        "cross_encoder_model": result["cross_encoder_model"],
        "cross_encoder_status": "active" if result["cross_encoder"] else result["cross_encoder_error"],
        "fusion": "Reciprocal Rank Fusion",
        "rrf_constant_k": result["rrf_constant_k"],
        "reranker": result["cross_encoder_model"] if result["cross_encoder"] else "not active",
        "scoring_note": "Lexical score combines scaled title BM25, scaled abstract BM25 and query-term coverage. Dense score is cosine similarity. Cross-encoder output is a relevance logit. RRF fuses ranks; none of these scores is a calibrated probability.",
        "query_token_count": len(tokens(query)),
        "unique_query_tokens": len(set(tokens(query))),
        "timings": result["timings"],
        "lexical_zero_count": sum(1 for p in papers if (p.lexical_score or 0) == 0),
        "dense_zero_count": sum(1 for p in papers if p.dense_score is not None and abs(p.dense_score) < 1e-9),
        "dense_unavailable_reason": result["dense_error"],
        "cross_encoder_unavailable_reason": result["cross_encoder_error"],
    }
    return ordered, mode, diagnostics


def compare_rankers(query: str, papers: list[Paper]) -> dict:
    """Run same candidates through ablations and return ranks, scores and deltas."""
    start = time.perf_counter()
    result = score_candidates(query, papers)
    candidates = result["papers_by_id"]
    variants: list[dict] = []
    score_vectors: dict[str, dict[str, float]] = {
        "Lexical (BM25 + coverage)": {pid: score for pid, (_, score) in result["lexical"].items()},
    }
    if result["dense"]:
        score_vectors["Dense bi-encoder"] = {pid: score for pid, (_, score) in result["dense"].items()}
    if result["cross_encoder"]:
        score_vectors["Cross-encoder reranker"] = {pid: score for pid, (_, score) in result["cross_encoder"].items()}
    score_vectors["Hybrid RRF"] = dict(result["rrf"])
    rank_maps: dict[str, dict[str, int]] = {}
    for name, score_map in score_vectors.items():
        ranked_ids = sorted(score_map, key=lambda pid: score_map[pid], reverse=True)
        rank_maps[name] = {pid: rank for rank, pid in enumerate(ranked_ids, 1)}
    baseline = rank_maps["Lexical (BM25 + coverage)"]
    for name, score_map in score_vectors.items():
        ranked_ids = sorted(score_map, key=lambda pid: score_map[pid], reverse=True)
        variants.append({
            "name": name,
            "available": True,
            "candidate_count": len(ranked_ids),
            "top_results": [{
                "id": pid, "title": candidates[pid].title, "url": candidates[pid].url,
                "source": candidates[pid].source, "year": candidates[pid].year,
                "rank": rank, "score": round(float(score_map[pid]), 6),
                "lexical_score": candidates[pid].lexical_score,
                "dense_score": candidates[pid].dense_score,
                "cross_encoder_score": candidates[pid].cross_encoder_score,
                "lexical_rank": baseline.get(pid),
                "rank_delta_vs_lexical": (baseline.get(pid, rank) - rank),
                "matched_query_terms": (candidates[pid].score_components or {}).get("matched_query_terms", []),
            } for rank, pid in enumerate(ranked_ids[:12], 1)]
        })
    unavailable = []
    if not result["dense"]:
        unavailable.append({"name":"Dense bi-encoder", "reason":result["dense_error"], "model":result["dense_model"]})
    if not result["cross_encoder"]:
        unavailable.append({"name":"Cross-encoder reranker", "reason":result["cross_encoder_error"], "model":result["cross_encoder_model"]})
    return {
        "query": query, "candidate_count": len(papers), "variants": variants,
        "unavailable_models": unavailable,
        "elapsed_ms": round((time.perf_counter()-start)*1000, 2),
        "timings": result["timings"], "rrf_constant_k": result["rrf_constant_k"],
        "method_note": "All variants use the same live candidate set. Rank delta = lexical rank − current rank; positive means the candidate moved up. This is a per-query ablation, not a benchmark accuracy estimate.",
    }
