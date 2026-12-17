# Phase 3.2: knowledge-graph evaluation (SciFact train only)

Ground truth: BEIR qrels. 77 claims have 2+ relevant papers, giving 306 ordered co-relevant pairs. No new labels were created.

## Coverage

5183 papers; internal citations from 484 papers (to 650); authors on 4862; concepts on 4607; methodology on 303 (13 methodology nodes); dataset on 5 (1 dataset nodes).

## A. Exploration: does a relation surface the other papers relevant to the same claim?

Top 20 neighbours of a relevant seed paper. Recall@20 = fraction of the claim's other relevant papers found.

| Relation | Seeds | Coverage | Hit@20 | Recall@20 | Precision | Mean neighbours | Found that dense kNN misses |
|---|---|---|---|---|---|---|---|
| shared_author | 187 | 0.6578 | 0.2299 | 0.1634 | 0.1119 | 2.4000 | 0 |
| shared_concept | 187 | 0.8770 | 0.4866 | 0.4020 | 0.0377 | 17.5000 | 5 |
| shared_methodology | 187 | 0.1123 | 0.0000 | 0.0000 | 0.0000 | 2.2000 | 0 |
| shared_dataset | 187 | 0.0000 | 0.0000 | 0.0000 | — | 0.0000 | 0 |
| direct_citation | 187 | 0.4011 | 0.1658 | 0.1176 | 0.2209 | 0.9000 | 4 |
| shared_reference | 187 | 0.1390 | 0.0107 | 0.0065 | 0.0208 | 0.5000 | 0 |
| co_cited | 187 | 0.2406 | 0.1230 | 0.1046 | 0.1711 | 1.0000 | 0 |
| related_papers (combined API) | 187 | 0.9198 | 0.5668 | 0.4902 | 0.0445 | 18.0000 | 5 |
| dense kNN (bge-small) | 187 | 1.0000 | 0.9305 | 0.9118 | 0.0746 | 20.0000 | — |
| chance (20 random papers) | 187 | — | — | 0.0039 | — | — | — |

## B. Ranking: adaptive with vs without the graph (nDCG@10)

Background graph lists are off, so the graph only acts through targeted modes. p = paired randomisation test (2,000).

| Query group | n | no graph | graph | Δ | p | queries whose score changed |
|---|---|---|---|---|---|---|
| all | 809 | 0.7490 | 0.7488 | -0.0002 | 0.8586 | 16 |
| targeted_modes | 3 | 1.0000 | 0.9591 | -0.0409 | 1.0 | 1 |
| graph_modes=entity_anchor | 3 | 1.0000 | 0.9591 | -0.0409 | 1.0 | 1 |
| graph_modes=none | 806 | 0.7481 | 0.7480 | -0.0001 | 0.9295 | 15 |
