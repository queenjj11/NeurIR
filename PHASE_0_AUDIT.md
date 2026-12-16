# Phase 0 — Repository Audit (NeurIR 0.4.0 baseline)

**Audited commit:** `2ba69ef` (`main`)
**Original audit:** 2026-12-16. The first copy of this file was lost before it was ever committed. This version was recreated on 2026-12-16 from the original audit findings and re-checked against the code at `2ba69ef`.
**Scope:** What existed *before* NeurIR 2.0 work began. Phase 1 changes are documented in `PHASE_1_COMPLETION.md`.

---

## 1. Technology stack (verified in source)

| Layer | What is actually there |
|---|---|
| Frontend | React 18.3.1, TypeScript 5.7.3, Vite 5.4.14. One component file (`frontend/src/App.tsx`) plus `styles.css`. No router, no state library, no frontend tests, no lint config. |
| Backend | FastAPI + Uvicorn + httpx + Pydantic v2 (`backend/requirements.txt`). All routes live in `backend/app/main.py`. |
| Lexical ranking | Custom dependency-free Okapi BM25 (k1 = 1.5, b = 0.75) over title and abstract, plus query-term coverage. Composite score = 0.55·title + 0.30·abstract + 0.15·coverage, with each part min-max scaled within the live candidate set (`retrieval.py`). |
| Dense ranking | Ollama `/api/embed` with `nomic-embed-text` (with `search_query:` / `search_document:` prefixes) and cosine similarity in pure Python. SentenceTransformers is an alternative provider. |
| Fusion | Reciprocal Rank Fusion with k = 60 over the available rank lists. |
| Reranking | Optional `CrossEncoder` (`cross-encoder/ms-marco-MiniLM-L-6-v2`), loaded only when `sentence_transformers` is importable. `requirements-neural.txt` contains comments only, no packages. |
| Sources | Live arXiv, Europe PMC and Crossref APIs (`sources.py`), queried concurrently. |
| Persistence | **None.** Metrics are an in-memory deque; saved papers live in browser `sessionStorage`. |
| Deployment | `docker-compose.yml` with backend and frontend Dockerfiles. |

## 2. Data model

There is one Pydantic `Paper` model (`schemas.py`):
- **Metadata:** id, title, abstract, authors (plain strings), year, venue, source, url, doi, citation_count.
- **Ranking fields:** score, lexical_score, dense_score, rrf_score, cross_encoder_score, score_components, rank_details, evidence.

The other models are `SearchResponse` and `SimilarRequest`. There are no entities for authors, institutions, concepts, methods or datasets.

## 3. API endpoints

| Endpoint | Behaviour |
|---|---|
| `GET /health` | Liveness check. |
| `GET /api/search` | Fetches from the sources, applies the optional year filter, and reranks with `rerank()`. |
| `POST /api/similar` | Paper-as-query: the first 18 words longer than 3 characters become the query. |
| `GET /api/lab` | Runs the same candidate set through lexical, dense, cross-encoder and RRF variants (`compare_rankers`). |
| `GET /api/metrics` | Request count, p50/p95/p99 latency, and constant-power energy and carbon **estimates** (not metered). |
| `GET /api/benchmarks/sample` | Static template. Reports `status: template_only`. |
| `GET /api/diagnostics` | Static description of configuration, sources, pipeline and limitations. |

## 4. Frontend

`App.tsx` has five tabs: Literature search, Find similar papers, Neural ranking lab, Efficiency report, and System & evaluation. All logic lives in one file. Business logic, such as fetch calls and parameter building, sits inside components.

## 5. Evaluation and experiments

- `eval/run_queries.py` runs a JSONL query set against a running API and writes ranked runs.
- `eval/score.py` computes nDCG@10, Recall@100, MRR@10 and MAP@100 from a qrels TSV.
- Only templates are included (`queries.template.jsonl`, `qrels.template.tsv`). **No relevance judgments are bundled**, so no benchmark result exists.
- `experiments/train_biencoder.py` and `experiments/train_cross_encoder.py` are training scaffolds. Their README states plainly that they are not evidence of improvement. No trained checkpoints exist.

## 6. Tests

`backend/tests/test_retrieval.py` has **9 tests**. They cover lexical ranking, evidence selection, the query-term audit, `compare_rankers` (with mocked neural models), cosine similarity, Ollama request batching, and provider selection. The suite has no source/API tests, no endpoint tests and no frontend tests.

## 7. Gaps relative to the NeurIR 2.0 specification

None of the following existed at `2ba69ef`:
- persistent storage
- knowledge graph or entity resolution
- query understanding or expansion
- structured or evidence-grounded extraction
- trend or gap analysis
- relevance-labelled benchmark data
- experiment tracking

## 8. Decisions taken from this audit

1. **Persistence: SQLite**, using the stdlib `sqlite3` module with no new dependency. It is local-first, file-based and adequate at research scale. A graph database was not introduced.
2. Preserve the live-API retrieval path and the existing ranking code. New capabilities are added beside them.
3. Phase order: foundation → knowledge graph → adaptive retrieval → research intelligence → evolution and gaps → self-evaluation → integration → validation.

## 9. Known technical debt at baseline

- `main.py` duplicates the source fan-out logic across `/api/search`, `/api/similar` and `/api/lab`.
- `/api/similar` has no general exception handler, unlike `/api/search`.
- The frontend is a single file and uses `any` heavily.
- CORS is hard-coded to localhost:5173.
