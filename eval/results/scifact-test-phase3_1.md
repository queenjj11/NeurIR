# BEIR scifact (test): retrieval comparison

300 judged queries, 5183 documents. Generated 2026-12-17T01:25:43 by `eval/benchmark/run_benchmark.py`; numbers below are copied from the JSON beside this file.

| System | nDCG@10 (95% CI) | Recall@10 | Recall@100 | P@10 | MRR@10 | MAP@100 | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| original_lexical | 0.4867 (0.434–0.536) | 0.5948 | 0.8118 | 0.0660 | 0.4595 | 0.4555 | 349.2 | 562.65 |
| bm25f | 0.7024 (0.659–0.743) | 0.8360 | 0.9282 | 0.0927 | 0.6649 | 0.6598 | 4.37 | 7.79 |
| dense | 0.7077 (0.662–0.748) | 0.8362 | 0.9433 | 0.0943 | 0.6758 | 0.6669 | 37.59 | 58.8 |
| hybrid | 0.7244 (0.682–0.762) | 0.8554 | 0.9650 | 0.0960 | 0.6894 | 0.6822 | 48.79 | 70.16 |
| hybrid_combsum | 0.7435 (0.703–0.780) | 0.8779 | 0.9667 | 0.0987 | 0.7051 | 0.7004 | 44.24 | 59.19 |
| hybrid_rerank | 0.6903 (0.646–0.732) | 0.8239 | 0.9650 | 0.0923 | 0.6562 | 0.6497 | 1505.55 | 1754.37 |
| adaptive | 0.7313 (0.691–0.770) | 0.8587 | 0.9717 | 0.0963 | 0.6965 | 0.6909 | 52.95 | 76.26 |
| hybrid_rerank_best | 0.7347 (0.694–0.773) | 0.8596 | 0.9650 | 0.0967 | 0.7006 | 0.6949 | 2733.77 | 3203.44 |
| adaptive_kg | 0.6742 (0.634–0.712) | 0.8697 | 0.9733 | 0.0973 | 0.6175 | 0.6117 | 95.97 | 278.72 |

## Paired significance (nDCG@10, two-sided randomisation test)

| Comparison | Δ nDCG@10 | p | wins / losses |
|---|---|---|---|
| original_lexical vs bm25f | -0.2158 | 0.0001 | 21 / 127 |
| dense vs bm25f | +0.0053 | 0.7548 | 68 / 58 |
| hybrid vs bm25f | +0.0219 | 0.0593 | 67 / 33 |
| hybrid_combsum vs bm25f | +0.0411 | 0.0006 | 72 / 29 |
| hybrid_rerank vs bm25f | -0.0122 | 0.4130 | 54 / 60 |
| adaptive vs bm25f | +0.0289 | 0.0092 | 73 / 27 |
| hybrid_rerank_best vs bm25f | +0.0322 | 0.0046 | 67 / 29 |
| adaptive_kg vs bm25f | -0.0282 | 0.0800 | 69 / 80 |
| original_lexical vs hybrid | -0.2377 | 0.0001 | 14 / 139 |
| bm25f vs hybrid | -0.0219 | 0.0593 | 33 / 67 |
| dense vs hybrid | -0.0166 | 0.1405 | 39 / 59 |
| hybrid_combsum vs hybrid | +0.0192 | 0.0020 | 36 / 22 |
| hybrid_rerank vs hybrid | -0.0341 | 0.0144 | 42 / 73 |
| adaptive vs hybrid | +0.0069 | 0.0950 | 21 / 15 |
| hybrid_rerank_best vs hybrid | +0.0103 | 0.1578 | 32 / 30 |
| adaptive_kg vs hybrid | -0.0501 | 0.0003 | 51 / 84 |
| original_lexical vs hybrid_rerank | -0.2036 | 0.0001 | 25 / 123 |
| bm25f vs hybrid_rerank | +0.0122 | 0.4130 | 60 / 54 |
| dense vs hybrid_rerank | +0.0175 | 0.2356 | 67 / 49 |
| hybrid vs hybrid_rerank | +0.0341 | 0.0144 | 73 / 42 |
| hybrid_combsum vs hybrid_rerank | +0.0532 | 0.0005 | 76 / 36 |
| adaptive vs hybrid_rerank | +0.0410 | 0.0025 | 74 / 38 |
| hybrid_rerank_best vs hybrid_rerank | +0.0444 | 0.0001 | 71 / 26 |
| adaptive_kg vs hybrid_rerank | -0.0160 | 0.3619 | 78 / 85 |
| original_lexical vs adaptive | -0.2446 | 0.0001 | 13 / 141 |
| bm25f vs adaptive | -0.0289 | 0.0092 | 27 / 73 |
| dense vs adaptive | -0.0236 | 0.0554 | 45 / 60 |
| hybrid vs adaptive | -0.0069 | 0.0950 | 15 / 21 |
| hybrid_combsum vs adaptive | +0.0122 | 0.0542 | 35 / 23 |
| hybrid_rerank vs adaptive | -0.0410 | 0.0025 | 38 / 74 |
| hybrid_rerank_best vs adaptive | +0.0034 | 0.6120 | 33 / 33 |
| adaptive_kg vs adaptive | -0.0571 | 0.0001 | 46 / 86 |

## Strategies selected and fallbacks

- **bm25f**: strategies {'fixed:sparse': 300}; fallbacks none
- **dense**: strategies {'fixed:dense': 300}; fallbacks none
- **hybrid**: strategies {'fixed:hybrid': 300}; fallbacks none
- **hybrid_combsum**: strategies {'fixed:hybrid': 300}; fallbacks none
- **hybrid_rerank**: strategies {'fixed:hybrid_rerank': 300}; fallbacks none
- **adaptive**: strategies {'hybrid_technical': 133, 'hybrid_default': 160, 'known_item': 2, 'comparative': 5}; fallbacks none
- **hybrid_rerank_best**: strategies {'fixed:hybrid_rerank': 300}; fallbacks none
- **adaptive_kg**: strategies {'hybrid_technical': 133, 'hybrid_default': 160, 'known_item': 2, 'comparative': 5}; fallbacks none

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
   "load_ms": 8651.1
  },
  "cross_encoder": {
   "available": true,
   "status": "active",
   "model": "cross-encoder/ms-marco-MiniLM-L-6-v2",
   "revision": "233902d25c440f23af6f7d6e94d2946bac0bee0a",
   "device": "cpu",
   "load_ms": 4071.1
  },
  "best_cross_encoder": {
   "available": true,
   "status": "active",
   "model": "cross-encoder/ms-marco-MiniLM-L-12-v2",
   "revision": "7b0235231ca2674cb8ca8f022859a6eba2b1c968",
   "device": "cpu",
   "load_ms": 4043.8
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
  "git_dirty": false
 },
 "knowledge_graph": {
  "path": "eval/data/scifact/graph.db",
  "stats": {
   "papers": 5183,
   "with_s2_metadata": 4879,
   "with_mesh_or_keywords": 4607,
   "internal_citations": 1070,
   "warnings": 0,
   "edges_by_type": {
    "AUTHORED_BY": 35650,
    "CITES": 1070,
    "STUDIES_CONCEPT": 68843,
    "USES_DATASET": 5,
    "USES_METHODOLOGY": 384
   }
  },
  "documents_mapped": 5183
 },
 "dataset_sha256": "536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165",
 "seed": 42
}
```
