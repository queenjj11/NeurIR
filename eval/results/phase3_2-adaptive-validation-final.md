# Phase 3.2: adaptive fusion and the NFCorpus gap (validation only)

'adaptive' is the engine's current default; 'adaptive_combsum' forces CombSUM on every strategy. Since the Phase 3.2 default change, 'adaptive' = CombSUM for text strategies, RRF for identifier_lookup / known_item / author.

validation only (SciFact train, NFCorpus dev); no reranking; exact dense search; temporal filter off. p = paired randomisation test on nDCG@10 (2,000 permutations, seed 42).

## scifact/train

809 queries, median 12 tokens; understanding rewrote 789, expansion added terms to 175.

| System | nDCG@10 | R@10 | P@10 | MRR@10 | R@100 | Δ vs hybrid (p) | Δ vs adaptive (p) | ms/query |
|---|---|---|---|---|---|---|---|---|
| hybrid | 0.7505 | 0.8641 | 0.0974 | 0.7199 | 0.9683 | — | -0.0205 (0.001) | 282.6 |
| hybrid_combsum | 0.7693 | 0.8824 | 0.0998 | 0.7381 | 0.9683 | +0.0189 (0.001) | -0.0016 (0.501) | 286.1 |
| adaptive | 0.7709 | 0.8824 | 0.0998 | 0.7401 | 0.9670 | +0.0205 (0.001) | — | 241.4 |
| adaptive_combsum | 0.7709 | 0.8824 | 0.0998 | 0.7401 | 0.9670 | +0.0205 (0.001) | +0.0000 (1.000) | 256.1 |
| adaptive_graph | 0.7718 | 0.8836 | 0.1000 | 0.7407 | 0.9670 | +0.0213 (0.001) | +0.0009 (0.147) | 328.3 |

Breakdown by adaptive's detected intent and chosen strategy (mean nDCG@10):

| Group | n | hybrid | hybrid_combsum | adaptive | adaptive_combsum |
|---|---|---|---|---|---|
| intent:comparative | 8 | 0.7827 | 0.8750 | 0.7500 | 0.7500 |
| intent:exploratory | 798 | 0.7512 | 0.7691 | 0.7720 | 0.7720 |
| intent:known_item | 3 | 0.4769 | 0.5436 | 0.5436 | 0.5436 |
| strategy:comparative | 8 | 0.7827 | 0.8750 | 0.7500 | 0.7500 |
| strategy:hybrid_default | 422 | 0.7482 | 0.7702 | 0.7693 | 0.7693 |
| strategy:hybrid_technical | 373 | 0.7526 | 0.7661 | 0.7732 | 0.7732 |
| strategy:known_item | 3 | 0.4769 | 0.5436 | 0.5436 | 0.5436 |
| strategy:structured | 3 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |

## nfcorpus/dev

324 queries, median 2.0 tokens; understanding rewrote 53, expansion added terms to 23.

| System | nDCG@10 | R@10 | P@10 | MRR@10 | R@100 | Δ vs hybrid (p) | Δ vs adaptive (p) | ms/query |
|---|---|---|---|---|---|---|---|---|
| hybrid | 0.3400 | 0.1550 | 0.2707 | 0.5446 | 0.3193 | — | -0.0015 (0.685) | 225.7 |
| hybrid_combsum | 0.3432 | 0.1579 | 0.2735 | 0.5500 | 0.3203 | +0.0033 (0.287) | +0.0018 (0.533) | 221.4 |
| adaptive | 0.3415 | 0.1547 | 0.2698 | 0.5506 | 0.3153 | +0.0015 (0.685) | — | 229.3 |
| adaptive_combsum | 0.3403 | 0.1552 | 0.2701 | 0.5484 | 0.3192 | +0.0003 (0.936) | -0.0012 (0.478) | 223.7 |

Breakdown by adaptive's detected intent and chosen strategy (mean nDCG@10):

| Group | n | hybrid | hybrid_combsum | adaptive | adaptive_combsum |
|---|---|---|---|---|---|
| intent:author | 5 | 0.2539 | 0.2579 | 0.1727 | 0.2319 |
| intent:comparative | 9 | 0.3611 | 0.3666 | 0.3741 | 0.3741 |
| intent:definition | 1 | 0.7261 | 0.8144 | 0.7101 | 0.7101 |
| intent:exploratory | 237 | 0.3426 | 0.3462 | 0.3470 | 0.3470 |
| intent:known_item | 65 | 0.3316 | 0.3299 | 0.3266 | 0.3162 |
| intent:methodology | 7 | 0.3078 | 0.3286 | 0.3195 | 0.3195 |
| strategy:author | 5 | 0.2539 | 0.2579 | 0.1727 | 0.2319 |
| strategy:comparative | 9 | 0.3611 | 0.3666 | 0.3741 | 0.3741 |
| strategy:hybrid_default | 4 | 0.3109 | 0.2937 | 0.2937 | 0.2937 |
| strategy:hybrid_technical | 41 | 0.4257 | 0.4158 | 0.4156 | 0.4156 |
| strategy:known_item | 65 | 0.3316 | 0.3299 | 0.3266 | 0.3162 |
| strategy:semantic | 193 | 0.3276 | 0.3350 | 0.3353 | 0.3353 |
| strategy:structured | 7 | 0.3078 | 0.3286 | 0.3195 | 0.3195 |
