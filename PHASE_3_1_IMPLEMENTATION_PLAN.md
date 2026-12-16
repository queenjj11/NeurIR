# Phase 3.1 — Retrieval Optimization and Evaluation Hardening: Plan

Starting point: `9d6dcca` on `feature/neurir-2.0-research-intelligence`, with a clean working tree.

## 1. Audit (verified against code and runs, not only the Phase 3 report)

| Claim or area | Verified state |
|---|---|
| Tests | 198 passed and 3 skipped in the base environment (re-run). The skipped 3 are the opt-in real-inference tests. |
| Cross-encoder | `rerank.py`: `ms-marco-MiniLM-L-6-v2` with `max_length=512` tokens. The input is `title + ". " + abstract` cut to 2,000 characters. The model's logits **replace** the RRF order for the top 50 (`pipeline.py`), so no hybrid signal survives inside the reranked head. Sorting is descending by logit, with ties broken by fused rank; this is correct. |
| Fusion | Weighted RRF with k = 60. Sparse and dense get weight 1:1, with a pool of 100 per list. The values were chosen a priori and never tuned. |
| BM25F | k1 = 1.2, b = 0.75, title weight 2.0. Chosen a priori and never tuned. |
| Dense | Exact brute-force cosine over numpy. For 5k × 384 vectors the search costs under 1 ms; query encoding dominates (about 30 ms). |
| Benchmark splits | Only the **dense model** was selected on SciFact train. Fusion, BM25F and rerank settings were never tuned, so the test numbers are a priori but not optimised. NFCorpus has a `dev` split, which goes unused. |
| Benchmark documents | They carry only title and text: no year, authors or identifiers. Structured intents therefore cannot be measured on BEIR (a known gap). |
| **Bug: author intent** | "by X" with a capitalised X is read as an author. 19 SciFact claims are routed `author` because of gene or protein names, e.g. "by Esrrb", "by PPAR ligands", "by ATP-dependent remolding". |
| **Bug: recency** | Bare "new" or "current" sets a 2024–2026 filter, e.g. "new brain metastases" or "current or remote uses". The benchmark disables the filter, but the live API applies it. |
| **Bug: temporal text** | "in 2001" inside a claim is removed from the retrieval text even when no date filter applies. This affects 189 of 1,109 SciFact queries, together with leading-article stripping, and changes what the cross-encoder sees. |
| Duplicates | SciFact has no exact duplicates. NFCorpus has 40 groups (80 docs) with identical title and text but distinct IDs and qrels. The live API already deduplicates by identifier. Benchmark corpora are left as published, because collapsing documents would break qrels. |

## 2. Experimental protocol (Workstream 5)

- **Validation (tuning and selection):** SciFact `train` (809 queries) and NFCorpus `dev` (324 queries). Every model, weight, depth, threshold and gating rule is chosen on these splits. The objective is mean nDCG@10 over the two splits, with ties broken towards the simpler or faster option.
- **Test (final, once):** SciFact `test` (300 queries) and NFCorpus `test` (323 queries). These are only run after every choice is frozen. The Phase 3 test numbers are kept as the "before" column.
- **Signal cache:** a new harness, `eval/benchmark/experiments.py`, computes each query's BM25F and dense rankings and its cross-encoder scores once. The cache lives in git-ignored `eval/data/cache/`. Configurations are then evaluated from the cache, so every variant sees identical candidates.
- **Seeds and environment:** seed 42; models pinned by revision; package versions recorded. Cross-encoder scores for the validation cache may be computed on Apple MPS. CPU/MPS agreement will be measured on a sample and reported. All latency numbers come from CPU runs.
- **Significance:** paired randomisation test (10,000 permutations) on nDCG@10 per query; 95% bootstrap CIs.

## 3. Workstreams

**WS1, cross-encoder diagnosis** (validation only). Each factor is varied separately against hybrid:

- the rerank depth: 10, 20, 30, 50, 100;
- input formatting and truncation: 512-token title + abstract (current), 256 tokens, title only;
- fusion instead of replacement:
  - convex combination of z-normalised CE logits with the normalised hybrid score;
  - RRF of the CE rank and the hybrid rank;
- gating by query category (intent and query length);
- alternative rerankers, only if they run on CPU within a few seconds:
  - `cross-encoder/ms-marco-MiniLM-L-12-v2`, the same family at twice the depth;
  - `ncbi/MedCPT-Cross-Encoder`, trained on PubMed search logs, which matches the biomedical domain of both datasets.

  Both are pinned by revision. The outcome decides whether reranking stays on by default.

**WS2, routing evaluation.** A curated suite, `eval/routing/`, of queries built from **real** SciFact metadata (Semantic Scholar: titles, DOIs, PMIDs, authors, years; Europe PMC MeSH), plus hand-written natural-language and ambiguous queries. Each case records its expected intent, entities and strategy, and how it was produced (template or hand-written). A sample is inspected manually.

Measures:
- intent accuracy;
- entity-extraction P/R/F1;
- routing accuracy;
- per-category retrieval success, with the ground truth taken from metadata (the paper with that DOI, the papers by that author);
- latency by strategy.

This suite is **not** a relevance benchmark, and its labels are kept separate from BEIR qrels. The author and recency bugs are fixed only with this evidence, and their effect on the validation splits is reported.

**WS3, retrieval optimisation** (validation only, one factor at a time, with hybrid k = 60 and 1:1 weights as the control):
- the RRF k;
- sparse:dense weights;
- pool depth;
- normalised-score fusion (min-max and z-score CombSUM) vs RRF;
- BM25F title weight, k1 and b;
- query-dependent weights by intent, kept only if validation supports them.

**WS4, ANN.** An optional FAISS HNSW index behind the existing `DenseIndex` interface. Requirements:
- an explicit id↔vector mapping;
- save and load with a manifest (model ID, revision, dimension, document IDs hash) so a stale index is detected and rebuilt;
- add and remove by ID;
- exact search as the fallback.

Compared with exact search: Recall@K overlap, nDCG@10, latency, build time and memory. Measured on the real corpora, with a scaling sweep for latency. The default stays exact unless the ANN loss is negligible and the gain is real.

**WS6, frontend.** A compact run summary: strategy, whether reranking ran and why, whether the graph was used, latency, fallbacks. Technical detail stays collapsed. Classic hybrid stays available.

**WS7, tests and docs.** Tests for:
- rerank ordering and fusion;
- routing categories and identifier queries;
- exact vs ANN agreement;
- index persistence and rebuild;
- fallbacks;
- benchmark reproducibility (same config → identical run);
- API compatibility;
- frontend helpers.

Real-model tests stay opt-in and are reported separately. Deliverables: `PHASE_3_1_COMPLETION.md`, `IMPLEMENTATION_STATUS.md` and `eval/README.md`.

## 4. What will not change without evidence

- No component goes into the default pipeline unless it beats the hybrid control on validation and holds on test.
- No test-split number influences any choice.
- Negative results are reported as they are.
