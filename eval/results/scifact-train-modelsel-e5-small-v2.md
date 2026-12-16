# BEIR scifact (train): retrieval comparison

809 judged queries, 5183 documents. Generated 2026-12-16T21:28:22 by `eval/benchmark/run_benchmark.py`; numbers below are copied from the JSON beside this file.

| System | nDCG@10 (95% CI) | Recall@10 | Recall@100 | P@10 | MRR@10 | MAP@100 | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| dense | 0.7032 (0.677–0.731) | 0.8047 | 0.9295 | 0.0913 | 0.6796 | 0.6703 | 32.97 | 48.05 |

## Paired significance (nDCG@10, two-sided randomisation test)

| Comparison | Δ nDCG@10 | p | wins / losses |
|---|---|---|---|

## Strategies selected and fallbacks

- **dense**: strategies {'fixed:dense': 809}; fallbacks none

## Configuration

```json
{
 "settings": {
  "depth": 100,
  "rerank_depth": 50,
  "device": "cpu",
  "rrf_k": 60,
  "field_weights": {
   "title": 2.0,
   "abstract": 1.0,
   "keywords": 1.5,
   "concepts": 1.5,
   "methodologies": 1.5,
   "datasets": 1.5,
   "authors": 0.0
  },
  "analyzer": "neurir-analyzer:v1 (nfkd-fold, lowercase, stopwords, snowball-english)",
  "vocabulary": "neurir-vocabulary:v1",
  "temporal_filter": "disabled (benchmark queries carry no dates)",
  "metric_conventions": "trec_eval: linear gain nDCG, unjudged = non-relevant, queries with ≥1 relevant doc"
 },
 "models": {
  "dense": {
   "available": true,
   "status": "active",
   "provider": "sentence-transformers",
   "model": "intfloat/e5-small-v2",
   "model_id": "st:intfloat/e5-small-v2@ffb93f3bd4047442299a41ebb6fa998a38507c52",
   "dimension": 384,
   "revision": "ffb93f3bd4047442299a41ebb6fa998a38507c52",
   "device": "cpu",
   "load_ms": 15043.2
  },
  "cross_encoder": null
 },
 "environment": {
  "python": "3.12.7",
  "platform": "macOS-26.6.2-arm64-arm-64bit",
  "machine": "arm64",
  "processor": "arm",
  "torch": "2.14.0",
  "transformers": "5.27.1",
  "sentence_transformers": "5.7.0",
  "numpy": "1.26.4",
  "snowballstemmer": null,
  "git_commit": "e850c8bd65c8f7d026351ab50ad4abd3b25c38c6",
  "git_dirty": true
 },
 "knowledge_graph": null,
 "dataset_sha256": "536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165",
 "seed": 42
}
```
