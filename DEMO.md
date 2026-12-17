# NeurIR demonstration guide

About 15 minutes. Every step uses features that exist in the application, and each was run against the live sources
on 2026-12-17. Live results change over time, so exact titles and counts will differ.

Live sources are sometimes slow or down. Europe PMC timed out repeatedly during testing. If that happens during a
demo, it is step 8 happening on its own: point out how the page reports it.

## 0. Before the demo

Install as in `README.md` §8, including `backend/requirements-neural.txt`, so dense retrieval is active. Run one
search beforehand so the bi-encoder is downloaded and cached. For step 7b, download MedCPT once (README §8).

## 1. Start the application

Terminal 1, from the repository root. A separate database keeps the demo away from your working data:

```bash
cd backend
NEURIR_DB_PATH=/tmp/neurir-demo.db NEURIR_DEVICE=mps NEURIR_ADAPTIVE_CROSS_ENCODER_MODEL=ncbi/MedCPT-Cross-Encoder \
  ../.venv/bin/python -m uvicorn app.main:app --port 8000
```

Leave out `NEURIR_DEVICE=mps` if you are not on Apple silicon (MedCPT is then slow: about 20 s per reranked query).

Terminal 2:

```bash
cd frontend && npm run dev
```

Open `http://localhost:5173`. Optionally show `http://localhost:8000/api/diagnostics` (schema version 0.8.0, models
and data sources) and `http://localhost:8000/docs`.

## 2. Submit a research query

On the **Literature search** tab, with Retrieval set to **Adaptive (query-aware)**, search:

> statin therapy and breast cancer recurrence

Point out the run summary bar:
- strategy *hybrid default*, chosen because the query names no identifier, title or author;
- reranking off;
- knowledge graph not used for this kind of query;
- the total time.

Below it, the query-understanding panel shows the intent, the topic and the expansion terms.

## 3. Inspect results and ranking explanations

On a result card:
- the badges show which lists found the paper (lexical, semantic, identifier…);
- **Why this rank** opens the lexical BM25F rank and score, the semantic rank and cosine, the fused score and the
  fusion contributions.

Open **Technical details** for every stage with its candidate count, timing and models, and any fallback.

Say plainly that these scores are ranking signals, not probabilities. The page footer says the same.

## 4. Exact-title and identifier lookups

Search each of these:

| Query | Expected |
|---|---|
| `10.1038/nature14539` | Strategy *identifier lookup*; "Deep learning" (LeCun, Bengio, Hinton) first, explained as "Exact identifier match with the query" |
| `pmid:26017442` | The same paper, found through its PubMed ID |
| `Attention Is All You Need` | Strategy *known item*; the paper first |
| `papers by Yoshua Bengio` | Strategy *author*; papers with Bengio in the author list |

Identifier queries also fetch the record directly from the source, so the paper is found even when a keyword search
would miss it.

## 5. Open a paper's details

Go to the **Knowledge graph** tab. Under *Add papers from a live search*, enter
`transformer protein structure prediction` and click **Build graph**. The confirmation line reports how many papers,
merges and relationships were stored. A test run stored 45 papers and 380 relationships.

In *Find an entity in the graph*, search `protein` and click a paper. The side panel shows:
- identifiers (DOI, PMID, PMCID), each with a link;
- provenance: which source reported the record;
- each relationship (authors, concepts) with the source that reported it;
- in-graph citation counts.

## 6. Explore related papers in the knowledge graph

With the paper selected:
- **Related papers**: papers that share authors, concepts or citations, with the reason ("3 shared concepts").
- **Fetch citations from providers**: asks Europe PMC and Crossref for the reference list. The result names each
  provider's status; reference counts update.
- **Expand neighbours**, or double-click a node: grows the canvas. The counter above the canvas shows the nodes and
  relationships displayed.
- Point out the legend: arrows run from citing to cited paper; dashed lines are unverified abstract mentions.

## 7. Compare classic and adaptive retrieval

**a. Classic vs adaptive.** Back on Literature search, run `statin therapy and breast cancer recurrence` with
Retrieval set to **Classic hybrid**, then again with **Adaptive**. Classic is the original fixed pipeline (BM25, RRF);
adaptive interprets the query and explains each rank in more detail.

Benchmark context, without overclaiming:
- On the SciFact test set, adaptive scored nDCG@10 0.748 against 0.724 for the RRF hybrid (p = 0.0009).
- On NFCorpus the difference was not significant.
- See README §9.

**b. Optional reranking.** Tick **Rerank top results (slower)** and search again. The summary bar changes to
*Reranking applied: top 50 reordered by the cross-encoder*. Each card shows the cross-encoder score and the rank it
moved from. The run takes a few seconds longer (5.6 s in testing on an M3).

MedCPT improved SciFact (0.748 → 0.795, p = 0.0002), but not NFCorpus. That is why reranking is off by default.

## 8. Degraded-mode handling

To show a failure on demand, stop the API (Ctrl-C) and start it with every literature source unreachable. Use the
same database, so the papers stored in step 5 remain:

```bash
HTTPS_PROXY=http://127.0.0.1:9 NEURIR_DB_PATH=/tmp/neurir-demo.db ../.venv/bin/python -m uvicorn app.main:app --port 8000
```

Search `protein structure prediction`:
- results still appear, labelled *from knowledge graph*;
- the summary and Technical details name each unavailable source (`arXiv: ConnectError`, …).

Then stop the API entirely and search again. The page shows *Could not reach the NeurIR API at
http://localhost:8000*, not a blank failure.

Restart the API normally to finish.

## What not to claim

- The benchmark numbers come from two biomedical/scientific datasets; they say nothing about other fields.
- Query routing was right on about half of an independent set of 458 test queries (intent 0.557, route 0.490).
- The knowledge graph helps exploration, but showed no measurable effect on ranking.
