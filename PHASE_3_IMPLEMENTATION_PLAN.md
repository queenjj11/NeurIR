# Phase 3 — Adaptive Multi-Stage Retrieval: Implementation Plan

**Base commit:** `d32095c` (Phase 2) · **Branch:** `feature/neurir-2.0-research-intelligence`

## 1. Audit of the existing retrieval stack

| Component | Found at `d32095c` | Decision |
|---|---|---|
| `backend/app/retrieval.py` (the spec's `backend/app/retrieval/` does not exist; this module is it) | Re-ranks a live candidate set from arXiv, Europe PMC and Crossref. The lexical score is `0.55·title-BM25 + 0.30·abstract-BM25 + 0.15·coverage`, min-max scaled per request. Dense (Ollama `nomic-embed-text` or SentenceTransformers `all-MiniLM-L6-v2`) and cross-encoder (`ms-marco-MiniLM-L-6-v2`) are optional and fused with RRF (k=60). Missing models are reported, never faked. | **Kept unchanged** as the "original baseline" and for `/api/search`, `/api/similar` and `/api/lab`. Phase 3 is a new package beside it. |
| Tokenisation | One regex, lower-case, no stop words, no stemming, so "networks" ≠ "network". | The new sparse stage adds stop words and Snowball stemming (`snowballstemmer`, pure Python, the one new core dependency). |
| BM25 | Scores the candidate list only; no index; IDF from 20–40 live documents. | New inverted index with BM25F field weighting, usable over a full corpus. |
| Dense retrieval | No index, no cache, re-encodes every candidate on every request; no query/document prefixes for models that need them. | New dense stage: model registry with prefixes, batched encoding, persistent SQLite embedding cache (migration 0.8.0), exact cosine top-k. |
| Cross-encoder | Scores every candidate; batch 16; uses the default device. | New reranker: configurable candidate limit, CPU by default, status reporting, caching, rank-change trace. |
| `experiments/train_biencoder.py` / `train_cross_encoder.py` | Fine-tuning scaffolds on `all-MiniLM-L6-v2` (MultipleNegativesRankingLoss) and `ms-marco-MiniLM-L-6-v2` (binary labels). No trained checkpoints exist. | The same base architectures are the defaults, so a checkpoint trained by these scripts drops in through `NEURIR_EMBEDDING_MODEL` / `NEURIR_CROSS_ENCODER_MODEL`. |
| `eval/` | `run_queries.py` (calls `/api/search`) and `score.py` (nDCG@10, Recall@100, MRR@10, MAP@100). Only templates; **no queries and no qrels**. | The scorer is generalised (adds P@K, Recall@K, per-query output, significance testing). Benchmarks with human judgments come from BEIR (below); no labels are created. |
| Knowledge graph (Phase 2) | Typed edges, `search_nodes`, `related_papers`, citation walks, `PaperDAL.find_by_identifier`. | Reused for graph signals and for deduplicating live results against stored papers. |
| Environment | Python 3.12, PyTorch 2.14 (conda). No `transformers`/`sentence-transformers`. Ollama not running. Apple M3, 16 GB, no CUDA. | Neural packages go in a git-ignored `.venv` (`--system-site-packages` to reuse PyTorch). Core install stays model-free; every neural stage degrades to a recorded fallback. |

## 2. Architecture

```mermaid
flowchart TD
  Q[Query] --> U[Query understanding<br/>rules → QueryInterpretation]
  U --> R[Strategy router<br/>deterministic rule table]
  U --> X[Expansion<br/>acronyms · synonyms · method aliases · graph concepts<br/>drift guards]
  R -->|plan| P[Pipeline]
  X --> P
  P --> ID[Identifier lookup<br/>DOI · arXiv · PMID]
  P --> S[Sparse BM25F<br/>title · abstract · keywords · concepts · methods · datasets]
  P --> D[Dense bi-encoder<br/>cached embeddings, exact cosine]
  P --> G[Graph signals<br/>entity anchors · citation and concept neighbours of top hits]
  ID & S & D & G --> F[Weighted RRF<br/>ranks only, per-list weights from the strategy]
  F --> CE[Cross-encoder rerank<br/>top-N, CPU, batched]
  CE --> O[Ranked results + trace<br/>scores, ranks, explanations, timings, fallbacks]
```

**Corpora.** One pipeline runs over three document sources:
- the **live candidate set** from arXiv, Europe PMC and Crossref, merged with stored graph papers and deduplicated by identifier;
- the **local graph corpus**, the complete papers in SQLite;
- the **benchmark corpus** (BEIR).

## 3. Stages and models

| Stage | Method | Default model / parameters | Why |
|---|---|---|---|
| Understanding | Deterministic rules over patterns, a curated vocabulary and the gazetteer | — | No LLM needed. Transparent and testable; every decision records the rule that fired. |
| Expansion | Curated acronyms (context-gated when ambiguous), synonym sets, gazetteer method aliases, graph concept co-occurrence (minimum support, capped) | ≤ 3 per term, ≤ 12 total, weight ≤ 0.5 | Original terms always weight 1.0, so expansions cannot dominate. |
| Sparse | BM25F (field-weighted term frequency, then saturation) | k1 = 1.2, b = 0.75; weights title 2.0, abstract 1.0, keywords/concepts 1.5, methods/datasets 1.5 | Title matches count more than incidental abstract matches; one principled score instead of a sum of separately normalised BM25s. |
| Dense | Bi-encoder, normalised embeddings, exact inner product | Selected on **SciFact train** among `all-MiniLM-L6-v2` (384-d, same base as the training script), `BAAI/bge-small-en-v1.5` (384-d), `intfloat/e5-small-v2` (384-d) | Runs on a laptop CPU. Selecting on the train split keeps the test split clean. Scientific models such as SPECTER2 are trained for paper↔paper similarity and need adapters, so they are documented, not defaults. |
| Fusion | Weighted Reciprocal Rank Fusion, `Σ wᵢ / (60 + rankᵢ)` | k = 60 | BM25, cosine and logits have incomparable scales; RRF uses only ranks. |
| Rerank | Cross-encoder over the fused top-N | `cross-encoder/ms-marco-MiniLM-L-6-v2`, N = 50, batch 32, CPU | Same base as `train_cross_encoder.py`. |
| Graph | (a) papers linked to concepts, methods, datasets or authors named in the query; (b) citation and shared-specific-concept neighbours of the top direct hits | graph list weight 0.25–0.5 by strategy | Bounded influence. A graph-only paper at graph rank 1 with weight 0.35 scores 0.0057, below a paper ranked 10th by both direct retrievers (0.0286). |

## 4. Adaptive routing

| Detected intent / signal | Strategy | Stages and list weights |
|---|---|---|
| DOI or arXiv ID in the query | `identifier_lookup` | Identifier lookup → sparse 1.0 → no expansion, no rerank |
| Quoted or title-like query (long, title case) | `known_item` | Sparse 1.0, dense 0.5, no expansion, no rerank |
| Definition ("what is X") or broad natural-language question | `semantic` | Dense 1.0, sparse 0.5, light expansion, rerank |
| Specific technical terminology (acronyms, method names) | `hybrid_technical` | Sparse 1.0, dense 1.0, acronym expansion, rerank |
| Comparative ("X vs Y") | `comparative` | Hybrid, per-side sparse queries, deeper pool (100), rerank |
| Methodology or dataset discovery | `structured` | Hybrid + graph (`USES_*`) 0.5, rerank |
| Citation / related work | `citation` | Hybrid + graph citation walk 0.5, rerank |
| Author or institution constraint | `author` | Hybrid + graph `AUTHORED_BY` filter-boost 0.5 |
| Temporal constraint | Any strategy plus a year filter; "recent" means the last 3 years and falls back to unfiltered if empty | — |
| Nothing specific | `hybrid_default` | Sparse 1.0, dense 1.0, rerank |

Every run records the intent, the rules that fired, the strategy, the stages executed or skipped and why, candidate counts per stage, the scores and ranks per stage, timings, and fallbacks (for example, dense unavailable → sparse-only, recorded as such).

## 5. Data and evaluation

**Benchmarks.** Public, human-judged, scientific:
- **BEIR SciFact.** 5,183 abstracts. 300 test queries and 809 train queries with expert-annotated qrels.
- **BEIR NFCorpus.** 3,633 medical documents. 323 test queries with graded qrels.

Archives are verified by SHA-256 and stored in git-ignored `eval/data/`.

**Graph for the benchmark.** Built with the Phase 2 builder from real metadata only:
- authors, references and fields of study from Semantic Scholar's batch API (SciFact IDs are S2 corpus IDs);
- MeSH and keywords from Europe PMC;
- method and dataset mentions from the gazetteer.

NFCorpus has no resolvable IDs, so its graph variant is reported as not applicable.

**Systems compared:**
1. original lexical baseline (`retrieval.lexical_components`)
2. BM25F
3. dense
4. hybrid RRF
5. hybrid + cross-encoder
6. adaptive
7. adaptive + KG

**Metrics:**
- nDCG@10, Recall@10/100, P@10, MRR@10 and MAP@100;
- latency p50/p95 per query;
- paired randomisation tests (10,000 permutations, seed 42) against BM25F on nDCG@10.

**Recorded with every run:** model names and revisions, package versions, hardware, seeds, dataset checksums and configuration, written as machine-readable JSON plus a Markdown report in `eval/results/`.

**Selection discipline.** Model choice and any weight check use SciFact **train**. Test numbers are produced once with the frozen configuration.

## 6. API and frontend

**API:**
- `GET /api/adaptive/interpret?q=`
- `GET /api/adaptive/search?q=&source=&limit=&year_from=&year_to=&rerank=&graph=`
- `GET /api/adaptive/status` (models, cache)

Existing endpoints are unchanged.

**Frontend.** The search tab gains a retrieval mode switch (adaptive by default, classic available). It shows:
- the query interpretation strip;
- original vs expanded term chips;
- a strategy badge;
- per-result rank explanations and graph indicators;
- a collapsible technical panel with stages, counts, timings and fallbacks.

## 7. Tests

Deterministic fixtures with no network:
- intent classification table, entities, temporal and author extraction;
- expansion and drift cases (for example, "IR spectroscopy" must not become "information retrieval");
- BM25F field weighting and stemming;
- dense with a fake encoder that is clearly labelled as a test double;
- RRF arithmetic; reranker failure paths; routing table;
- graph signals on a temporary graph; deduplication across live and local results;
- determinism; missing metadata;
- API validation and regression of `/api/search`, `/api/lab` and `/api/graph`.

A separate, opt-in test marker runs **real model inference** when the models are present. The report states which tests ran.
