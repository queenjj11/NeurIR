# Knowledge-graph signals without reranking (SciFact train, validation only)

809 queries. p = paired randomisation test vs adaptive without the graph (2,000 permutations, seed 42).

| Variant | nDCG@10 | Δ vs no graph (p) | MRR@10 | R@10 | graph ran | graph doc at rank 1 | graph expansion |
|---|---|---|---|---|---|---|---|
| adaptive (no graph) | 0.7490 | +0.0000 (1.000) | 0.7196 | 0.8587 | 0 | 0 | 0 |
| adaptive + graph (as shipped) | 0.6875 | -0.0616 (0.001) | 0.6367 | 0.8648 | 806 | 627 | 192 |
| graph, background list weight 0 | 0.7488 | -0.0002 (0.859) | 0.7184 | 0.8618 | 806 | 3 | 192 |
| graph lists off (graph expansion only) | 0.7489 | -0.0001 (0.923) | 0.7184 | 0.8618 | 806 | 0 | 192 |
| graph lists on, graph-concept expansion off | 0.6857 | -0.0634 (0.001) | 0.6345 | 0.8642 | 806 | 625 | 0 |
| graph, background weight 0.1 | 0.7234 | -0.0257 (0.001) | 0.6842 | 0.8641 | 806 | 550 | 192 |
