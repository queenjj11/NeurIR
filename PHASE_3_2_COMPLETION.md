# Phase 3.2 — Final Retrieval Validation: completion report

**Date:** 2026-12-17 · **Branch:** `feature/neurir-2.0-research-intelligence`

All selections were made on **validation splits only**: BEIR SciFact train (809 queries) and NFCorpus dev
(324 queries). The configuration was frozen in `eval/results/phase3_2-frozen.json` and committed (`5aaf0bb`)
before any Phase 3.2 test-set run. Each test split was then run **once**, from that commit: both result files
record `git_commit 5aaf0bb`. SciFact records `git_dirty false`; NFCorpus records `git_dirty true` because untracked
files existed at the time (see §3: no tracked file differed from the commit). The independent routing suite was never used to change
anything. Phase 3 and 3.1 result files are untouched; Phase 3.2 writes new files (`*-phase3_2*`).

Real inference vs mocks: every number in this report comes from real models (bge-small-en-v1.5, MiniLM-L6/L12,
MedCPT) on real BEIR data. Unit tests use test doubles and are reported separately (§8).

## 1. What changed

| Area | Before (Phase 3.1) | Now (Phase 3.2) | Evidence |
|---|---|---|---|
| Adaptive fusion | Weighted RRF for every strategy | Min-max CombSUM for text strategies; RRF kept for `identifier_lookup`, `known_item`, `author`. Fixed `hybrid` baseline keeps RRF | `phase3_2-adaptive-validation*.md` |
| Biomedical reranker | MedCPT not evaluated (download stalled) | MedCPT loads offline at a pinned revision from `.bin` weights; evaluated; available as an opt-in reranker. **Reranking stays off by default** (latency) | `phase3_2-validation.md`, `phase3_2-ce-vs-combsum.json` |
| Routing evaluation | Development suite only (in-sample) | + independent suite of 458 cases built after Phase 3.1 and never used for tuning | `routing-independent-final.md`, `eval/routing/INDEPENDENT_VERIFICATION.md` |
| Graph evaluation | Ranking effect only | Exploration utility (co-relevance) measured separately from ranking | `phase3_2-graph-eval.md` |
| Search UI | — | Fixes from browser verification (§7) | commit `465081c` |
| API | Adaptive loaded the cross-encoder on every request | Loaded only when reranking is requested; failed sources are named; no-result searches return 404 (502 kept for source failures) | same |

Query understanding (`neurir-understanding:v2`) was **not** changed: no ablation showed a significant effect, and
the independent-suite failures were documented, not tuned away (§4).

## 2. Biomedical reranker (MedCPT)

**Model card.** `ncbi/MedCPT-Cross-Encoder`, revision `71caf65d4927987813984f54c284405a13fcca49`. Licence:
public domain (NCBI/NLM; model card `license: other`, `license_name: public-domain`). BERT-base sequence
classifier with one logit (higher = more relevant), trained on PubMed search logs for query–article ranking.
Input `[query, "title. abstract"]`, max length 512, which is exactly `Document.dense_text()`, so it is a drop-in
for `CrossEncoderReranker`.

**Download fix.** The Phase 3.1 stall was on an auto-converted `model.safetensors` in another snapshot. Loading the
pinned revision with `use_safetensors=False` (`backend/app/adaptive/rerank.py: PINNED_MODELS`) works offline from the
cached 438 MB `pytorch_model.bin`.

**Validation (same cached candidate pools, same control, same conditions for every model).**
Δ nDCG@10 vs hybrid RRF control (SciFact train 0.7515, NFCorpus dev 0.3397); p = paired randomisation, 2,000 permutations.

| Configuration, top 50 | MiniLM-L6 | MiniLM-L12 | MedCPT |
|---|---|---|---|
| replace, SciFact / NFCorpus | −0.0378 (p<0.001) / −0.0074 (0.23) | −0.0359 (p<0.001) / −0.0194 (0.004) | **+0.0486 (p<0.001)** / +0.0080 (0.23) |
| interp α=0.25 | — / — (Phase 3.1: +0.003 mean, n.s.) | +0.0060 (0.16) / +0.0030 (0.19) | +0.0353 (p<0.001) / +0.0054 (0.025) |
| interp α=0.5 | — | −0.0042 (0.43) / +0.0023 (0.54) | +0.0404 (p<0.001) / +0.0108 (0.002) |
| rank-RRF | −0.0093 (0.038) / +0.0000 (0.99) | −0.0045 (0.31) / +0.0015 (0.69) | +0.0279 (p<0.001) / +0.0130 (p<0.001) |

On top of **min-max CombSUM** (the shipped adaptive fusion), after scoring the 7,303 / 1,919 extra head pairs
CombSUM needs (`experiments.py ce-extend`), Δ vs CombSUM alone (`phase3_2-ce-vs-combsum.json`):

| On CombSUM, top 50 | SciFact train | NFCorpus dev | mean nDCG@10 |
|---|---|---|---|
| MedCPT replace | **+0.0330 (p<0.001)** | +0.0037 (p=0.57) | **0.5747** |
| MedCPT interp α=0.75 | +0.0293 (p<0.001) | +0.0051 (p=0.21) | 0.5736 |
| MedCPT rank-RRF | +0.0205 (p<0.001) | +0.0096 (p=0.005) | 0.5714 |
| MiniLM-L6 interp α=0.25 | +0.0027 (p=0.28) | +0.0042 (p=0.028) | 0.5597 |
| MiniLM-L12 interp α=0.25 | +0.0009 (p=0.72) | +0.0033 (p=0.07) | 0.5584 |
| MiniLM-L12 replace | −0.0541 (p<0.001) | −0.0235 (p<0.001) | 0.5175 |

Selection rule (stated before the CombSUM comparison was computed): highest validation mean among configurations
significantly better than CombSUM on at least one split and not significantly worse on the other → **MedCPT
replace @50**. MedCPT rank-RRF is the only configuration significant on both splits; it is recorded as the
runner-up and was not run on test.

**Cost** (Apple M3, 8 cores, 16 GB; torch 2.14.0, sentence-transformers 5.7.0).

| | MiniLM-L6 | MiniLM-L12 | MedCPT |
|---|---|---|---|
| Parameters (approx.) | 22 M | 33 M | 110 M |
| MPS throughput, validation scoring | 90–102 pairs/s | 48–49 pairs/s | 14–15 pairs/s |
| CPU, 4 threads, 50 candidates, p50 / p95 | 1.36 s / 1.58 s (repeat run: 4.25 s / 4.70 s) | 2.64 s / 2.97 s | 19.6 s / 24.3 s |
| Peak RSS with model (CPU process) | 1.6–1.9 GB | 1.7 GB | 3.0 GB |
| Load time (cached) | 2.8 s | 2.3 s | 2.4 s |
| CPU vs MPS scores (200 pairs) | max \|Δ\| 8.6e-6, top-10 order identical 20/20 | — | max \|Δ\| 2.4e-5, top-10 order identical 20/20 |
| Test-set p50 / p95 per query (end to end) | — | 3.5 s / 4.4 s (CPU) | **3.6 s / 5.6 s (MPS)** |

CPU latency did **not** reproduce between two runs of the same command on an otherwise idle machine (1.36 s vs
4.25 s p50 for MiniLM-L6), most likely thermal or frequency effects after hours of load; treat absolute CPU
numbers as ±3× and the relative ordering (MedCPT ≈ 7–14× MiniLM-L6) as the reliable part. MedCPT MPS throughput was
measured while other jobs were running.

**Decision.** MedCPT is the best reranker tested. Its gain reproduced on SciFact test (+0.0463, p=0.0002) but
not on NFCorpus test (+0.0046, p=0.51) (§3). Because it costs ~3.6 s per
query on MPS and far more on CPU, the interactive app keeps reranking **off by default**; MedCPT is available with
`NEURIR_ADAPTIVE_CROSS_ENCODER_MODEL=ncbi/MedCPT-Cross-Encoder` and `rerank=true` (plus `NEURIR_DEVICE=mps` where
available). Caveat: MedCPT was trained on PubMed logs and both corpora are PubMed abstracts; training-data overlap
with the documents cannot be ruled out (queries and qrels are BEIR's own).

## 3. Test results (frozen configuration, one run each)

`eval/results/scifact-test-phase3_2.md`, `eval/results/nfcorpus-test-phase3_2.md`. Dense retrieval on CPU as in
Phase 3.1; MedCPT on MPS; L12 reranker on CPU. p = two-sided paired randomisation, **10,000** permutations, seed 42.

### SciFact test (300 queries)

| System | nDCG@10 (95% CI) | R@10 | P@10 | MRR@10 | R@100 | p50 / p95 ms |
|---|---|---|---|---|---|---|
| Hybrid (RRF, control) | 0.7244 (0.682–0.762) | 0.8554 | 0.0960 | 0.6894 | 0.9650 | 40 / 61 |
| Hybrid min-max CombSUM | 0.7435 (0.703–0.780) | 0.8779 | 0.0987 | 0.7051 | 0.9667 | 40 / 63 |
| Hybrid + L12 interp α=0.25 (Phase 3.1 best) | 0.7347 (0.694–0.773) | 0.8596 | 0.0967 | 0.7006 | 0.9650 | 3,547 / 4,395 |
| Adaptive, Phase 3.1 (RRF everywhere) | 0.7313 (0.691–0.770) | 0.8587 | 0.0963 | 0.6965 | 0.9717 | 37 / 66 |
| **Adaptive, Phase 3.2 default** | **0.7482** (0.708–0.784) | 0.8862 | 0.0993 | 0.7092 | 0.9700 | 38 / 57 |
| Adaptive + knowledge graph | 0.7502 (0.710–0.786) | 0.8872 | 0.0993 | 0.7116 | 0.9700 | 63 / 265 |
| **Adaptive + MedCPT replace @50** | **0.7945** (0.759–0.829) | 0.8996 | 0.1007 | 0.7664 | 0.9700 | 3,622 / 5,564 |

| Comparison (SciFact test) | Δ nDCG@10 | p | wins / losses |
|---|---|---|---|
| Adaptive 3.2 vs hybrid | +0.0238 | 0.0009 | 42 / 27 |
| Adaptive 3.2 vs adaptive 3.1 (RRF) | +0.0169 | 0.0077 | 35 / 23 |
| Adaptive 3.2 vs hybrid CombSUM | +0.0047 | 0.23 | 17 / 17 |
| Hybrid CombSUM vs hybrid | +0.0192 | 0.002 | 36 / 22 |
| Adaptive + KG vs adaptive | +0.0020 | 0.22 | 6 / 4 |
| Adaptive + MedCPT vs adaptive | **+0.0463** | 0.0002 | 60 / 31 |
| Adaptive + MedCPT vs hybrid CombSUM | +0.0510 | 0.0002 | 62 / 28 |
| Adaptive + MedCPT vs hybrid | +0.0701 | 0.0001 | 72 / 24 |
| L12 interp vs hybrid | +0.0103 | 0.16 | 32 / 30 |

### NFCorpus test (323 queries)

| System | nDCG@10 (95% CI) | R@10 | P@10 | MRR@10 | R@100 | p50 / p95 ms |
|---|---|---|---|---|---|---|
| Hybrid (RRF, control) | 0.3625 (0.325–0.398) | 0.1717 | 0.2653 | 0.5750 | 0.3184 | 31 / 47 |
| Hybrid min-max CombSUM | **0.3653** (0.327–0.401) | 0.1689 | 0.2650 | 0.5815 | 0.3152 | 30 / 41 |
| Hybrid + L12 interp α=0.25 (Phase 3.1 best) | **0.3655** (0.329–0.401) | 0.1718 | 0.2650 | 0.5852 | 0.3184 | 2,601 / 3,078 |
| Adaptive, Phase 3.1 (RRF everywhere) | 0.3544 (0.317–0.390) | 0.1666 | 0.2588 | 0.5641 | 0.3128 | 30 / 36 |
| **Adaptive, Phase 3.2 default** | 0.3597 (0.323–0.394) | 0.1695 | 0.2625 | 0.5734 | 0.3107 | 31 / 37 |
| Adaptive + MedCPT replace @50 | 0.3643 (0.328–0.400) | 0.1779 | 0.2669 | 0.5727 | 0.3107 | 3,901 / 4,742 |

| Comparison (NFCorpus test) | Δ nDCG@10 | p | wins / losses |
|---|---|---|---|
| Adaptive 3.2 vs hybrid | −0.0028 | 0.48 | 82 / 80 |
| Adaptive 3.2 vs adaptive 3.1 (RRF) | +0.0053 | 0.12 | 74 / 43 |
| Adaptive 3.2 vs hybrid CombSUM | −0.0056 | 0.077 | 55 / 63 |
| Adaptive 3.1 vs hybrid (reproduces Phase 3.1) | −0.0081 | 0.002 | 50 / 74 |
| Hybrid CombSUM vs hybrid | +0.0027 | 0.43 | 91 / 61 |
| Adaptive + MedCPT vs adaptive | +0.0046 | 0.51 | 105 / 85 |
| Adaptive + MedCPT vs hybrid CombSUM | −0.0009 | 0.89 | 101 / 86 |
| L12 interp vs hybrid | +0.0030 | 0.35 | 88 / 71 |

On NFCorpus nothing differs significantly from hybrid except Phase 3.1 adaptive, which is worse (−0.0081, p=0.002).
The Phase 3.2 default removes that significant loss (−0.0028, p=0.48) but is **not** better than hybrid. MedCPT's
validation gain on NFCorpus was itself not significant for the selected configuration, and it does not appear on
test (+0.0046, p=0.51). The MedCPT improvement is therefore established for SciFact only.

Run integrity: the NFCorpus result file records `git_dirty: true`. The only differences from commit `5aaf0bb` were
untracked files (the SciFact result files written by the first run and a draft of this report). No tracked file
was modified (`git diff HEAD` empty), so both test runs used the frozen code.

### Old vs new (test nDCG@10)

| System | SciFact 3 | SciFact 3.1 | SciFact 3.2 | NFCorpus 3 | NFCorpus 3.1 | NFCorpus 3.2 |
|---|---|---|---|---|---|---|
| Hybrid (RRF) | 0.724 | 0.724 | 0.724 | 0.363 | 0.363 | 0.363 |
| Hybrid CombSUM | — | 0.744 | 0.744 | — | 0.365 | 0.365 |
| Adaptive | 0.690 | 0.731 | **0.748** | 0.351 | 0.354 | 0.360 |
| Adaptive + MedCPT | — | — | **0.795** | — | — | 0.364 |

## 4. Query understanding: development vs independent suite

The development suite (334 generated + 51 hand cases) was used to fix understanding in Phase 3.1, so its scores are
**in-sample** and are not evidence of generalisation. The independent suite (410 generated + 48 hand-written) uses
papers, authors, claims and phrasings the development suite does not, and was built after Phase 3.1. Its 48
hand-written cases are unchanged since they were written. Labels are routing and known-item targets, not relevance
judgments. Results below are for the Phase 3.2 default (`routing-dev-phase3_2-final.md`, `routing-independent-final.md`).

| | Development (in-sample) | Independent |
|---|---|---|
| Intent accuracy | 0.821 (n=195) | **0.557** (n=167) |
| Routing (strategy) accuracy, parse only | 0.809 (n=183) | **0.490** (n=157) |
| Claims given spurious author/date/identifier structure | 2/150 | 0/150 |
| Entity F1: identifiers / authors / years / datasets | 1.000 / 1.000 / 0.980 / 0.571 | 0.889 / 0.730 / 0.902 / 0.333 |

Three different measures, per category of the independent suite:

| Category | n | Intent acc. (parse) | Route acc. (parse) | End-to-end strategy | Retrieval success, adaptive (hybrid) |
|---|---|---|---|---|---|
| DOI | 25 | 1.000 | 1.000 | 1.000 | 1.000 (0.000) rank 1 |
| PMID | 15 | 0.467 | 0.467 | 0.467 | 0.467 (0.000) rank 1 |
| Exact title, lowercased | 35 | 0.000 | 0.000 | 1.000 | 1.000 (1.000) rank 1 |
| `find "Title"` | 15 | 0.200 | 0.200 | 0.200 | 1.000 (1.000) rank 1 |
| Author only | 25 | 0.320 | 0.320 | 0.320 | 0.320 (0.000) recall@10 |
| Topic by Full Name | 15 | 1.000 | 1.000 | 1.000 | 1.000 (0.933) in top 10 |
| Year phrasing | 30 | — | — | — | 1.000 (1.000) in top 10; in range 0.79 (0.42) |
| Hand: natural language / definition / comparative / concept / ambiguous / recent | 8/4/4/5/4/4 | 1.000 each | 1.000 where labelled | — | — |
| Hand: institution / citation / methodology / dataset | 5/3/6/5 | 0.800 / 0.667 / — / — | 0.800 / 0.667 / 0.667 / 0.200 | — | — |

**Why PMID and author queries fail.** Both are phrasing gaps in rule-based understanding, not model errors:
- PMID: the identifier rule needs the token `pmid` (`\bpmid:?\s*\d+`). `pmid:N` succeeds 7/7; `pubmed N` fails 0/8,
  and the bare number then goes to text retrieval, which cannot match it.
- Author: only "<noun> by NAME" patterns exist. "articles authored by X" succeeds 8/8; "publications of X" (0/9)
  and "X papers" (0/8) have no rule, so no author is extracted and the author-metadata lookup never runs.
- Lowercased titles defeat the title-case heuristic (0/35 at parse), but the exact-title lookup recovers all 35
  end to end. This is why parse-only accuracy understates retrieval for titles.

These were **not** fixed in Phase 3.2: fixing them from this suite would make it in-sample. A fix needs a new
held-out set to measure it.

## 5. NFCorpus diagnosis (dev only)

| Question | Finding (NFCorpus dev unless stated) |
|---|---|
| Does the Phase 3.1 test gap (adaptive −0.0081 vs hybrid, p=0.002) reproduce on dev? | No. Adaptive RRF vs hybrid −0.0002 (p=0.95); shipped default +0.0015 (p=0.68) |
| Intent distribution | 237 exploratory, 65 known_item, 9 comparative, 7 methodology, 5 author, 1 definition. Queries are short (median 2 tokens) consumer-health headings |
| Expansion | Added terms to 23 queries; turning it off: −0.0007 vs adaptive (p=0.31) |
| Query rewrite | Rewrote 53 queries; turning it off: +0.0023 (p=0.09) |
| Strategy weights (dense/sparse) | Forcing 1:1: +0.0005 (p=0.85) |
| Known-item routing | Turning it off: +0.0011 (p=0.33) |
| All three off | +0.0007 (p=0.81) |
| Fusion | CombSUM everywhere vs RRF: +0.0005 (p=0.91); hybrid CombSUM vs hybrid +0.0033 (p=0.29) |
| Candidate recall (R@100) | Adaptive RRF loses recall vs hybrid: −0.0079 (p=0.001). Almost all of it is the 65 title-cased headings routed to `known_item` (dense weight 0.5, no expansion): R@100 0.2807 → 0.2569. The shipped default halves the loss (−0.0041, p=0.049) because CombSUM strategies recover. `phase3_2-nfcorpus-recall.md` |
| Reranking | MedCPT rank-RRF +0.0096 (p=0.005) and replace +0.0037 (n.s.) over CombSUM; MiniLM replace hurts (−0.011 to −0.024) |
| Graph | Not applicable: NFCorpus has no resolvable metadata, so no graph was built |
| Misrouting | 5 dev queries routed to `author`: institution names ("American College of Lifestyle Medicine", "Institute of Medicine") and one misparse ("Living Longer by Reducing Leucine Intake" → author "Reducing Leucine Intake"); nDCG 0.254 → 0.173 on those 5. Documented, not changed (n=5, too few to validate a fix) |

Conclusion: on these benchmarks the adaptive machinery (routing, expansion, rewrite, weights) is **neutral**; the
measurable gain comes from fusion (CombSUM) and from MedCPT. No claim of improvement is made from the
insignificant differences above.

## 6. Knowledge-graph evaluation (SciFact train only)

Ground truth is BEIR qrels only: two papers judged relevant to the same claim are "co-relevant" (77 claims with ≥2
relevant papers, 306 ordered pairs, 187 seed papers with graph nodes). Co-relevance says both papers bear on one
claim; it does **not** prove that they are semantically related, cite each other or share authors.

**A. Exploration utility.** Top 20 neighbours of a relevant seed paper; recall@20 = share of the claim's other
relevant papers found (`phase3_2-graph-eval.md`).

| Relation | Coverage | Recall@20 | Precision | Found that dense kNN misses |
|---|---|---|---|---|
| Dense kNN (bge-small, doc–doc) | 1.000 | **0.912** | 0.075 | — |
| related_papers API (combined) | 0.920 | 0.490 | 0.045 | 5 |
| Shared concept | 0.877 | 0.402 | 0.038 | 5 |
| Shared author | 0.658 | 0.163 | 0.112 | 0 |
| Direct citation | 0.401 | 0.118 | 0.221 | 4 |
| Co-citation | 0.241 | 0.105 | 0.171 | 0 |
| Bibliographic coupling | 0.139 | 0.007 | 0.021 | 0 |
| Shared methodology | 0.112 | 0.000 | 0.000 | 0 |
| Shared dataset | 0.000 | 0.000 | — | 0 |
| Chance (20 random papers) | — | 0.004 | — | — |

Graph relations are far better than chance but well below dense similarity, and add little that dense kNN does not
already find (5 co-relevant papers). Citation and author edges are precise but sparse: only 484 of 5,183 papers have an
internal citation. Methodology (13 nodes, 303 papers) and dataset (1 node, 5 papers) relations are too sparse to help.

**B. Ranking.** Background graph lists are off, so the graph acts only through targeted modes. Adaptive + graph vs
adaptive: SciFact train +0.0009 (p=0.147) under the shipped default (−0.0002, p=0.86 under Phase 3.1 RRF); SciFact
test +0.0020 (p=0.22). Targeted modes fired on only 3 train queries. **No retrieval-accuracy claim is made for the
graph**; it is kept for exploration (citations, author networks, related papers).

**Limitations of this analysis.** 77 claims and 306 pairs from one corpus give wide uncertainty. Pairs are not
independent: claims with many relevant papers dominate. SciFact's relevant sets were collected from cited abstracts
of related claims, which may favour textual similarity, and therefore dense kNN. Graph coverage depends on Semantic
Scholar and Europe PMC metadata for this corpus. The author-network, methodology and dataset findings may not hold in
a live corpus with denser metadata.

## 7. Browser verification

The search UI was driven in the in-app browser against the real backend (live arXiv, Crossref and Europe PMC; real
models) at desktop and 375×812 mobile sizes.

| Check | Result |
|---|---|
| Summary bar: strategy, reranking, graph, time | Shown correctly (e.g. `author` strategy for "papers by Geoffrey Hinton on capsule networks") |
| Degraded / fallback display | Europe PMC returned 503 and timed out during testing; shown in the degraded row |
| Switching adaptive ↔ classic | Both directions work; classic keeps its own results view |
| Empty query | "Enter at least two characters to search." |
| Backend down | Was "Failed to fetch" → **fixed**: actionable "Could not reach the NeurIR API at …" |
| No results | Was a 502 titled "Search interrupted" → **fixed**: 404 titled "No results"; 502 still names failed sources |
| Responsive layout | Summary wraps cleanly at 375 px; no horizontal page overflow |
| Stale copy | Hint "… · RRF · cross-encoder" and "not used for this kind of query" were wrong since reranking is off → **fixed** |
| Failed-source naming | Was the exception type only ("HTTPStatusError") → **fixed**: "Europe PMC: ReadTimeout" |
| Wasted model load | Adaptive loaded the cross-encoder on every request → **fixed**: only when reranking is requested |

## 8. Tests

| Suite | Result |
|---|---|
| Backend, base environment (`PYTHONPATH=backend python -m pytest backend/tests`) | **229 passed, 7 skipped** (optional real-model and HNSW tests) |
| Backend with real models and hnswlib (`.venv`, `NEURIR_RUN_NEURAL_TESTS=1`) | **236 passed** (includes the new real MedCPT test: pinned revision, relevant pair scored highest) |
| Frontend unit (Vitest) | **12 passed** (new: `errors.test.ts`; updated `format.test.ts`) |
| Frontend production build (`tsc -b && vite build`) | passes |

New or changed tests:
- CombSUM default for text strategies, with RRF for lookups and baselines (`test_adaptive_fusion_default_by_strategy`).
- The cross-encoder is not loaded unless reranking is requested.
- 404 for no results vs 502 for failed sources, with failed sources named.
- Actionable network-error messages.
- The graph-bound test now pins RRF explicitly, because the bound it documents is an RRF property.

Unit tests use test doubles. Only the `neural` tests run real models.

## 9. Default configuration and what remains experimental

**Default (interactive app):** adaptive retrieval; BM25F + bge-small-en-v1.5 (exact search); min-max CombSUM for
text strategies, RRF for identifier/known-item/author; exact-title and author-metadata lookups; targeted graph
modes only; **no reranking**.

**Recommended for offline or batch quality** (where 3–6 s per query on MPS is acceptable): the same plus MedCPT
replace @50 (`adaptive_medcpt`).

**Experimental / not adopted:** MiniLM rerankers (no significant gain on CombSUM); background graph lists; HNSW
(slower than exact at this scale); MedCPT rank-RRF (runner-up, not run on test).

## 10. Limitations

- Two biomedical benchmarks only; no live-user evaluation. Adaptive routing is neutral on them because their
  queries are almost all one kind (claims, consumer-health headings).
- Rule-based understanding generalises poorly to unseen phrasings (independent intent 0.557 vs dev 0.821).
- MedCPT is slow on CPU; possible pretraining overlap with PubMed abstracts.
- CPU latency measurements varied up to 3× between identical runs.
- The graph is sparse for citations, methods and datasets; its exploration value is measured only by co-relevance.
- The independent routing suite's generated cases come from templates; 48 hand-written cases are small per category.
  The manual check of 32 cases was done by the assistant, not by an independent human assessor.

## 11. Reproduce

```bash
python eval/benchmark/datasets.py download scifact && python eval/benchmark/datasets.py download nfcorpus
python eval/benchmark/datasets.py metadata scifact      # graph metadata for adaptive_kg and graph_eval
.venv/bin/python eval/benchmark/experiments.py ce --variant medcpt-512 --device mps --pool 50
.venv/bin/python eval/benchmark/experiments.py ce-extend --variant medcpt-512      # and minilm12-512, minilm6-512
.venv/bin/python eval/benchmark/experiments.py agreement --variant medcpt-512 --device mps
.venv/bin/python eval/benchmark/experiments.py cost --variant medcpt-512           # and minilm6-512, minilm12-512
.venv/bin/python eval/benchmark/experiments.py report --out phase3_2-validation
.venv/bin/python eval/benchmark/adaptive_validation.py                             # ablations
.venv/bin/python eval/benchmark/adaptive_validation.py --only hybrid_combsum adaptive_combsum adaptive_graph --tag final
.venv/bin/python eval/benchmark/nfcorpus_recall.py
.venv/bin/python eval/benchmark/graph_eval.py
.venv/bin/python eval/routing/build_independent.py
.venv/bin/python eval/routing/evaluate.py --suite independent --label independent-final
.venv/bin/python eval/routing/evaluate.py --suite dev --label dev-phase3_2-final
.venv/bin/python eval/benchmark/run_benchmark.py --dataset scifact --split test --tag phase3_2 \
    --systems hybrid,hybrid_combsum,hybrid_rerank_best,adaptive,adaptive_rrf,adaptive_kg,adaptive_medcpt
.venv/bin/python eval/benchmark/run_benchmark.py --dataset nfcorpus --split test --tag phase3_2 \
    --systems hybrid,hybrid_combsum,hybrid_rerank_best,adaptive,adaptive_rrf,adaptive_medcpt
```

Seeds: 42 for experiments and significance; 20261217 for the independent suite. Environment: Python 3.12.7, torch
2.14.0, transformers 5.27.1, sentence-transformers 5.7.0, numpy 1.26.4, hnswlib 0.8.0, macOS 26.6 on Apple M3. Model
revisions: bge-small `5c38ec7c…`, MiniLM-L6 `233902d2…`, MiniLM-L12 `7b023523…`, MedCPT `71caf65d…`. Models,
datasets, caches and databases are not committed.

Phase 4 had not been started when this report was written.
