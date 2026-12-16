# BEIR scifact (test): retrieval comparison

300 judged queries, 5183 documents. Generated 2026-12-16T22:10:14 by `eval/benchmark/run_benchmark.py`; numbers below are copied from the JSON beside this file.

| System | nDCG@10 (95% CI) | Recall@10 | Recall@100 | P@10 | MRR@10 | MAP@100 | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| original_lexical | 0.4867 (0.434–0.536) | 0.5948 | 0.8118 | 0.0660 | 0.4595 | 0.4555 | 345.47 | 520.03 |
| bm25f | 0.7024 (0.659–0.743) | 0.8360 | 0.9282 | 0.0927 | 0.6649 | 0.6598 | 4.29 | 7.9 |
| dense | 0.7077 (0.662–0.748) | 0.8362 | 0.9433 | 0.0943 | 0.6758 | 0.6669 | 37.38 | 46.62 |
| hybrid | 0.7244 (0.682–0.762) | 0.8554 | 0.9650 | 0.0960 | 0.6894 | 0.6822 | 37.25 | 52.17 |
| hybrid_rerank | 0.6903 (0.646–0.732) | 0.8239 | 0.9650 | 0.0923 | 0.6562 | 0.6497 | 1329.98 | 1591.66 |
| adaptive | 0.6902 (0.648–0.732) | 0.8239 | 0.9717 | 0.0923 | 0.6573 | 0.6493 | 1388.23 | 1656.45 |
| adaptive_kg | 0.6936 (0.651–0.735) | 0.8339 | 0.9733 | 0.0933 | 0.6586 | 0.6502 | 1472.28 | 1773.8 |

## Paired significance (nDCG@10, two-sided randomisation test)

| Comparison | Δ nDCG@10 | p | wins / losses |
|---|---|---|---|
| original_lexical vs bm25f | -0.2158 | 0.0001 | 21 / 127 |
| dense vs bm25f | +0.0053 | 0.7548 | 68 / 58 |
| hybrid vs bm25f | +0.0219 | 0.0593 | 67 / 33 |
| hybrid_rerank vs bm25f | -0.0122 | 0.4130 | 54 / 60 |
| adaptive vs bm25f | -0.0122 | 0.4109 | 52 / 58 |
| adaptive_kg vs bm25f | -0.0089 | 0.5448 | 53 / 57 |
| original_lexical vs hybrid_rerank | -0.2036 | 0.0001 | 25 / 123 |
| bm25f vs hybrid_rerank | +0.0122 | 0.4130 | 60 / 54 |
| dense vs hybrid_rerank | +0.0175 | 0.2356 | 67 / 49 |
| hybrid vs hybrid_rerank | +0.0341 | 0.0144 | 73 / 42 |
| adaptive vs hybrid_rerank | -0.0001 | 0.9893 | 18 / 16 |
| adaptive_kg vs hybrid_rerank | +0.0033 | 0.5140 | 20 / 12 |
| original_lexical vs adaptive | -0.2035 | 0.0001 | 26 / 124 |
| bm25f vs adaptive | +0.0122 | 0.4109 | 58 / 52 |
| dense vs adaptive | +0.0175 | 0.2419 | 66 / 51 |
| hybrid vs adaptive | +0.0342 | 0.0167 | 71 / 45 |
| hybrid_rerank vs adaptive | +0.0001 | 0.9893 | 16 / 18 |
| adaptive_kg vs adaptive | +0.0034 | 0.0400 | 7 / 1 |

## Strategies selected and fallbacks

- **bm25f**: strategies {'fixed:sparse': 300}; fallbacks none
- **dense**: strategies {'fixed:dense': 300}; fallbacks none
- **hybrid**: strategies {'fixed:hybrid': 300}; fallbacks none
- **hybrid_rerank**: strategies {'fixed:hybrid_rerank': 300}; fallbacks none
- **adaptive**: strategies {'hybrid_technical': 126, 'hybrid_default': 157, 'author': 10, 'known_item': 2, 'comparative': 5}; fallbacks none
- **adaptive_kg**: strategies {'hybrid_technical': 126, 'hybrid_default': 157, 'author': 10, 'known_item': 2, 'comparative': 5}; fallbacks none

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
   "load_ms": 6685.3
  },
  "cross_encoder": {
   "available": true,
   "status": "active",
   "model": "cross-encoder/ms-marco-MiniLM-L-6-v2",
   "revision": "233902d25c440f23af6f7d6e94d2946bac0bee0a",
   "device": "cpu",
   "load_ms": 4371.4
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
