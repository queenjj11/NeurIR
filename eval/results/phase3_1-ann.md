# Exact vs HNSW dense retrieval

hnswlib HNSW (M=32, efConstruction=200, efSearch=max(128,k), seed 42), inner product, 1 search thread; hnswlib 0.8.0; exact search = NumPy matrix product (4 BLAS threads); Apple M3 CPU.
Search step only (query encoding excluded). Validation splits only.

## Real corpora (bge-small-en-v1.5 vectors)

| Corpus | Docs | Overlap@10 | Overlap@100 | nDCG@10 exact / HNSW | R@100 exact / HNSW | p50 ms exact / HNSW | Build s | Memory exact / HNSW |
|---|---|---|---|---|---|---|---|---|
| scifact/train | 5183 | 0.9994 | 0.9889 | 0.7471 / 0.7471 | 0.9652 / 0.9652 | 0.186 / 0.985 | 3.458 | 7.6 MB / 9.0 MB |
| nfcorpus/dev | 3633 | 0.9895 | 0.9685 | 0.3283 / 0.3264 | 0.3152 / 0.3132 | 0.109 / 0.702 | 1.882 | 5.3 MB / 6.3 MB |

## Size sweep (SYNTHETIC random unit vectors, 384-d; latency/memory only; built with 8 threads, searched with 1)

| Docs | Build s | Exact p50 / p95 ms | HNSW p50 / p95 ms | Overlap@10 (random data) | Matrix MB | HNSW MB |
|---|---|---|---|---|---|---|
| 10,000 | 7.12 | 15.598 / 25.291 | 3.928 / 13.231 | 0.821 | 14.6 | 17.3 |
| 50,000 | 154.54 | 13.726 / 23.704 | 6.491 / 16.257 | 0.441 | 73.2 | 86.4 |
| 200,000 | 364.12 | 6.34 / 7.231 | 4.306 / 5.536 | 0.172 | 293.0 | 345.6 |
| 500,000 | 1047.63 | 17.152 / 36.041 | 5.485 / 7.125 | 0.094 | 732.4 | 864.1 |

## Reading these numbers

- On the real corpora, HNSW returns 99.9% (SciFact) and 99.0% (NFCorpus) of the exact top-10, with nDCG@10
  unchanged on SciFact and −0.002 on NFCorpus. Search is about 5× slower than exact at this size, because a
  3,600–5,200 × 384 matrix product takes well under a millisecond. Exact search therefore stays the default.
- The synthetic sweep uses random unit vectors. These have no neighbourhood structure, which is the worst case
  for HNSW, so its overlap (0.82 at 10k down to 0.09 at 500k with efSearch 128) is a pessimistic bound and
  does not predict recall on real embeddings. Tuning efSearch for a target recall needs a large real corpus,
  which is not available locally.
- Exact-search latency in the sweep is noisy: the 10k and 50k rows were measured right after a
  multi-threaded build, and their p50 is higher than at 200k. A clean single-threaded build in an earlier,
  interrupted run measured exact search at 1.4 ms (50k) and 5.4 ms (200k), against HNSW at 2.2 ms and 2.9 ms.
  Both measurements agree that exact search stays below about 20 ms per query up to 500k documents on this
  CPU, at a lower memory cost than HNSW.
- `NEURIR_DENSE_INDEX=auto` switches to HNSW from 50,000 documents. These numbers support that threshold only
  for memory-insensitive deployments with much larger corpora; for corpora of the current size, `exact` is
  both faster and exact.
