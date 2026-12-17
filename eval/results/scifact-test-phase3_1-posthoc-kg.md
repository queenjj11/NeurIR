# BEIR scifact (test): retrieval comparison — POST-HOC

> **Post-hoc run, not an unbiased estimate.** The main Phase 3.1 test run (`scifact-test-phase3_1.md`) showed adaptive + KG at 0.674. The cause was then diagnosed and the fix (background graph lists off) chosen on SciFact **train** only (`phase3_1-kg-diagnosis.md`), but the question was prompted by a test-set observation. This rerun only confirms the fix does no harm on test; it must not be read as a clean held-out result.

300 judged queries, 5183 documents. Generated 2026-12-17T14:14:11 by `eval/benchmark/run_benchmark.py`; numbers below are copied from the JSON beside this file.

| System | nDCG@10 (95% CI) | Recall@10 | Recall@100 | P@10 | MRR@10 | MAP@100 | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| adaptive | 0.7313 (0.691–0.770) | 0.8587 | 0.9717 | 0.0963 | 0.6965 | 0.6909 | 38.61 | 56.73 |
| adaptive_kg | 0.7318 (0.692–0.770) | 0.8637 | 0.9700 | 0.0970 | 0.6950 | 0.6894 | 47.2 | 248.19 |

## Paired significance (nDCG@10, two-sided randomisation test)

| Comparison | Δ nDCG@10 | p | wins / losses |
|---|---|---|---|
| adaptive_kg vs adaptive | +0.0005 | 0.8417 | 3 / 3 |

## Strategies selected and fallbacks

- **adaptive**: strategies {'hybrid_technical': 133, 'hybrid_default': 160, 'known_item': 2, 'comparative': 5}; fallbacks none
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
   "load_ms": 7573.6
  },
  "cross_encoder": null,
  "best_cross_encoder": null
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
  "git_commit": "181ebe8cb0c9c8077e6565fd88a28a5844fca707",
  "git_dirty": true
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
