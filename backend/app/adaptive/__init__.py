"""Adaptive multi-stage retrieval (Phase 3).

Query understanding → strategy routing → expansion → identifier, sparse (BM25F),
dense (bi-encoder) and knowledge-graph candidate generation → weighted reciprocal
rank fusion → optional cross-encoder reranking, with a full trace of every step.
The original live re-ranker in ``app.retrieval`` is left unchanged.
"""
