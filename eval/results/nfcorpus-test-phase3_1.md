# BEIR nfcorpus (test): retrieval comparison

323 judged queries, 3633 documents. Generated 2026-12-17T01:51:00 by `eval/benchmark/run_benchmark.py`; numbers below are copied from the JSON beside this file.

| System | nDCG@10 (95% CI) | Recall@10 | Recall@100 | P@10 | MRR@10 | MAP@100 | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| original_lexical | 0.2622 (0.229–0.295) | 0.1194 | 0.2259 | 0.1892 | 0.4582 | 0.1122 | 243.05 | 392.97 |
| bm25f | 0.3267 (0.290–0.362) | 0.1509 | 0.2487 | 0.2344 | 0.5379 | 0.1465 | 1.11 | 2.94 |
| dense | 0.3415 (0.306–0.375) | 0.1607 | 0.3095 | 0.2520 | 0.5358 | 0.1567 | 26.7 | 51.43 |
| hybrid | 0.3625 (0.325–0.398) | 0.1717 | 0.3184 | 0.2653 | 0.5750 | 0.1716 | 28.94 | 49.9 |
| hybrid_combsum | 0.3653 (0.327–0.401) | 0.1689 | 0.3152 | 0.2650 | 0.5815 | 0.1736 | 27.97 | 46.58 |
| hybrid_rerank | 0.3552 (0.318–0.391) | 0.1668 | 0.3184 | 0.2492 | 0.5816 | 0.1727 | 1450.43 | 1715.49 |
| adaptive | 0.3544 (0.317–0.390) | 0.1666 | 0.3128 | 0.2588 | 0.5641 | 0.1683 | 36.68 | 52.81 |
| hybrid_rerank_best | 0.3655 (0.329–0.401) | 0.1718 | 0.3184 | 0.2650 | 0.5852 | 0.1732 | 2711.78 | 3048.07 |

## Paired significance (nDCG@10, two-sided randomisation test)

| Comparison | Δ nDCG@10 | p | wins / losses |
|---|---|---|---|
| original_lexical vs bm25f | -0.0645 | 0.0001 | 56 / 135 |
| dense vs bm25f | +0.0148 | 0.1496 | 116 / 96 |
| hybrid vs bm25f | +0.0358 | 0.0001 | 110 / 65 |
| hybrid_combsum vs bm25f | +0.0386 | 0.0001 | 118 / 66 |
| hybrid_rerank vs bm25f | +0.0285 | 0.0002 | 117 / 59 |
| adaptive vs bm25f | +0.0277 | 0.0001 | 115 / 67 |
| hybrid_rerank_best vs bm25f | +0.0388 | 0.0001 | 118 / 59 |
| original_lexical vs hybrid | -0.1003 | 0.0001 | 39 / 167 |
| bm25f vs hybrid | -0.0358 | 0.0001 | 65 / 110 |
| dense vs hybrid | -0.0211 | 0.0010 | 75 / 123 |
| hybrid_combsum vs hybrid | +0.0027 | 0.4256 | 91 / 61 |
| hybrid_rerank vs hybrid | -0.0073 | 0.2991 | 97 / 93 |
| adaptive vs hybrid | -0.0081 | 0.0021 | 50 / 74 |
| hybrid_rerank_best vs hybrid | +0.0030 | 0.3520 | 88 / 71 |
| original_lexical vs hybrid_rerank | -0.0930 | 0.0001 | 43 / 162 |
| bm25f vs hybrid_rerank | -0.0285 | 0.0002 | 59 / 117 |
| dense vs hybrid_rerank | -0.0138 | 0.1027 | 99 / 113 |
| hybrid vs hybrid_rerank | +0.0073 | 0.2991 | 93 / 97 |
| hybrid_combsum vs hybrid_rerank | +0.0100 | 0.1283 | 86 / 99 |
| adaptive vs hybrid_rerank | -0.0008 | 0.9090 | 91 / 96 |
| hybrid_rerank_best vs hybrid_rerank | +0.0103 | 0.0490 | 91 / 83 |
| original_lexical vs adaptive | -0.0923 | 0.0001 | 46 / 160 |
| bm25f vs adaptive | -0.0277 | 0.0001 | 67 / 115 |
| dense vs adaptive | -0.0130 | 0.0363 | 86 / 104 |
| hybrid vs adaptive | +0.0081 | 0.0021 | 74 / 50 |
| hybrid_combsum vs adaptive | +0.0108 | 0.0024 | 95 / 52 |
| hybrid_rerank vs adaptive | +0.0008 | 0.9090 | 96 / 91 |
| hybrid_rerank_best vs adaptive | +0.0111 | 0.0052 | 95 / 66 |

## Strategies selected and fallbacks

- **bm25f**: strategies {'fixed:sparse': 323}; fallbacks none
- **dense**: strategies {'fixed:dense': 323}; fallbacks none
- **hybrid**: strategies {'fixed:hybrid': 323}; fallbacks none
- **hybrid_combsum**: strategies {'fixed:hybrid': 323}; fallbacks none
- **hybrid_rerank**: strategies {'fixed:hybrid_rerank': 323}; fallbacks none
- **adaptive**: strategies {'semantic': 182, 'known_item': 71, 'structured': 3, 'hybrid_technical': 51, 'hybrid_default': 2, 'comparative': 11, 'author': 3}; fallbacks none
- **hybrid_rerank_best**: strategies {'fixed:hybrid_rerank': 323}; fallbacks none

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
  "understanding": "neurir-understanding:v2",
  "dense_index": "exact (NumPy matrix product); HNSW is optional and not used here",
  "adaptive_rerank_default": false,
  "best_rerank": {
   "model": "cross-encoder/ms-marco-MiniLM-L-12-v2",
   "method": "interp",
   "alpha": 0.25,
   "depth": 50
  },
  "hybrid_combsum": "min-max CombSUM of BM25F and dense top-100, weights 1:1",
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
   "load_ms": 7291.6
  },
  "cross_encoder": {
   "available": true,
   "status": "active",
   "model": "cross-encoder/ms-marco-MiniLM-L-6-v2",
   "revision": "233902d25c440f23af6f7d6e94d2946bac0bee0a",
   "device": "cpu",
   "load_ms": 13117.3
  },
  "best_cross_encoder": {
   "available": true,
   "status": "active",
   "model": "cross-encoder/ms-marco-MiniLM-L-12-v2",
   "revision": "7b0235231ca2674cb8ca8f022859a6eba2b1c968",
   "device": "cpu",
   "load_ms": 5785.6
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
  "snowballstemmer": "2.2.0",
  "git_commit": "1dc7b26f243ea6f0e6e198cb040bfaf59e0badd2",
  "git_dirty": true
 },
 "knowledge_graph": null,
 "dataset_sha256": "efe5be03f8c5b86a5870102d0599d227c8c6e2484328e68c6522560385671b0b",
 "seed": 42
}
```
