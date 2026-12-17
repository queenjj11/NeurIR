# NeurIR retrieval evaluation

This directory provides a reproducible path from a fixed query set and relevance judgments to standard IR metrics. It intentionally ships **no fabricated accuracy score** and no pre-filled relevance labels.

## 1. Create a query set

Copy `queries.template.jsonl` to `queries.jsonl`. Use research questions that represent your target users. Keep this file fixed between experiments.

## 2. Create relevance judgments (qrels)

Copy `qrels.template.tsv` to `qrels.tsv`. For each query, judge the retrieved/candidate papers:
- `0`: not relevant
- `1`: partially relevant
- `2`: highly relevant

Use one row per query/document pair, tab-separated: `qid<TAB>docid<TAB>relevance`. Ideally, have two assessors judge a subset and report agreement. Judge papers without seeing which ranker produced them where possible.

## 3. Run the system and score it

With the backend running:
```bash
pip install httpx
python eval/run_queries.py --queries eval/queries.jsonl --out eval/run.jsonl --limit 40
python eval/score.py --qrels eval/qrels.tsv --run eval/run.jsonl
```

Note: the current live-API backend returns at most 40 results per query, so Recall@100 is bounded by available results until a persistent local index and larger candidate pool are implemented. The script still reports the standard metric name to make this limitation visible; report the actual run depth.

## 4. Required report fields

For every comparison, record query-set version, qrels version, date, source coverage, embedding/ranker configuration, run depth, hardware, and API version. Compare lexical-only and hybrid configurations on the same judgments. Do not compare scores from different qrels or query sets as if they were a controlled experiment.

## 5. Suggested public benchmark

Use [BEIR](https://github.com/beir-cellar/beir) for standardized out-of-domain retrieval evaluation. For a scientific-literature-specific report, complement it with a small manually judged set from the intended domain. Benchmark labels and dataset licenses must be preserved and cited.

## 6. Phase 3 benchmark (BEIR SciFact / NFCorpus)

`eval/benchmark/` runs seven retrieval systems over a full public corpus with the dataset's
own relevance judgments. Nothing is labelled by NeurIR.

```bash
python eval/benchmark/datasets.py download scifact        # sha256-checked, into eval/data/ (git-ignored)
python eval/benchmark/datasets.py download nfcorpus
python eval/benchmark/datasets.py metadata scifact        # real S2 + Europe PMC metadata, only for adaptive_kg
.venv/bin/python eval/benchmark/run_benchmark.py --dataset scifact --split test
.venv/bin/python eval/benchmark/run_benchmark.py --dataset nfcorpus --split test \
    --systems original_lexical,bm25f,dense,hybrid,hybrid_rerank,adaptive
```

- Metrics come from `backend/app/adaptive/evaluation.py`: nDCG@10/100 (trec_eval linear gain), Recall@K,
  P@K, MRR@10, MAP@100. Significance uses a paired randomisation test (10,000 permutations, seed 42),
  and confidence intervals use a 95% bootstrap.
- Summaries go to `eval/results/<dataset>-<split>[-tag].json` and `.md`. Each records model IDs and
  revisions, seeds, depths, the environment and dataset checksums. Run files (`eval/data/runs/`) are not committed.
- The dense model was chosen on the SciFact **train** split (`eval/results/scifact-train-modelsel-*`),
  so the test split was not used for selection.
- Latency is per query on CPU (Apple M3). It excludes one-off corpus encoding, which is reported separately.

## 7. Phase 3.1: validation-only tuning, routing suite, ANN

**Protocol.** Tuning uses only SciFact **train** and NFCorpus **dev**. Choices are frozen in
`results/phase3_1-frozen.json` before each test split is run once.

| Script | Produces |
|---|---|
| `benchmark/experiments.py signals \| ce --variant … \| report` | `results/phase3_1-validation.md`: reranker variants, fusion, pools, BM25F, one factor at a time against the hybrid control |
| `benchmark/kg_diagnosis.py` | `results/phase3_1-kg-diagnosis.md`: which graph component hurts, on SciFact train |
| `benchmark/ann_eval.py` | `results/phase3_1-ann.md`: exact vs HNSW on real vectors, plus a synthetic size sweep |
| `routing/build_suite.py`, `routing/evaluate.py --label X` | `results/routing-X.md`: intent, routing, entity P/R/F1 and per-category retrieval success |
| `benchmark/run_benchmark.py --split test --tag phase3_1` | `results/<ds>-test-phase3_1.md`: the frozen systems on test |

The routing suite has 334 cases generated from real SciFact and Semantic Scholar metadata plus 51 hand-written cases.
Its labels are routing and known-item targets, **not relevance judgments**, and are kept apart from BEIR qrels.

### Old vs new (test, nDCG@10)

| System | SciFact Phase 3 | SciFact 3.1 | NFCorpus Phase 3 | NFCorpus 3.1 |
|---|---|---|---|---|
| BM25F | 0.702 | 0.702 | 0.327 | 0.327 |
| Dense | 0.708 | 0.708 | 0.342 | 0.342 |
| Hybrid (RRF) | 0.724 | 0.724 | 0.363 | 0.363 |
| Hybrid, min-max CombSUM | — | **0.744** | — | 0.365 |
| Hybrid + cross-encoder (L6, replace) | 0.690 | 0.690 | 0.355 | 0.355 |
| Best validated rerank (L12, interp α=0.25) | — | 0.735 | — | **0.366** |
| Adaptive | 0.690 | 0.731 | 0.351 | 0.354 |
| Adaptive + KG | 0.694 | 0.674 (frozen); 0.732 post-hoc, after the validated graph fix | — | — |

See `PHASE_3_1_COMPLETION.md` for significance tests, latency and limitations.

## 8. Phase 3.2: final retrieval validation

Same protocol: select on SciFact **train** and NFCorpus **dev**, freeze in `results/phase3_2-frozen.json`, then run each
test split once (`--tag phase3_2`). Phase 3 and 3.1 result files are kept unchanged.

| Script | Produces |
|---|---|
| `benchmark/experiments.py ce --variant medcpt-512`, `ce-extend`, `agreement`, `cost`, `report --out phase3_2-validation` | `results/phase3_2-validation.md`: MedCPT vs MiniLM on identical candidate pools, on RRF and on CombSUM; CPU cost; CPU/MPS agreement |
| `benchmark/adaptive_validation.py [--only … --tag final]` | `results/phase3_2-adaptive-validation[-final].md`: CombSUM inside adaptive, ablations, per-intent and per-strategy breakdown |
| `benchmark/nfcorpus_recall.py` | `results/phase3_2-nfcorpus-recall.md`: where adaptive loses candidate recall on NFCorpus |
| `benchmark/graph_eval.py` | `results/phase3_2-graph-eval.md`: graph exploration (BEIR co-relevance) separately from ranking |
| `routing/build_independent.py`, `routing/evaluate.py --suite independent` | `results/routing-independent-final.md`: the independent routing suite (never used for tuning) |

**Routing suite sizes.** The independent suite has **458 cases**: 410 generated from SciFact and Semantic Scholar
metadata (`routing/independent_metadata.jsonl`) and 48 hand-written (`routing/independent_hand.jsonl`). Reports
that say "48" refer to the hand-written part only. The development suite has 385 cases: 334 generated and 51
hand-written (`cases_metadata.jsonl`, `cases_hand.jsonl`). Label checks are in `routing/INDEPENDENT_VERIFICATION.md`.

**Three kinds of evaluation, kept apart.**
- *Validation* (SciFact train, NFCorpus dev): used for every choice. Its numbers are optimistic.
- *Test* (SciFact test, NFCorpus test): run once per phase after freezing. These are the numbers to report.
- *Independent routing suite*: query-understanding accuracy on phrasings the rules were not built from. The
  development suite is in-sample.

**Run integrity.** `nfcorpus-test-phase3_2.json` records `git_dirty: true`. When it ran, the tree had untracked files
(the SciFact result files from the first run and a draft report). No tracked file differed from commit `5aaf0bb`,
which both test files record.
| `benchmark/run_benchmark.py --split test --tag phase3_2` | `results/<ds>-test-phase3_2.md`, including `adaptive_rrf` (Phase 3.1 adaptive) and `adaptive_medcpt` |

`--medcpt-device` (default `mps`) applies to MedCPT only. Dense retrieval stays on CPU, as in Phase 3.1.

### Old vs new (test, nDCG@10)

| System | SciFact 3.1 | SciFact 3.2 | NFCorpus 3.1 | NFCorpus 3.2 |
|---|---|---|---|---|
| Hybrid (RRF) | 0.724 | 0.724 | 0.363 | 0.363 |
| Hybrid CombSUM | 0.744 | 0.744 | 0.365 | 0.365 |
| Adaptive | 0.731 | **0.748** | 0.354 | 0.360 |
| Adaptive + MedCPT replace @50 (opt-in) | — | **0.795** | — | 0.364 |

The SciFact gains are significant (adaptive vs hybrid p=0.0009; MedCPT vs adaptive p=0.0002). On NFCorpus no Phase 3.2
system differs significantly from hybrid. The development routing suite is in-sample; report the independent suite
for generalisation. See `PHASE_3_2_COMPLETION.md`.
