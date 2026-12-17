# BEIR scifact (test): retrieval comparison

300 judged queries, 5183 documents. Generated 2026-12-17T17:42:20 by `eval/benchmark/run_benchmark.py`; numbers below are copied from the JSON beside this file.

| System | nDCG@10 (95% CI) | Recall@10 | Recall@100 | P@10 | MRR@10 | MAP@100 | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| hybrid | 0.7244 (0.682–0.762) | 0.8554 | 0.9650 | 0.0960 | 0.6894 | 0.6822 | 40.01 | 61.03 |
| hybrid_combsum | 0.7435 (0.703–0.780) | 0.8779 | 0.9667 | 0.0987 | 0.7051 | 0.7004 | 39.5 | 62.53 |
| adaptive | 0.7482 (0.708–0.784) | 0.8862 | 0.9700 | 0.0993 | 0.7092 | 0.7035 | 38.21 | 56.93 |
| adaptive_rrf | 0.7313 (0.691–0.770) | 0.8587 | 0.9717 | 0.0963 | 0.6965 | 0.6909 | 36.64 | 66.09 |
| hybrid_rerank_best | 0.7347 (0.694–0.773) | 0.8596 | 0.9650 | 0.0967 | 0.7006 | 0.6949 | 3547.27 | 4394.59 |
| adaptive_kg | 0.7502 (0.710–0.786) | 0.8872 | 0.9700 | 0.0993 | 0.7116 | 0.7055 | 62.7 | 265.39 |
| adaptive_medcpt | 0.7945 (0.759–0.829) | 0.8996 | 0.9700 | 0.1007 | 0.7664 | 0.7600 | 3621.52 | 5564.44 |

## Paired significance (nDCG@10, two-sided randomisation test)

| Comparison | Δ nDCG@10 | p | wins / losses |
|---|---|---|---|
| hybrid_combsum vs hybrid | +0.0192 | 0.0020 | 36 / 22 |
| adaptive vs hybrid | +0.0238 | 0.0009 | 42 / 27 |
| adaptive_rrf vs hybrid | +0.0069 | 0.0950 | 21 / 15 |
| hybrid_rerank_best vs hybrid | +0.0103 | 0.1578 | 32 / 30 |
| adaptive_kg vs hybrid | +0.0258 | 0.0004 | 44 / 27 |
| adaptive_medcpt vs hybrid | +0.0701 | 0.0001 | 72 / 24 |
| hybrid vs hybrid_combsum | -0.0192 | 0.0020 | 22 / 36 |
| adaptive vs hybrid_combsum | +0.0047 | 0.2306 | 17 / 17 |
| adaptive_rrf vs hybrid_combsum | -0.0122 | 0.0542 | 23 / 35 |
| hybrid_rerank_best vs hybrid_combsum | -0.0089 | 0.2176 | 31 / 39 |
| adaptive_kg vs hybrid_combsum | +0.0067 | 0.1072 | 23 / 18 |
| adaptive_medcpt vs hybrid_combsum | +0.0510 | 0.0002 | 62 / 28 |
| hybrid vs adaptive | -0.0238 | 0.0009 | 27 / 42 |
| hybrid_combsum vs adaptive | -0.0047 | 0.2306 | 17 / 17 |
| adaptive_rrf vs adaptive | -0.0169 | 0.0077 | 23 / 35 |
| hybrid_rerank_best vs adaptive | -0.0135 | 0.0673 | 30 / 43 |
| adaptive_kg vs adaptive | +0.0020 | 0.2206 | 6 / 4 |
| adaptive_medcpt vs adaptive | +0.0463 | 0.0002 | 60 / 31 |

## Strategies selected and fallbacks

- **hybrid**: strategies {'fixed:hybrid': 300}; fallbacks none
- **hybrid_combsum**: strategies {'fixed:hybrid': 300}; fallbacks none
- **adaptive**: strategies {'hybrid_technical': 133, 'hybrid_default': 160, 'known_item': 2, 'comparative': 5}; fallbacks none
- **adaptive_rrf**: strategies {'hybrid_technical': 133, 'hybrid_default': 160, 'known_item': 2, 'comparative': 5}; fallbacks none
- **hybrid_rerank_best**: strategies {'fixed:hybrid_rerank': 300}; fallbacks none
- **adaptive_kg**: strategies {'hybrid_technical': 133, 'hybrid_default': 160, 'known_item': 2, 'comparative': 5}; fallbacks none
- **adaptive_medcpt**: strategies {'hybrid_technical': 133, 'hybrid_default': 160, 'known_item': 2, 'comparative': 5}; fallbacks none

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
  "medcpt_rerank": {
   "model": "ncbi/MedCPT-Cross-Encoder",
   "method": "replace",
   "depth": 50,
   "device": "mps"
  },
  "hybrid_combsum": "min-max CombSUM of BM25F and dense top-100, weights 1:1",
  "adaptive_fusion": "CombSUM (min-max) for text strategies, RRF for identifier_lookup/known_item/author (Phase 3.2 default); adaptive_rrf forces RRF everywhere (the Phase 3.1 default)",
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
   "load_ms": 2536.3
  },
  "cross_encoder": null,
  "best_cross_encoder": {
   "available": true,
   "status": "active",
   "model": "cross-encoder/ms-marco-MiniLM-L-12-v2",
   "revision": "7b0235231ca2674cb8ca8f022859a6eba2b1c968",
   "device": "cpu",
   "load_ms": 60.9
  },
  "medcpt_cross_encoder": {
   "available": true,
   "status": "active",
   "model": "ncbi/MedCPT-Cross-Encoder",
   "revision": "71caf65d4927987813984f54c284405a13fcca49",
   "device": "mps",
   "load_ms": 214.8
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
  "git_commit": "5aaf0bbee4329c939bd81dcc5f27ee8fa7b6c843",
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
