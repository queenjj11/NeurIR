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
