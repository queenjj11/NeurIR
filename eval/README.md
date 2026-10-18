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
