# Phase 3.2: adaptive fusion and the NFCorpus gap (validation only)

validation only (SciFact train, NFCorpus dev); no reranking; exact dense search; temporal filter off. p = paired randomisation test on nDCG@10 (2,000 permutations, seed 42).

## scifact/train

809 queries, median 12 tokens; understanding rewrote 789, expansion added terms to 175.

| System | nDCG@10 | R@10 | P@10 | MRR@10 | R@100 | Δ vs hybrid (p) | Δ vs adaptive (p) | ms/query |
|---|---|---|---|---|---|---|---|---|
| hybrid | 0.7505 | 0.8641 | 0.0974 | 0.7199 | 0.9683 | — | +0.0014 (0.603) | 125.6 |
| hybrid_combsum | 0.7693 | 0.8824 | 0.0998 | 0.7381 | 0.9683 | +0.0189 (0.001) | +0.0203 (0.001) | 132.8 |
| adaptive | 0.7490 | 0.8587 | 0.0967 | 0.7196 | 0.9670 | -0.0014 (0.603) | — | 227.3 |
| adaptive_combsum | 0.7709 | 0.8824 | 0.0998 | 0.7401 | 0.9670 | +0.0205 (0.001) | +0.0219 (0.001) | 205.5 |
| adaptive_graph | 0.7488 | 0.8618 | 0.0970 | 0.7184 | 0.9670 | -0.0017 (0.593) | -0.0002 (0.859) | 256.2 |
| adaptive_combsum_graph | 0.7718 | 0.8836 | 0.1000 | 0.7407 | 0.9670 | +0.0213 (0.001) | +0.0227 (0.001) | 368.8 |
| ablate: expansion off | 0.7502 | 0.8599 | 0.0968 | 0.7205 | 0.9683 | -0.0003 (0.910) | +0.0011 (0.335) | 255.7 |
| ablate: query rewrite off | 0.7471 | 0.8612 | 0.0970 | 0.7165 | 0.9670 | -0.0034 (0.004) | -0.0020 (0.389) | 254.5 |
| ablate: weights 1:1 | 0.7488 | 0.8587 | 0.0967 | 0.7193 | 0.9658 | -0.0017 (0.539) | -0.0002 (1.000) | 247.9 |
| ablate: known_item routing off | 0.7488 | 0.8587 | 0.0967 | 0.7193 | 0.9658 | -0.0017 (0.539) | -0.0002 (1.000) | 249.6 |
| ablate: all three off | 0.7489 | 0.8641 | 0.0974 | 0.7180 | 0.9683 | -0.0015 (0.241) | -0.0001 (0.968) | 255.8 |

Breakdown by adaptive's detected intent and chosen strategy (mean nDCG@10):

| Group | n | hybrid | hybrid_combsum | adaptive | adaptive_combsum |
|---|---|---|---|---|---|
| intent:comparative | 8 | 0.7827 | 0.8750 | 0.5538 | 0.7500 |
| intent:exploratory | 798 | 0.7512 | 0.7691 | 0.7518 | 0.7720 |
| intent:known_item | 3 | 0.4769 | 0.5436 | 0.5436 | 0.5436 |
| strategy:comparative | 8 | 0.7827 | 0.8750 | 0.5538 | 0.7500 |
| strategy:hybrid_default | 422 | 0.7482 | 0.7702 | 0.7499 | 0.7693 |
| strategy:hybrid_technical | 373 | 0.7526 | 0.7661 | 0.7519 | 0.7732 |
| strategy:known_item | 3 | 0.4769 | 0.5436 | 0.5436 | 0.5436 |
| strategy:structured | 3 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |

## nfcorpus/dev

324 queries, median 2.0 tokens; understanding rewrote 53, expansion added terms to 23.

| System | nDCG@10 | R@10 | P@10 | MRR@10 | R@100 | Δ vs hybrid (p) | Δ vs adaptive (p) | ms/query |
|---|---|---|---|---|---|---|---|---|
| hybrid | 0.3400 | 0.1550 | 0.2707 | 0.5446 | 0.3193 | — | +0.0002 (0.948) | 213.2 |
| hybrid_combsum | 0.3432 | 0.1579 | 0.2735 | 0.5500 | 0.3203 | +0.0033 (0.287) | +0.0034 (0.383) | 221.1 |
| adaptive | 0.3398 | 0.1524 | 0.2694 | 0.5405 | 0.3114 | -0.0002 (0.948) | — | 216.6 |
| adaptive_combsum | 0.3403 | 0.1552 | 0.2701 | 0.5484 | 0.3192 | +0.0003 (0.936) | +0.0005 (0.911) | 219.2 |
| ablate: expansion off | 0.3391 | 0.1525 | 0.2688 | 0.5401 | 0.3116 | -0.0009 (0.737) | -0.0007 (0.310) | 214.7 |
| ablate: query rewrite off | 0.3421 | 0.1545 | 0.2713 | 0.5418 | 0.3125 | +0.0021 (0.402) | +0.0023 (0.092) | 217.9 |
| ablate: weights 1:1 | 0.3403 | 0.1545 | 0.2716 | 0.5428 | 0.3187 | +0.0003 (0.851) | +0.0005 (0.849) | 216.5 |
| ablate: known_item routing off | 0.3409 | 0.1524 | 0.2707 | 0.5437 | 0.3168 | +0.0009 (0.730) | +0.0011 (0.327) | 178.6 |
| ablate: all three off | 0.3405 | 0.1551 | 0.2710 | 0.5446 | 0.3184 | +0.0005 (0.320) | +0.0007 (0.805) | 60.7 |

Breakdown by adaptive's detected intent and chosen strategy (mean nDCG@10):

| Group | n | hybrid | hybrid_combsum | adaptive | adaptive_combsum |
|---|---|---|---|---|---|
| intent:author | 5 | 0.2539 | 0.2579 | 0.1727 | 0.2319 |
| intent:comparative | 9 | 0.3611 | 0.3666 | 0.3797 | 0.3741 |
| intent:definition | 1 | 0.7261 | 0.8144 | 0.6582 | 0.7101 |
| intent:exploratory | 237 | 0.3426 | 0.3462 | 0.3456 | 0.3470 |
| intent:known_item | 65 | 0.3316 | 0.3299 | 0.3266 | 0.3162 |
| intent:methodology | 7 | 0.3078 | 0.3286 | 0.2872 | 0.3195 |
| strategy:author | 5 | 0.2539 | 0.2579 | 0.1727 | 0.2319 |
| strategy:comparative | 9 | 0.3611 | 0.3666 | 0.3797 | 0.3741 |
| strategy:hybrid_default | 4 | 0.3109 | 0.2937 | 0.3109 | 0.2937 |
| strategy:hybrid_technical | 41 | 0.4257 | 0.4158 | 0.4274 | 0.4156 |
| strategy:known_item | 65 | 0.3316 | 0.3299 | 0.3266 | 0.3162 |
| strategy:semantic | 193 | 0.3276 | 0.3350 | 0.3306 | 0.3353 |
| strategy:structured | 7 | 0.3078 | 0.3286 | 0.2872 | 0.3195 |
