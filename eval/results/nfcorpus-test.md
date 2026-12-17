# BEIR nfcorpus (test): retrieval comparison

323 judged queries, 3633 documents. Generated 2026-12-16T21:45:53 by `eval/benchmark/run_benchmark.py`; numbers below are copied from the JSON beside this file.

| System | nDCG@10 (95% CI) | Recall@10 | Recall@100 | P@10 | MRR@10 | MAP@100 | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| original_lexical | 0.2622 (0.229–0.295) | 0.1194 | 0.2259 | 0.1892 | 0.4582 | 0.1122 | 247.56 | 366.05 |
| bm25f | 0.3267 (0.290–0.362) | 0.1509 | 0.2487 | 0.2344 | 0.5379 | 0.1465 | 1.14 | 3.11 |
| dense | 0.3415 (0.306–0.375) | 0.1607 | 0.3095 | 0.2520 | 0.5358 | 0.1567 | 33.45 | 40.93 |
| hybrid | 0.3625 (0.325–0.398) | 0.1717 | 0.3184 | 0.2653 | 0.5750 | 0.1716 | 30.93 | 41.46 |
| hybrid_rerank | 0.3552 (0.318–0.391) | 0.1668 | 0.3184 | 0.2492 | 0.5816 | 0.1727 | 1298.49 | 1481.13 |
| adaptive | 0.3513 (0.314–0.387) | 0.1626 | 0.3128 | 0.2492 | 0.5747 | 0.1677 | 1327.01 | 1596.34 |

## Paired significance (nDCG@10, two-sided randomisation test)

| Comparison | Δ nDCG@10 | p | wins / losses |
|---|---|---|---|
| original_lexical vs bm25f | -0.0645 | 0.0001 | 56 / 135 |
| dense vs bm25f | +0.0148 | 0.1496 | 116 / 96 |
| hybrid vs bm25f | +0.0358 | 0.0001 | 110 / 65 |
| hybrid_rerank vs bm25f | +0.0285 | 0.0002 | 117 / 59 |
| adaptive vs bm25f | +0.0246 | 0.0018 | 120 / 63 |
| original_lexical vs hybrid_rerank | -0.0930 | 0.0001 | 43 / 162 |
| bm25f vs hybrid_rerank | -0.0285 | 0.0002 | 59 / 117 |
| dense vs hybrid_rerank | -0.0138 | 0.1027 | 99 / 113 |
| hybrid vs hybrid_rerank | +0.0073 | 0.2991 | 93 / 97 |
| adaptive vs hybrid_rerank | -0.0039 | 0.2757 | 59 / 48 |
| original_lexical vs adaptive | -0.0891 | 0.0001 | 45 / 157 |
| bm25f vs adaptive | -0.0246 | 0.0018 | 63 / 120 |
| dense vs adaptive | -0.0098 | 0.2116 | 90 / 113 |
| hybrid vs adaptive | +0.0112 | 0.0875 | 98 / 85 |
| hybrid_rerank vs adaptive | +0.0039 | 0.2757 | 48 / 59 |

## Strategies selected and fallbacks

- **bm25f**: strategies {'fixed:sparse': 323}; fallbacks none
- **dense**: strategies {'fixed:dense': 323}; fallbacks none
- **hybrid**: strategies {'fixed:hybrid': 323}; fallbacks none
- **hybrid_rerank**: strategies {'fixed:hybrid_rerank': 323}; fallbacks none
- **adaptive**: strategies {'semantic': 182, 'known_item': 71, 'structured': 3, 'hybrid_technical': 51, 'hybrid_default': 2, 'comparative': 11, 'author': 3}; fallbacks none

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
   "model": "BAAI/bge-small-en-v1.5",
   "model_id": "st:BAAI/bge-small-en-v1.5@5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
   "dimension": 384,
   "revision": "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
   "device": "cpu",
   "load_ms": 6594.6
  },
  "cross_encoder": {
   "available": true,
   "status": "active",
   "model": "cross-encoder/ms-marco-MiniLM-L-6-v2",
   "revision": "233902d25c440f23af6f7d6e94d2946bac0bee0a",
   "device": "cpu",
   "load_ms": 4195.5
  }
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
 "dataset_sha256": "efe5be03f8c5b86a5870102d0599d227c8c6e2484328e68c6522560385671b0b",
 "seed": 42
}
```
