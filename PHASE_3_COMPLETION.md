# Phase 3 — Adaptive Multi-Stage Neural Retrieval: Completion Report

Date: 2026-12-16 · Branch: `feature/neurir-2.0-research-intelligence` · Plan: `PHASE_3_IMPLEMENTATION_PLAN.md`

## 1. Summary

NeurIR now has a second retrieval path, `/api/adaptive/search`, beside the original `/api/search`. The adaptive path:

1. interprets the query with deterministic rules (no LLM);
2. routes it to one of nine strategies;
3. expands it under drift guards;
4. retrieves with field-weighted BM25F and a cached bi-encoder;
5. adds bounded knowledge-graph signals;
6. fuses the lists with weighted RRF;
7. optionally reranks with a CPU cross-encoder.

Every stage, score, rank, timing and fallback is returned and shown in the UI.

Seven systems were evaluated on two public BEIR benchmarks with their own relevance labels. The main findings:

- **BM25F and the new hybrid (BM25F + bi-encoder, RRF) are large, statistically significant improvements over the original lexical scorer.**
  - SciFact nDCG@10: 0.487 → 0.724.
  - NFCorpus nDCG@10: 0.262 → 0.363.
  - Both p < 0.001.
- **The cross-encoder (`ms-marco-MiniLM-L-6-v2`) does *not* help on these scientific benchmarks.**
  - SciFact: it lowers nDCG@10 (hybrid 0.724 vs hybrid + CE 0.690, p = 0.014).
  - NFCorpus: it is neutral (p = 0.30).
  - It adds about 1.3 s per query on CPU.
- **The adaptive system is therefore not better than plain hybrid on these benchmarks.**
  - Most adaptive strategies rerank, so it inherits the cross-encoder's loss.
  - SciFact: 0.690 vs 0.724 (p = 0.017).
  - NFCorpus: 0.351 vs 0.363 (p = 0.09).
- **Knowledge-graph signals give a small, significant gain over adaptive on SciFact:** +0.0034 nDCG@10, p = 0.040, 7 queries better and 1 worse. That gain is too small to matter in practice.

No improvement from adaptive routing is claimed; see §6 for what these benchmarks can and cannot measure.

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
  P --> D[Dense bi-encoder<br/>bge-small-en-v1.5, 384-d, cached, exact cosine]
  P --> G[Graph signals<br/>entity anchors · author · citation and concept neighbours]
  ID & S & D & G --> F[Weighted RRF k=60<br/>ranks only, per-list weights from the strategy]
  F --> CE[Cross-encoder rerank<br/>top-N, CPU, batched]
  CE --> O[Ranked results + trace<br/>scores, ranks, explanations, timings, fallbacks]
```

Code lives in `backend/app/adaptive/`:

| Module | Responsibility |
|---|---|
| `text.py` | Analyzer: NFKD fold, lowercase, stopwords, Snowball stemming |
| `vocabulary.py` | Curated acronyms (ambiguous ones gated by context), synonym sets, method aliases, dataset names |
| `understanding.py` | `interpret()` → Pydantic `QueryInterpretation`. Records intent, secondary intents and the rules that fired, plus: entities, methods, datasets, temporal constraint, authors, institutions, identifiers, comparison targets, specificity, ambiguity |
| `expansion.py` | `expand()`. Original terms carry weight 1.0; expansions 0.25–0.5, capped at 3 per term and 12 in total. Rejected candidates and the reason for each are recorded |
| `sparse.py` | `BM25FIndex`: k1 1.2, b 0.75; field weights title 2, abstract 1, keywords/concepts/methods/datasets 1.5 |
| `dense.py` | Model registry with query/document prefixes, `load_encoder()` (never raises), SQLite `EmbeddingCache` keyed by model+revision+text hash, exact `DenseIndex` |
| `fusion.py` | Weighted RRF with deterministic tie-breaking |
| `rerank.py` | `load_reranker()`: cross-encoder on CPU, batched, configurable depth; load failure becomes a recorded fallback |
| `router.py` | `select_strategy()`: identifier_lookup, known_item, comparative, author, structured, semantic, hybrid_technical, hybrid_default, citation |
| `graph_signals.py` | Entity-anchor, author, citation and concept signals from the Phase 2 graph. Graph-only candidates are flagged and their weight is bounded |
| `pipeline.py` | `RetrievalEngine.run()`: per-result evidence for each list, explanations and a stage trace |
| `service.py` | Live provider records → documents; merges with stored graph papers, deduplicating by identifier only (never by title) |
| `evaluation.py` | nDCG/Recall/P/MRR/MAP, paired randomisation test, bootstrap CI, latency summary |
| `api.py` | `GET /api/adaptive/interpret`, `/status`, `/search` |

**Graph influence is bounded.** The graph list enters RRF with weight 0.5 when the router targets it, and 0.25 as background. As a result, a paper found only through the graph ranks below any paper both direct retrievers placed in their top 10. Graph-only results are labelled in the API and UI. A paper reached both directly and through the graph appears once.

**Schema.** Migration `0.8.0` adds `embedding_cache`.

**Configuration** (environment variables):
- `NEURIR_DENSE_ENABLED`
- `NEURIR_CROSS_ENCODER_ENABLED`
- `NEURIR_ADAPTIVE_EMBEDDING_PROVIDER`
- `NEURIR_ADAPTIVE_EMBEDDING_MODEL`
- `NEURIR_ADAPTIVE_CROSS_ENCODER_MODEL`
- `NEURIR_DEVICE`

The neural stack is optional (`backend/requirements-neural.txt`). Without it, adaptive search still runs BM25F with graph signals and reports `dense_unavailable` and `rerank_unavailable` as fallbacks.

## 3. Models

| Role | Model | Revision | Notes |
|---|---|---|---|
| Bi-encoder | `BAAI/bge-small-en-v1.5` | `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` | 384-d, normalised, BGE query instruction prefix |
| Cross-encoder | `cross-encoder/ms-marco-MiniLM-L-6-v2` | `233902d25c440f23af6f7d6e94d2946bac0bee0a` | CPU, batch 32, rerank depth 50 |

**Dense model selection** used the SciFact **train** split (809 queries) only, so test numbers are unaffected:

| Model | nDCG@10 | Recall@100 | p50 query ms |
|---|---|---|---|
| `sentence-transformers/all-MiniLM-L6-v2` | 0.6613 | 0.9324 | 19.3 |
| `intfloat/e5-small-v2` | 0.7032 | 0.9295 | 33.0 |
| **`BAAI/bge-small-en-v1.5`** | **0.7471** | **0.9652** | 32.4 |

Encoding a full corpus on CPU (Apple M3) takes about 150–205 s. Vectors are cached, so re-runs reuse them.

## 4. Evaluation results (test splits)

**Setup**
- Systems: the original lexical scorer, BM25F, dense, hybrid (RRF), hybrid + cross-encoder, adaptive, and adaptive + KG.
- Every system searches the full corpus with the same queries and the dataset's own qrels.
- Retrieval depth: 100.
- Significance: two-sided paired randomisation test with 10,000 permutations, seed 42. Confidence intervals are 95% bootstrap.
- Hardware: Apple M3, CPU only.
- Full reports: `eval/results/scifact-test.md`, `eval/results/nfcorpus-test.md`. Machine-readable versions: the `.json` files beside them.

### SciFact (300 queries, 5,183 documents)

| System | nDCG@10 (95% CI) | Recall@10 | Recall@100 | MRR@10 | MAP@100 | p50 ms |
|---|---|---|---|---|---|---|
| original_lexical | 0.4867 (0.434–0.536) | 0.5948 | 0.8118 | 0.4595 | 0.4555 | 345.5 |
| bm25f | 0.7024 (0.659–0.743) | 0.8360 | 0.9282 | 0.6649 | 0.6598 | 4.3 |
| dense | 0.7077 (0.662–0.748) | 0.8362 | 0.9433 | 0.6758 | 0.6669 | 37.4 |
| **hybrid** | **0.7244** (0.682–0.762) | **0.8554** | 0.9650 | **0.6894** | **0.6822** | 37.3 |
| hybrid_rerank | 0.6903 (0.646–0.732) | 0.8239 | 0.9650 | 0.6562 | 0.6497 | 1330.0 |
| adaptive | 0.6902 (0.648–0.732) | 0.8239 | 0.9717 | 0.6573 | 0.6493 | 1388.2 |
| adaptive_kg | 0.6936 (0.651–0.735) | 0.8339 | **0.9733** | 0.6586 | 0.6502 | 1472.3 |

Paired tests on nDCG@10:

| Comparison | Δ | p |
|---|---|---|
| bm25f vs original_lexical | +0.216 | 0.0001 |
| hybrid vs bm25f | +0.022 | 0.059 |
| hybrid vs hybrid_rerank | +0.034 | 0.014 |
| hybrid vs adaptive | +0.034 | 0.017 |
| adaptive_kg vs adaptive | +0.0034 | 0.040 (7 better / 1 worse) |

**Knowledge graph used for adaptive_kg.** It was built from real metadata only, with the Phase 2 `GraphBuilder`:
- 5,183 papers.
- 4,879 with Semantic Scholar metadata (authors, year, references).
- 4,607 with Europe PMC MeSH terms or keywords.
- 1,070 within-corpus citations.
- Edges: 35,650 AUTHORED_BY; 68,843 STUDIES_CONCEPT; 384 USES_METHODOLOGY; 5 USES_DATASET.

### NFCorpus (323 queries, 3,633 documents; no graph metadata, so no adaptive_kg)

| System | nDCG@10 (95% CI) | Recall@10 | Recall@100 | MRR@10 | MAP@100 | p50 ms |
|---|---|---|---|---|---|---|
| original_lexical | 0.2622 (0.229–0.295) | 0.1194 | 0.2259 | 0.4582 | 0.1122 | 247.6 |
| bm25f | 0.3267 (0.290–0.362) | 0.1509 | 0.2487 | 0.5379 | 0.1465 | 1.1 |
| dense | 0.3415 (0.306–0.375) | 0.1607 | 0.3095 | 0.5358 | 0.1567 | 33.5 |
| **hybrid** | **0.3625** (0.325–0.398) | **0.1717** | **0.3184** | 0.5750 | 0.1716 | 30.9 |
| hybrid_rerank | 0.3552 (0.318–0.391) | 0.1668 | 0.3184 | **0.5816** | **0.1727** | 1298.5 |
| adaptive | 0.3513 (0.314–0.387) | 0.1626 | 0.3128 | 0.5747 | 0.1677 | 1327.0 |

Paired tests on nDCG@10:

| Comparison | Δ | p |
|---|---|---|
| bm25f vs original_lexical | +0.065 | 0.0001 |
| hybrid vs bm25f | +0.036 | 0.0001 |
| hybrid vs hybrid_rerank | +0.007 | 0.30 |
| hybrid vs adaptive | +0.011 | 0.088 |

**Comparison with published figures.** These numbers are consistent with published results:
- BEIR reports BM25 at 0.665 on SciFact and 0.325 on NFCorpus.
- BGE-small reports about 0.71 on SciFact and 0.34 on NFCorpus.

**Interpretation**
- Field weighting, stemming and a proper BM25 replace the original per-candidate-set scaled composite. That change accounts for most of the gain.
- Dense retrieval adds recall, and RRF of the two is the best system on both datasets.
- The MS MARCO cross-encoder was trained on web questions, and it re-orders scientific claims (SciFact) and nutrition queries (NFCorpus) worse than the fused ranking it receives.
- The router chose these strategies:
  - SciFact: 157 hybrid_default, 126 hybrid_technical, 10 author, 5 comparative, 2 known_item.
  - NFCorpus: 182 semantic, 71 known_item, 51 hybrid_technical, 11 comparative, 3 structured, 3 author, 2 hybrid_default.
  - Nearly all of these strategies rerank, so adaptive tracks hybrid_rerank closely (SciFact Δ = −0.0001, p = 0.99).

## 5. Tests and verification

| Suite | Result |
|---|---|
| Backend, base Python (neural stack absent, models disabled) | **198 passed, 3 skipped** (the 3 skipped are the real-inference tests) |
| Backend, `.venv` with `NEURIR_RUN_NEURAL_TESTS=1` | **201 passed**: real bge-small and cross-encoder inference, with no test doubles |
| Frontend Vitest | 7 passed |
| Frontend `npm run build` | succeeds |

New test files:
- `test_adaptive_query.py` (38 tests): understanding, intents, expansion drift guards.
- `test_adaptive_retrieval.py` (17 tests): BM25F against hand-computed scores, RRF, the pipeline, fallbacks, graph bounding, deduplication by identifier only.
- `test_adaptive_api.py` (6 tests): endpoints, validation (422/502), and that existing endpoints are unchanged.
- `test_neural_inference.py` (3 tests): real models. These are opt-in and reported as skipped when not run.

**Manual check.** I ran the UI in a browser against the live API, with real models and live arXiv, Europe PMC and Crossref sources. The query was "GNN vs CNN for molecular property prediction since 2020". What happened:
- The router picked the comparative strategy.
- The year constraint was parsed.
- GNN was expanded; CNN was rejected as an ambiguous acronym.
- A provider timeout was recorded and shown as a fallback.
- Stage timings and per-result explanations rendered correctly.

## 6. Limitations (explicit)

**What the evidence does and does not show**
- **Adaptive routing is not shown to improve effectiveness.** The BEIR queries are claims and topic titles. They contain almost no author names, dates, identifiers or comparisons, so these benchmarks cannot test the router's behaviour for those intents. That behaviour is covered only by unit tests and the manual check.
- **The cross-encoder lowers nDCG@10 on SciFact and is neutral on NFCorpus, yet the adaptive default still reranks.** Before changing that default, it should be checked on a train split, not the test results. Alternatives:
  - a science-domain cross-encoder;
  - a reranker fine-tuned with the existing `train_cross_encoder.py`;
  - keeping the CE score as a feature rather than the final order.
- **The KG gain is small (+0.003) and was measured on SciFact only.** NFCorpus has no comparable metadata. The graph was built from Semantic Scholar and Europe PMC: 304 SciFact papers had no S2 record and 576 had no MeSH terms or keywords.

**Engineering limitations**
- Dense search is exact (brute-force cosine) over numpy. That is fine for thousands of documents but not for millions; an ANN index is still needed.
- Query understanding is rule-based with a curated vocabulary. Terms outside the vocabulary get no acronym or synonym expansion. Intent rules are English-only.
- `bge-small-en-v1.5` is a general-domain model.
- CPU latency:
  - with reranking: about 1.3–1.5 s per query at depth 50;
  - without reranking: about 35 ms;
  - live search adds provider fetch time, which dominated in manual tests (18.5 s in the check above, including a Europe PMC timeout).
- The first adaptive search loads the models, which takes about 7–17 s. `/api/adaptive/status?load=true` can warm them up in advance.

**Evaluation and environment**
- The benchmark JSON reports `snowballstemmer: null` because the module has no `__version__`. The installed version is 2.2.0, and the script now reads it from package metadata.
- Benchmarks ran from a working tree with uncommitted files (`git_dirty: true` at `e850c8b`): the benchmark scripts themselves, which are committed after the runs.
- Docker builds were not run in this phase.

## 7. Reproduce

```bash
python -m venv --system-site-packages .venv && .venv/bin/pip install -r backend/requirements.txt -r backend/requirements-neural.txt
python eval/benchmark/datasets.py download scifact && python eval/benchmark/datasets.py download nfcorpus
python eval/benchmark/datasets.py metadata scifact
.venv/bin/python eval/benchmark/run_benchmark.py --dataset scifact --split test
.venv/bin/python eval/benchmark/run_benchmark.py --dataset nfcorpus --split test --systems original_lexical,bm25f,dense,hybrid,hybrid_rerank,adaptive
cd backend && NEURIR_RUN_NEURAL_TESTS=1 ../.venv/bin/python -m pytest tests -q
```

Phase 4 has not been started.
