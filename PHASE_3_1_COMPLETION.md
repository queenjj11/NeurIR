# Phase 3.1 — Retrieval Optimization and Evaluation Hardening: completion report

**Date:** 2026-12-17 · **Branch:** `feature/neurir-2.0-research-intelligence` · **Plan:** `PHASE_3_1_IMPLEMENTATION_PLAN.md`

All selections were made on **validation splits only**: SciFact train (809 queries) and NFCorpus dev (324 queries).
The configuration was frozen in `eval/results/phase3_1-frozen.json` and committed (`a76033d`) before any Phase 3.1
test-set run. Each test split was then run once. One later test rerun is post-hoc and is labelled as such (§3.3).

## 1. What changed and why

| Area | Before (Phase 3) | Now (Phase 3.1) | Evidence |
|---|---|---|---|
| Default reranking in adaptive | Most strategies reranked the top 50 with MS MARCO MiniLM-L6 (replace order by logit) | Off in every strategy. Available on request (`rerank=true`, `hybrid_rerank` mode) | `phase3_1-validation.md` |
| Rerank method | Replace only | `replace` or `interp`: α·z(logit) + (1−α)·z(fused score) | same |
| Fusion | Weighted RRF k=60 | RRF stays the default. Min-max CombSUM is available for the two-list hybrid (`fusion="combsum_minmax"`) | same |
| Background graph lists | Concept and citation lists at weight 0.25 for every open-ended strategy | Off (weight 0). Targeted graph modes (citation, author, entity anchor) unchanged | `phase3_1-kg-diagnosis.md` |
| Query understanding | v1 | v2: author, recency, year, methodology and quoted-title fixes (below) | `routing-before/after.md` |
| Known-item lookup | Identifier lookup only | + exact-title lookup and author-metadata lookup, each fused as its own list | same |
| Dense index | Exact only | Exact (default) or optional HNSW (`hnswlib`) with persistence, add/remove and exact fallback | `phase3_1-ann.md` |
| UI | Stage strip at the top | One-line run summary: strategy, reranking on/off and why, graph used, time, degraded modes. Stages moved into the collapsed technical panel. Classic hybrid unchanged | Vitest |

Query-understanding fixes, each found on the routing suite:
- "by X" needs a person-name shape or a request cue. Gene and protein names had been read as authors in claims.
- Bare *new*, *current* and *emerging* no longer imply recency.
- A bare year inside a long statement (more than 12 tokens, no publication cue) is not used as a filter.
- "How does X affect Y" is not a methodology question.
- Quoted text is not scanned for authors or dates.

## 2. Cross-encoder diagnosis (WS1)

Validation, nDCG@10. The control is hybrid RRF (SciFact train 0.7515, NFCorpus dev 0.3397).

| Factor examined | Finding |
|---|---|
| Replace vs control | Every replace configuration lowers SciFact (−0.022 to −0.189, all p ≤ 0.001). NFCorpus is −0.000 to −0.044 |
| Model size | MiniLM-L12 is no better than L6 (SciFact −0.036 vs −0.038 @50; NFCorpus worse, −0.019) |
| Truncation | Only 5.5% / 4.8% of pairs exceed 512 tokens. Cutting to 256 tokens *hurts* (−0.052) and title-only hurts badly (−0.189), so the model uses the abstract and truncation is not the cause |
| Depth | Damage grows with depth (@10 −0.022 … @100 −0.040) |
| Score sorting | Verified correct: logit descending, ties broken by fused rank (unit test) |
| Replacing hybrid signals | Yes, this is the cause. Interpolating the logit with the fused score at α=0.25 turns the loss into a small gain (L6 +0.003 mean, L12 +0.0045 mean, neither significant). Rank-RRF of CE and fused ranks is neutral to negative |
| Query categories | The loss is concentrated in exploratory queries (SciFact n=798, −0.038). No category shows a reliable gain |
| Domain mismatch | MS MARCO models are trained on web questions and passages, while SciFact queries are claims. The biomedical `ncbi/MedCPT-Cross-Encoder` was planned, but its weights download stalled (the connection closed after about 940 KB), so it is **not evaluated**. It is listed as the main follow-up |

**Decision:** reranking stays **disabled by default**. The best validated configuration (MiniLM-L12, interp α=0.25,
depth 50) was benchmarked on test. It is within noise of hybrid and about 2.7 s per query on CPU, so it is not enabled.

## 3. Results

### 3.1 Test splits (frozen configuration, one run each; `eval/results/*-test-phase3_1.md`)

nDCG@10 (95% bootstrap CI for SciFact). Latency is p50 per query on Apple M3 CPU.

| System | SciFact | NFCorpus | p50 ms SciFact / NFCorpus |
|---|---|---|---|
| 1. Original lexical scorer | 0.4867 | 0.2622 | 349 / 243 |
| 2. BM25F | 0.7024 | 0.3267 | 4.4 / 1.1 |
| 3. Dense bge-small | 0.7077 | 0.3415 | 38 / 27 |
| 4. Hybrid (RRF, control) | 0.7244 (0.682–0.762) | 0.3625 | 49 / 29 |
| 4b. Hybrid, min-max CombSUM (validated) | **0.7435** (0.703–0.780) | **0.3653** | 44 / 28 |
| Phase 3 rerank (L6, replace @50) | 0.6903 | 0.3552 | 1,506 / 1,450 |
| 5. Best validated rerank (L12, interp α=.25 @50) | 0.7347 | **0.3655** | 2,734 / 2,712 |
| 6. Adaptive | 0.7313 | 0.3544 | 53 / 37 |
| 7. Adaptive + graph (frozen config) | 0.6742 | — | 96 / — |

Paired randomisation tests (10,000 permutations, nDCG@10):

| Comparison | SciFact Δ (p) | NFCorpus Δ (p) |
|---|---|---|
| CombSUM vs hybrid | **+0.0192 (0.002)** | +0.0027 (0.43) |
| Best rerank vs hybrid | +0.0103 (0.16) | +0.0030 (0.35) |
| Phase 3 rerank vs hybrid | −0.0341 (0.014) | −0.0073 (0.30) |
| Adaptive vs hybrid | +0.0069 (0.095) | **−0.0081 (0.002)** |
| Adaptive + graph vs adaptive | **−0.0571 (<0.001)** | — |

All four Phase 3 baselines (systems 1–4 and the Phase 3 rerank) reproduce to the fourth decimal, which checks the benchmark's reproducibility.

### 3.2 Old vs new

| System | Phase 3 SciFact | Phase 3.1 SciFact | Phase 3 NFCorpus | Phase 3.1 NFCorpus |
|---|---|---|---|---|
| Hybrid | 0.724 | 0.724 (CombSUM 0.744) | 0.363 | 0.363 (CombSUM 0.365) |
| Adaptive | 0.690 | **0.731** | 0.351 | 0.354 |
| Adaptive + graph | 0.694 | 0.674 frozen → 0.732 post-hoc | — | — |
| Adaptive p50 latency | ~1.3 s | 53 ms | ~1.3 s | 37 ms |

### 3.3 The knowledge-graph regression and its post-hoc fix

With reranking off, adaptive + graph fell to 0.674 on the test run. The cross-encoder had been reordering the head
and masking the graph lists. The cause was diagnosed on **SciFact train** (`phase3_1-kg-diagnosis.md`):

| Variant (SciFact train) | nDCG@10 | Δ vs no graph (p) | Graph paper at rank 1 |
|---|---|---|---|
| Adaptive, no graph | 0.7490 | — | 0 |
| + graph as frozen (background weight 0.25) | 0.6875 | −0.0616 (0.001) | 627 / 809 |
| Background weight 0.1 | 0.7234 | −0.0257 (0.001) | 550 |
| Background weight 0 | 0.7488 | −0.0002 (0.86) | 3 |
| Graph lists on, graph-concept expansion off | 0.6857 | −0.0634 (0.001) | 625 |

The background lists are the harmful component, and graph expansion is harmless, so they were switched off (`6d00f32`).
A SciFact test rerun then gives adaptive + graph **0.7318**, against adaptive at 0.7313 (p=0.84). This rerun is **post-hoc**:
the fix was chosen on train, but the question was prompted by the test result. Its file says so
(`scifact-test-phase3_1-posthoc-kg.md`). The graph adds no measurable gain on SciFact claims.

### 3.4 Routing suite (WS2; `eval/routing/`, `routing-before/after.md`)

There are 385 cases: 334 generated from real SciFact and Semantic Scholar metadata, plus 51 hand-written cases whose labels
were set before the system was run. These are routing and known-item labels, kept apart from BEIR qrels, and no relevance
labels were invented. The same suite was used to develop the fixes, so the after column is **in-sample**.

| Measure | Before (Phase 3) | After |
|---|---|---|
| Intent accuracy (parser only) | 0.810 | 0.821 |
| SciFact claims given spurious author/date/identifier structure | 9 / 150 | 2 / 150 |
| Entity F1: authors / years / recency | 0.947 / 0.962 / 0.615 | 1.000 / 0.980 / 1.000 |
| End-to-end strategy accuracy (title, quoted, DOI, PMID, arXiv, author) | — | 1.000 on each |
| Author queries: recall of the author's papers in top 10 | 0.008 | **1.000** (hybrid 0.000) |
| DOI / PMID / arXiv target at rank 1 | 1.000 | 1.000 (hybrid 0.000) |
| Exact or quoted title at rank 1 | 1.000 | 1.000 (hybrid 1.000) |
| Year-constrained: top 10 inside the range | 1.00 | 1.00 (hybrid 0.37) |
| Adaptive p50 latency | 4.5–5.5 s (reranked strategies), 0.29 s (lookups) | 0.18–0.26 s for all strategies |

Remaining weaknesses: dataset entity F1 is 0.571 (GWAS is not in the vocabulary, for example). The parser alone sends
plain-text exact titles to `hybrid_default`; only the pipeline's title lookup routes them correctly.

### 3.5 ANN (WS4; `phase3_1-ann.md`)

`hnswlib` HNSW (M=32, efConstruction=200, efSearch=128, seed 42). FAISS was tried first and rejected: its macOS wheel and
PyTorch's each load their own OpenMP runtime, which aborts the process (`OMP: Error #15`).

| Corpus (validation queries) | Overlap@10 | nDCG@10 exact / HNSW | Search p50 exact / HNSW | Memory exact / HNSW |
|---|---|---|---|---|
| SciFact, 5,183 docs | 0.9994 | 0.7471 / 0.7471 | 0.19 / 0.99 ms | 7.6 / 9.0 MB |
| NFCorpus, 3,633 docs | 0.9895 | 0.3283 / 0.3264 | 0.11 / 0.70 ms | 5.3 / 6.3 MB |

A synthetic sweep (random vectors; latency and memory only) reaches 500k documents. There, exact search costs about 17 ms
p50 against 5.5 ms for HNSW, with a 732 MB matrix against an 864 MB index and a 17-minute build on 8 threads.
Random-vector recall (0.09 at 500k) is a worst-case bound, not a prediction.

**Conclusion:** at NeurIR's current scale, exact search is faster, exact and smaller. HNSW is implemented, tested and
optional (`NEURIR_DENSE_INDEX=hnsw|auto`), and is worth enabling only for corpora in the millions.

## 4. Tests

| Suite | Result | Kind |
|---|---|---|
| Backend, base Python (no torch, no hnswlib) | 227 passed, 6 skipped | Mocked encoders and rerankers |
| Backend, `.venv` with `NEURIR_RUN_NEURAL_TESTS=1` | **233 passed** | Includes real bge-small and cross-encoder inference and real hnswlib |
| Frontend `npm test` | 10 passed (2 files) | Pure helpers: run summary, fallbacks, labels |
| `npm run build` | passes | — |

New tests (`backend/tests/test_phase3_1.py`, plus updates in the existing files):
- Understanding precision: gene and protein names, recency words, years in statements, quoted titles, methodology.
- Exact-title and author lookups.
- Rerank ordering and tie-breaking, interp rerank, CombSUM fusion.
- The experiment harness's `rrf` / `norm_fusion` / `rerank`.
- HNSW against exact search, add/remove/compact/persist, and stale-manifest detection (model, corpus, missing index).
- The engine with HNSW against exact, reuse of a persisted index, the year-filter fallback to exact, and fallback without hnswlib.
- No default reranking and no background graph lists.
- API compatibility (`rerank=true` still works, and fallbacks are reported).

Benchmark reproducibility was checked by re-running the frozen systems: Phase 3 numbers reproduced exactly.

Not done: no browser walkthrough of the new run-summary bar this phase. It is covered only by unit tests and the type-checked build.

## 5. Limitations

- **MedCPT and other biomedical rerankers were not evaluated**, because the download stalled. Whether a domain-matched
  cross-encoder helps is still open.
- The routing-suite gains are in-sample, and the author and year categories come from SciFact metadata only.
- Adaptive is still significantly below hybrid on NFCorpus (−0.008, p=0.002). Expansion and understanding rewrites appear
  to cost a little on short NFCorpus queries; this was not diagnosed.
- CombSUM was validated only for the two-list hybrid. It is not the default and is not used inside adaptive.
- The knowledge graph adds no measured gain on BEIR claims. Its targeted modes (citation, author, entity) are untested
  against relevance judgments.
- The synthetic ANN sweep's exact-search latencies are noisy (`phase3_1-ann.md`). No large real corpus was available.
- Latency is single-machine (Apple M3), CPU for the benchmarks.

## 6. Reproduce

```bash
.venv/bin/python eval/benchmark/experiments.py signals          # validation caches (eval/data/cache, git-ignored)
.venv/bin/python eval/benchmark/experiments.py ce --variant minilm6-512 --device mps
.venv/bin/python eval/benchmark/experiments.py report           # phase3_1-validation.md
.venv/bin/python eval/benchmark/kg_diagnosis.py                 # phase3_1-kg-diagnosis.md
.venv/bin/python eval/benchmark/ann_eval.py                     # phase3_1-ann.md
python eval/routing/build_suite.py && .venv/bin/python eval/routing/evaluate.py --label after
.venv/bin/python eval/benchmark/run_benchmark.py --dataset scifact --split test --tag phase3_1
```

Versions: torch 2.14.0, sentence-transformers 5.7.0, hnswlib 0.8.0 and numpy 1.26.4 on Python 3.12.7. The models are
`BAAI/bge-small-en-v1.5` (rev 5c38ec7c), `cross-encoder/ms-marco-MiniLM-L-6-v2` (rev 233902d2) and
`cross-encoder/ms-marco-MiniLM-L-12-v2`. Seed 42. Every result JSON records model revisions and package versions.

## 7. Recommended next phase

1. Evaluate a domain-matched reranker (MedCPT, or a SciFact-style claim/abstract model) with the existing harness,
   once its weights can be fetched. Use the same validation-only protocol.
2. Validate CombSUM inside adaptive (multi-list score ranges) before considering it as the default.
3. Diagnose adaptive's small NFCorpus loss: expansion vs understanding rewrites, per query type.
4. Then Phase 4 (research intelligence), which was not started.
