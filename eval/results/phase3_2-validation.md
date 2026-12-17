# Validation experiments (scifact/train, nfcorpus/dev)

Validation splits only; test splits were not read. Queries: {'scifact': 809, 'nfcorpus': 324}. Control = hybrid BM25F + bge-small, RRF k=60, weights 1:1, pool 100. p = paired randomisation test vs control (2,000 permutations, seed 42). Generated 2026-12-17T16:59:15 by `eval/benchmark/experiments.py`.

## Cross-encoder configurations

| Config | scifact nDCG@10 (Δ, p) | nfcorpus nDCG@10 (Δ, p) | mean nDCG@10 |
|---|---|---|---|
| control | 0.7515 | 0.3397 | 0.5456 |
| replace minilm6-512 @50 | 0.7137 (-0.0378, 0.000) | 0.3323 (-0.0074, 0.225) | 0.5230 |
| replace minilm6-512 @20 | 0.7221 (-0.0294, 0.000) | 0.3354 (-0.0043, 0.392) | 0.5287 |
| replace minilm6-256 @50 | 0.7000 (-0.0515, 0.000) | 0.3321 (-0.0076, 0.222) | 0.5161 |
| replace minilm6-256 @20 | 0.7062 (-0.0453, 0.000) | 0.3327 (-0.0070, 0.199) | 0.5194 |
| replace minilm6-title @50 | 0.5627 (-0.1888, 0.000) | 0.2953 (-0.0444, 0.000) | 0.4290 |
| replace minilm6-title @20 | 0.5920 (-0.1595, 0.000) | 0.3017 (-0.0380, 0.000) | 0.4468 |
| replace minilm12-512 @50 | 0.7156 (-0.0359, 0.000) | 0.3203 (-0.0194, 0.004) | 0.5180 |
| replace minilm12-512 @20 | 0.7232 (-0.0283, 0.000) | 0.3267 (-0.0130, 0.014) | 0.5250 |
| replace medcpt-512 @50 | 0.8001 (+0.0486, 0.000) | 0.3477 (+0.0080, 0.229) | 0.5739 |
| replace medcpt-512 @20 | 0.7933 (+0.0418, 0.000) | 0.3459 (+0.0062, 0.231) | 0.5696 |
| replace minilm6-512 @10 | 0.7296 (-0.0219, 0.001) | 0.3393 (-0.0004, 0.883) | 0.5344 |
| replace minilm6-512 @30 | 0.7169 (-0.0346, 0.000) | 0.3318 (-0.0079, 0.126) | 0.5243 |
| replace minilm6-512 @100 | 0.7111 (-0.0404, 0.000) | 0.3314 (-0.0083, 0.189) | 0.5212 |
| interp minilm6-512 a=0.25 @50 | 0.7567 (+0.0052, 0.204) | 0.3410 (+0.0013, 0.559) | 0.5489 |
| interp minilm6-512 a=0.5 @50 | 0.7490 (-0.0025, 0.629) | 0.3441 (+0.0044, 0.206) | 0.5465 |
| interp minilm6-512 a=0.75 @50 | 0.7408 (-0.0107, 0.103) | 0.3426 (+0.0029, 0.561) | 0.5417 |
| rank-rrf minilm6-512 @50 | 0.7422 (-0.0093, 0.038) | 0.3397 (+0.0000, 0.989) | 0.5410 |
| interp minilm6-256 a=0.25 @50 | 0.7504 (-0.0011, 0.827) | 0.3406 (+0.0009, 0.732) | 0.5455 |
| interp minilm6-256 a=0.5 @50 | 0.7424 (-0.0091, 0.122) | 0.3428 (+0.0031, 0.430) | 0.5426 |
| interp minilm6-256 a=0.75 @50 | 0.7245 (-0.0270, 0.001) | 0.3387 (-0.0010, 0.830) | 0.5316 |
| rank-rrf minilm6-256 @50 | 0.7388 (-0.0127, 0.009) | 0.3362 (-0.0035, 0.319) | 0.5375 |
| interp minilm6-title a=0.25 @50 | 0.7116 (-0.0399, 0.000) | 0.3409 (+0.0012, 0.768) | 0.5262 |
| interp minilm6-title a=0.5 @50 | 0.6627 (-0.0888, 0.000) | 0.3319 (-0.0078, 0.138) | 0.4973 |
| interp minilm6-title a=0.75 @50 | 0.6117 (-0.1398, 0.000) | 0.3179 (-0.0218, 0.004) | 0.4648 |
| rank-rrf minilm6-title @50 | 0.6568 (-0.0947, 0.000) | 0.3148 (-0.0249, 0.000) | 0.4858 |
| interp minilm12-512 a=0.25 @50 | 0.7575 (+0.0060, 0.156) | 0.3427 (+0.0030, 0.192) | 0.5501 |
| interp minilm12-512 a=0.5 @50 | 0.7473 (-0.0042, 0.430) | 0.3420 (+0.0023, 0.540) | 0.5446 |
| interp minilm12-512 a=0.75 @50 | 0.7375 (-0.0140, 0.027) | 0.3334 (-0.0063, 0.207) | 0.5354 |
| rank-rrf minilm12-512 @50 | 0.7470 (-0.0045, 0.310) | 0.3412 (+0.0015, 0.694) | 0.5441 |
| interp medcpt-512 a=0.25 @50 | 0.7868 (+0.0353, 0.000) | 0.3451 (+0.0054, 0.025) | 0.5660 |
| interp medcpt-512 a=0.5 @50 | 0.7919 (+0.0404, 0.000) | 0.3505 (+0.0108, 0.002) | 0.5712 |
| interp medcpt-512 a=0.75 @50 | 0.7941 (+0.0426, 0.000) | 0.3492 (+0.0095, 0.032) | 0.5716 |
| rank-rrf medcpt-512 @50 | 0.7794 (+0.0279, 0.000) | 0.3527 (+0.0130, 0.000) | 0.5660 |

## Cross-encoder on min-max CombSUM (Phase 3.2)

| Config | scifact nDCG@10 (Δ, p) | nfcorpus nDCG@10 (Δ, p) | mean nDCG@10 |
|---|---|---|---|
| control | 0.7515 | 0.3397 | 0.5456 |
| minmax CombSUM | 0.7693 (+0.0178, 0.000) | 0.3432 (+0.0035, 0.258) | 0.5563 |
| CombSUM + replace minilm6-512 @50 | 0.7156 (-0.0359, 0.000) | 0.3322 (-0.0075, 0.232) | 0.5239 |
| CombSUM + interp minilm6-512 a=0.25 @50 | 0.7721 (+0.0206, 0.000) | 0.3474 (+0.0077, 0.019) | 0.5597 |
| CombSUM + interp minilm6-512 a=0.5 @50 | 0.7690 (+0.0175, 0.001) | 0.3457 (+0.0060, 0.141) | 0.5574 |
| CombSUM + interp minilm6-512 a=0.75 @50 | 0.7497 (-0.0018, 0.743) | 0.3436 (+0.0039, 0.455) | 0.5467 |
| CombSUM + rank-rrf minilm6-512 @50 | 0.7528 (+0.0013, 0.804) | 0.3461 (+0.0064, 0.142) | 0.5494 |
| CombSUM + replace minilm12-512 @50 | 0.7152 (-0.0363, 0.000) | 0.3198 (-0.0199, 0.004) | 0.5175 |
| CombSUM + interp minilm12-512 a=0.25 @50 | 0.7702 (+0.0187, 0.000) | 0.3465 (+0.0068, 0.041) | 0.5584 |
| CombSUM + interp minilm12-512 a=0.5 @50 | 0.7694 (+0.0179, 0.001) | 0.3438 (+0.0041, 0.324) | 0.5566 |
| CombSUM + interp minilm12-512 a=0.75 @50 | 0.7531 (+0.0016, 0.775) | 0.3360 (-0.0037, 0.436) | 0.5445 |
| CombSUM + rank-rrf minilm12-512 @50 | 0.7582 (+0.0067, 0.213) | 0.3435 (+0.0038, 0.414) | 0.5509 |
| CombSUM + replace medcpt-512 @50 | 0.8024 (+0.0509, 0.000) | 0.3470 (+0.0073, 0.297) | 0.5747 |
| CombSUM + interp medcpt-512 a=0.25 @50 | 0.7881 (+0.0366, 0.000) | 0.3478 (+0.0081, 0.035) | 0.5679 |
| CombSUM + interp medcpt-512 a=0.5 @50 | 0.7985 (+0.0470, 0.000) | 0.3482 (+0.0085, 0.053) | 0.5734 |
| CombSUM + interp medcpt-512 a=0.75 @50 | 0.7987 (+0.0472, 0.000) | 0.3484 (+0.0087, 0.076) | 0.5736 |
| CombSUM + rank-rrf medcpt-512 @50 | 0.7898 (+0.0383, 0.000) | 0.3529 (+0.0132, 0.003) | 0.5714 |

## Fusion, pool and normalisation

| Config | scifact nDCG@10 (Δ, p) | nfcorpus nDCG@10 (Δ, p) | mean nDCG@10 |
|---|---|---|---|
| control | 0.7515 | 0.3397 | 0.5456 |
| rrf k=10 | 0.7578 (+0.0063, 0.007) | 0.3423 (+0.0026, 0.209) | 0.5501 |
| rrf k=20 | 0.7577 (+0.0062, 0.000) | 0.3415 (+0.0018, 0.105) | 0.5496 |
| rrf k=40 | 0.7522 (+0.0007, 0.255) | 0.3402 (+0.0005, 0.335) | 0.5462 |
| rrf k=100 | 0.7506 (-0.0009, 0.142) | 0.3385 (-0.0012, 0.082) | 0.5446 |
| weights sparse=0.5 dense=1 | 0.7596 (+0.0081, 0.051) | 0.3409 (+0.0012, 0.629) | 0.5503 |
| weights sparse=0.75 dense=1 | 0.7521 (+0.0006, 0.865) | 0.3397 (+0.0000, 0.978) | 0.5459 |
| weights sparse=1 dense=0.75 | 0.7484 (-0.0031, 0.058) | 0.3379 (-0.0018, 0.226) | 0.5432 |
| weights sparse=1 dense=0.5 | 0.7438 (-0.0077, 0.006) | 0.3389 (-0.0008, 0.735) | 0.5413 |
| weights sparse=1 dense=1.5 | 0.7538 (+0.0023, 0.501) | 0.3418 (+0.0021, 0.288) | 0.5478 |
| weights sparse=1.5 dense=1 | 0.7471 (-0.0044, 0.019) | 0.3380 (-0.0017, 0.281) | 0.5425 |
| pool depth=20 | 0.7536 (+0.0021, 0.415) | 0.3358 (-0.0039, 0.200) | 0.5447 |
| pool depth=50 | 0.7521 (+0.0006, 0.697) | 0.3389 (-0.0008, 0.443) | 0.5455 |
| pool depth=200 | 0.7520 (+0.0005, 0.257) | 0.3383 (-0.0014, 0.007) | 0.5452 |
| pool depth=1000 | 0.7520 (+0.0005, 0.257) | 0.3386 (-0.0011, 0.151) | 0.5453 |
| minmax CombSUM | 0.7693 (+0.0178, 0.000) | 0.3432 (+0.0035, 0.258) | 0.5563 |
| zscore CombSUM | 0.7686 (+0.0171, 0.001) | 0.3403 (+0.0006, 0.865) | 0.5544 |

## Phase 3 reranker (MiniLM-L6, @50, replace): mean nDCG@10 change by detected intent

- **scifact**: comparative n=8 Δ=+0.0000; exploratory n=798 Δ=-0.0383; known_item n=3 Δ=+0.0000
- **nfcorpus**: author n=5 Δ=-0.0156; comparative n=9 Δ=+0.0224; definition n=1 Δ=+0.0638; exploratory n=237 Δ=-0.0081; known_item n=65 Δ=-0.0098; methodology n=7 Δ=-0.0051

## BM25F parameters

| Variant | scifact BM25F / hybrid | nfcorpus BM25F / hybrid | mean hybrid |
|---|---|---|---|
| default (title 2, k1 1.2, b 0.75) | 0.6988 / 0.7515 | 0.2929 / 0.3397 | 0.5456 |
| title 1 | 0.6970 / 0.7506 | 0.2921 / 0.3398 | 0.5452 |
| title 3 | 0.7000 / 0.7534 | 0.2919 / 0.3409 | 0.5472 |
| k1 0.9 | 0.6974 / 0.7494 | 0.2908 / 0.3381 | 0.5437 |
| k1 1.5 | 0.6991 / 0.7536 | 0.2922 / 0.3382 | 0.5459 |
| b 0.5 | 0.6976 / 0.7492 | 0.2929 / 0.3388 | 0.5440 |
| b 0.9 | 0.6974 / 0.7517 | 0.2926 / 0.3407 | 0.5462 |

## Cross-encoder variants

```json
{
 "minilm6-512": {
  "model": "cross-encoder/ms-marco-MiniLM-L-6-v2",
  "revision": "233902d25c440f23af6f7d6e94d2946bac0bee0a",
  "max_length": 512,
  "format": "title_abstract",
  "device": "mps",
  "pairs": 80900,
  "seconds": 797.3,
  "pool": 100
 },
 "minilm6-256": {
  "model": "cross-encoder/ms-marco-MiniLM-L-6-v2",
  "revision": "233902d25c440f23af6f7d6e94d2946bac0bee0a",
  "max_length": 256,
  "format": "title_abstract",
  "device": "mps",
  "pairs": 40450,
  "seconds": 244.6,
  "pool": 50
 },
 "minilm6-title": {
  "model": "cross-encoder/ms-marco-MiniLM-L-6-v2",
  "revision": "233902d25c440f23af6f7d6e94d2946bac0bee0a",
  "max_length": 512,
  "format": "title",
  "device": "mps",
  "pairs": 40450,
  "seconds": 56.2,
  "pool": 50
 },
 "minilm12-512": {
  "model": "cross-encoder/ms-marco-MiniLM-L-12-v2",
  "revision": "7b0235231ca2674cb8ca8f022859a6eba2b1c968",
  "max_length": 512,
  "format": "title_abstract",
  "device": "mps",
  "pairs": 40450,
  "seconds": 851.1,
  "pool": 50
 },
 "medcpt-512": {
  "model": "ncbi/MedCPT-Cross-Encoder",
  "revision": "71caf65d4927987813984f54c284405a13fcca49",
  "max_length": 512,
  "format": "title_abstract",
  "device": "mps",
  "pairs": 40450,
  "seconds": 2805.8,
  "pool": 50
 }
}
```

## Cross-encoder cost (CPU)

| Variant | Model | Load s | Peak RSS MB | Rerank 50 p50 ms | p95 ms |
|---|---|---|---|---|---|
| medcpt-512 | ncbi/MedCPT-Cross-Encoder | 2.36 | 3038.3 | 19555.9 | 24262.6 |
| minilm12-512 | cross-encoder/ms-marco-MiniLM-L-12-v2 | 2.29 | 1706.6 | 2636.0 | 2967.4 |
| minilm6-512 | cross-encoder/ms-marco-MiniLM-L-6-v2 | 2.85 | 1919.6 | 4246.4 | 4703.3 |

## CPU vs accelerator score agreement

| Variant | Pairs | Max abs diff | Identical top-10 order |
|---|---|---|---|
| medcpt-512 | 200 | 2.37e-05 | 20/20 |
| minilm6-512 | 200 | 8.58e-06 | 20/20 |
