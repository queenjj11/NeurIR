# NeurIR 2.0 IMPLEMENTATION STATUS

**Current Date:** 2026-12-17
**Overall progress:**
- Phases 1 (foundation), 2 (scientific knowledge graph), 3 (adaptive multi-stage retrieval), 3.1 (retrieval optimisation and evaluation hardening) and 3.2 (final retrieval validation) are implemented, tested and benchmarked.
- Phase 4 was redefined as **project completion and release readiness**: no new features; integrated verification, defect fixes, consolidated documentation and a demo guide.
- Of the five planned NeurIR 2.0 features, the knowledge graph and adaptive retrieval exist, plus a BEIR benchmark harness. Research intelligence (extraction, synthesis), research evolution and broader self-evaluation were **not built** and are out of scope for this release.

**Branch:** `feature/neurir-2.0-research-intelligence`
**Repository:** `~/Desktop/NeurIR/neurir/`
**Schema version:** `0.8.0`
**Tests (2026-12-17, Phase 4):** 231 passed + 7 optional skipped (base env); 238/238 with real models including MedCPT and hnswlib (`.venv`, `NEURIR_RUN_NEURAL_TESTS=1`); 12/12 frontend unit; production build passes; clean-clone install verified

---

## COMPLETED: Phase 1 — Foundation ✅

- SQLite with WAL mode and enforced foreign keys.
- A transactional migration runner: numeric version order, runs on every start, refuses a newer schema. It supports foreign-keys-off table rebuilds since Phase 2.
- Identifier-only author resolution (ORCID with checksum, source IDs) with provenance and a review-candidate queue.
- See `PHASE_1_COMPLETION.md`.

## COMPLETED: Phase 2 — Scientific Knowledge Graph ✅

**Paper identity and deduplication:**
- Identifier resolution and normalisation across DOI, PMID, PMCID, arXiv, source IDs and canonical URL.
- Papers are never merged on title; same titles become review candidates.
- Provenance is kept per source, including the external citation count.

**Graph schema and construction:**
- Typed graph of 6 entity types and 9 relationship types.
- Endpoint-type rules are enforced in SQLite.
- Edges are unique, with multiple per-source evidence rows.
- Idempotent graph builder over live arXiv, Europe PMC and Crossref records.
- On-demand citation fetching (Europe PMC and Crossref) with a PMID→DOI crosswalk.

**Querying and visualisation:**
- Bounded, cycle-safe traversal using recursive CTEs: neighbourhood, citations, connection, related papers, author network, concept overview.
- Analytics, with graph counts labelled calculated and provider citation counts labelled external.
- 16 endpoints under `/api/graph`.
- Interactive Cytoscape.js explorer in the "Knowledge graph" tab.

**Persistence:**
- Predictable database path `backend/data/neurir_research.db` (override with `NEURIR_DB_PATH`).
- Docker named volume `neurir-data`. Not run: Docker is not installed on the development machine.

**Full report, including limitations:** `PHASE_2_COMPLETION.md`.

## COMPLETED: Phase 3 — Adaptive Multi-Stage Retrieval ✅

**Pipeline** (`backend/app/adaptive/`, API under `/api/adaptive`):
- Rule-based query understanding (no LLM) and a deterministic router with 9 strategies.
- Expansion under drift guards (acronyms, synonyms, method aliases, graph concepts).
- BM25F retrieval and a cached `bge-small-en-v1.5` bi-encoder (384-d).
- Bounded knowledge-graph signals, fused with weighted RRF.
- Optional CPU cross-encoder rerank (`ms-marco-MiniLM-L-6-v2`).
- Full stage trace: scores, ranks, timings and fallbacks.

**Frontend.** Adaptive search is the default in the "Literature search" tab and classic hybrid remains selectable. The UI shows the interpretation, the strategy, original vs expanded terms, a stage trace and per-result explanations.

**Benchmarks** (BEIR test splits, dataset qrels, nDCG@10):

| Dataset | Original lexical | BM25F | Hybrid | Adaptive |
|---|---|---|---|---|
| SciFact | 0.487 | 0.702 | **0.724** | 0.690 |
| NFCorpus | 0.262 | 0.327 | **0.363** | 0.351 |

On SciFact, adaptive + KG scores 0.694.

**What the results show:**
- Hybrid is the best system on both datasets.
- The MS MARCO cross-encoder, used by most adaptive strategies, lowers nDCG@10 on SciFact (p = 0.014), so adaptive does not beat hybrid.
- KG signals add +0.003 (p = 0.04).

**Full report and limitations:** `PHASE_3_COMPLETION.md`.

## COMPLETED: Phase 3.1 — Retrieval Optimisation and Evaluation Hardening ✅

All choices were made on validation splits (SciFact train, NFCorpus dev) and frozen before the test runs (`eval/results/phase3_1-frozen.json`).

- **Reranking is off by default.** Every MS MARCO "replace" configuration hurt SciFact. Interpolated reranking (α=0.25) is available but not significant.
- **Min-max CombSUM fusion** is available for hybrid: SciFact test 0.744 vs 0.724 (p=0.002), NFCorpus 0.365 vs 0.363.
- **Background graph lists are off.** Validated harm without reranking: −0.062 on SciFact train.
- **Understanding v2** and **exact-title / author-metadata lookups**: author recall@10 on the routing suite went from 0.008 to 1.000 (in-sample).
- **Optional HNSW index** (`hnswlib`). Exact search stays the default; it is faster at the current scale.
- **Plain run summary in the UI.**

| nDCG@10 (test) | SciFact | NFCorpus |
|---|---|---|
| Hybrid | 0.724 | 0.363 |
| Hybrid CombSUM | **0.744** | 0.365 |
| Best rerank (L12 interp) | 0.735 | **0.366** |
| Adaptive (Phase 3 → 3.1) | 0.690 → 0.731 | 0.351 → 0.354 |
| Adaptive p50 latency | 1.39 s → 53 ms | 1.33 s → 37 ms |

Full report: `PHASE_3_1_COMPLETION.md`.

## COMPLETED: Phase 3.2 — Final Retrieval Validation ✅

Selected on validation splits only, frozen in `eval/results/phase3_2-frozen.json` (commit `5aaf0bb`), then one test run per dataset.

- **Adaptive fusion:** min-max CombSUM for text strategies; RRF kept for identifier, known-item and author lookups and for the fixed hybrid baseline.
- **MedCPT** (`ncbi/MedCPT-Cross-Encoder`, pinned revision, public domain) is evaluated and available as an opt-in reranker. Reranking stays **off by default** because it costs about 3.6 s per query on MPS.
- **Independent routing suite** (458 cases, never used for tuning): intent 0.557 and routing 0.490, against 0.821 and 0.809 on the in-sample development suite.
- **Knowledge-graph evaluation:** exploration and ranking are measured separately. The graph has no measurable ranking effect, and dense kNN finds co-relevant papers better than graph relations.
- **UI and API fixes** from browser verification.

| nDCG@10 (test) | SciFact | NFCorpus |
|---|---|---|
| Hybrid (RRF) | 0.724 | 0.363 |
| Hybrid CombSUM | 0.744 | 0.365 |
| Adaptive (3.1 → 3.2) | 0.731 → **0.748** (vs hybrid p=0.0009) | 0.354 → 0.360 (vs hybrid p=0.48) |
| Adaptive + MedCPT (opt-in) | **0.795** (vs adaptive p=0.0002) | 0.364 (vs adaptive p=0.51) |

Full report: `PHASE_3_2_COMPLETION.md`.

## COMPLETED: Phase 4 — Project Completion and Release Readiness ✅

- **Audit and clean install**: a fresh clone installs with the documented commands. With only the base
  requirements, the API starts, creates schema 0.8.0 and serves lexical search. The frontend installs with
  `npm ci`, tests pass and the build succeeds.
- **End-to-end verification** in a browser against the real backend and live sources:
  - adaptive and classic search, and DOI, PMID, arXiv-ID, exact-title and author lookups;
  - ranking explanations and source/year filters;
  - graph build, entity search, paper details, related papers, citation fetch and expansion;
  - opt-in MedCPT reranking; a missing model; all sources unreachable; backend down;
  - persistence across restarts.
- **Defects fixed**:
  1. DOI, PMID and arXiv-ID queries returned no results when keyword search missed the record. They now fetch it directly.
  2. Stored papers ignored the source filter.
  3. The UI had no way to request reranking.
  4. Fusion labels still said RRF.
  5. `.env.example` described variables wrongly and disabled reranking.
  6. The README described the pre-2.0 system.
- **Documentation**: a rewritten `README.md`, a new `DEMO.md` and a corrected `.env.example`. The `git_dirty`
  statement in `PHASE_3_2_COMPLETION.md` was corrected.

## NOT BUILT: original Phases 4–8 scope (deferred)

| Phase | Scope |
|---|---|
| 4 | Research intelligence: evidence-grounded extraction (this is also the intended producer of verified `USES_*`, `EXTENDS`, `CONTRADICTS` and `RELATED_TO` edges), comparison, synthesis |
| 5 | Research evolution: trends, methodology evolution, limitation analysis, evidence-backed gap discovery |
| 6 | Self-evaluation: benchmarks with relevance judgments, nDCG/MRR/Recall/MAP, robustness, experiment tracking |
| 7 | Integration and polish |
| 8 | Final validation and report |

None of the scope above is implemented. Phase 5 has not been started.

---

## ARCHITECTURE

```
React (Vite :5173)
  Search · Similar · Ranking lab · Knowledge graph (lazy-loaded Cytoscape.js) · Efficiency · System
        │ HTTP
FastAPI (:8000)
  /api/search  /api/similar  /api/lab   ── sources.fetch_candidates ── arXiv · Europe PMC · Crossref
  /api/graph/* ── graph.builder / graph.queries / graph.adapters
  /api/adaptive/* ── adaptive: understanding → router → expansion → BM25F · bi-encoder · graph → RRF → cross-encoder
        │
SQLite (backend/data/neurir_research.db, schema 0.8.0)
  papers · authors · institutions · concepts · methodologies · datasets
  paper_identifiers · paper_provenance · paper_identity_candidates
  author_identifiers · author_provenance · author_identity_candidates
  graph_nodes · graph_edges · graph_edge_evidence · edge_type_rules · entity_identifiers
  extracted_information · benchmark_datasets · experiments · embedding_cache · _migrations
```

## DATABASE SCHEMA (0.8.0)

**Added in 0.8.0.** `embedding_cache`: dense vectors keyed by model ID, model revision and a text hash, so re-encoding is skipped.

**Entities.** Each of `papers`, `authors`, `institutions`, `concepts`, `methodologies` and `datasets` has one node per row in `graph_nodes`, kept in sync by triggers.

**Relationships.** `graph_edges` holds the nine typed relationships:
- `CITES`
- `AUTHORED_BY`
- `AFFILIATED_WITH` (paper-scoped)
- `USES_METHODOLOGY`
- `USES_DATASET`
- `STUDIES_CONCEPT`
- `RELATED_TO`
- `EXTENDS`
- `CONTRADICTS`

**Evidence.** `graph_edge_evidence` records the source, evidence type, confidence, text and extraction method for each edge.

**Identity:**
- `paper_identifiers` and `author_identifiers` are unique per (scheme, value).
- The provenance tables record every observation.
- The candidate tables hold unreviewed possible duplicates, which are never merged automatically.

**Removed in 0.7.0.** The legacy `authored_by`, `discusses`, `uses_method` and `uses_dataset` tables. They were empty in normal use; any rows were copied into typed edges first.

## LOCAL SETUP

Run each block from the repository root; the two servers go in separate terminals.

See `README.md` §8 for the full instructions, including optional models. Minimal version:

```bash
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements-dev.txt
```

```bash
cd backend && ../.venv/bin/python -m uvicorn app.main:app --port 8000
```

```bash
cd frontend && npm ci && npm run dev
```

Expected startup log: `Initializing NeurIR 2.0 database at <repo>/backend/data/neurir_research.db`.

### Tests

```bash
PYTHONPATH=backend python -m pytest backend/tests -q
```

```bash
cd frontend && npm test && npm run build
```

Expected:
- 231 backend tests pass and 7 are skipped (opt-in real-inference tests and the optional hnswlib tests).
- 12 frontend tests pass.
- The build exits 0.

To run the real-model tests, install `backend/requirements-neural.txt` (the `.venv` used here was created with `--system-site-packages`), then:

```bash
cd backend && NEURIR_RUN_NEURAL_TESTS=1 ../.venv/bin/python -m pytest tests -q   # 238 pass
```

### API

- Health: `curl http://localhost:8000/health`
- Docs: `http://localhost:8000/docs`
- Graph statistics: `curl http://localhost:8000/api/graph/stats`
- Schema version: `curl http://localhost:8000/api/diagnostics`, field `database.schema_version`

## KNOWN LIMITATIONS (summary; see `PHASE_2_COMPLETION.md` §10 and `PHASE_3_COMPLETION.md` §6)

| Area | Limitation |
|---|---|
| Docker | Compose and volume configuration was not run (no Docker on the machine) |
| Institutions | Exact affiliation strings; no ROR lookup |
| Concepts | Provider metadata only; Crossref papers get none |
| Methods/datasets | Gazetteer mentions, marked unverified |
| Asserted relations | No automatic producer and no HTTP endpoint yet |
| Identity review | Read-only queue; no resolve or merge workflow |
| Citations | On demand per paper; arXiv has no citation API; Crossref only lists open deposits |
| Scale | `LIKE` search; traversal not benchmarked beyond ~180 papers |
| Frontend tests | Pure model unit tests only; manual browser verification |
| Reranking | Off by default (latency). MedCPT is opt-in: +0.046 on SciFact test (p=0.0002), no significant gain on NFCorpus; about 3.6 s per query on MPS and about 20 s on CPU. Sigmoid-saturated scores tie for strongly relevant papers (ties keep the prior order) |
| Adaptive routing | Phase 3.2: +0.024 over hybrid on SciFact (p=0.0009, from CombSUM fusion), −0.003 on NFCorpus (n.s.). The routing machinery itself is neutral in ablations. Understanding generalises poorly to unseen phrasings (independent intent accuracy 0.557) |
| Dense search | Exact by default. Optional HNSW; its recall is untested on a large real corpus |
| Query understanding | Rule-based, English-only; coverage limited to the curated vocabulary |

## VERIFICATION STATUS (2026-12-17)

- ✅ Phase 4:
  - A clean clone installs and starts; schema 0.8.0 is created on first start.
  - 231 + 7 skipped (base) and 238/238 (real models).
  - 12/12 frontend tests and the build pass.
  - End-to-end browser verification of search, lookups, graph, reranking and failure states (see `README.md` and `DEMO.md`).

- ✅ Phase 3.2:
  - Validation experiments, a frozen config committed before the test runs, and one test run per dataset.
  - 229 + 7 skipped (base) and 236/236 (real models, including MedCPT).
  - 12/12 frontend tests and the build pass.
  - The run-summary bar, empty, failed and no-result states, classic/adaptive switching and the 375 px layout were checked in a browser against the real backend.

- ✅ Phase 3.1:
  - Validation experiments, frozen config, one test run per dataset (Phase 3 numbers reproduced exactly).
  - 227 + 6 skipped (base) and 233/233 (real models).
  - 10/10 frontend tests and the build pass.
  - The new run-summary bar was not checked in a browser.

- ✅ Backend tests:
  - 198 passed + 3 skipped in the base environment.
  - 201/201 with real bge-small and cross-encoder inference.
  - Phase 2 mutation checks catch the defects each safety rule guards against.
- ✅ Phase 3 benchmarks ran on BEIR SciFact and NFCorpus test splits; results are in `eval/results/`.
- ✅ Migrations 0.1.0 → 0.8.0 apply to fresh databases and upgrade a 0.5.0 database with data preserved (tested).
- ✅ The API restarts against the same database with graph data intact (tested).
- ✅ Frontend: 7/7 unit tests, `tsc -b` and `vite build` pass. Adaptive search was checked in a browser with real models and live providers.
- ✅ Manually exercised in a browser against the real API and live providers. The database lived in a temporary scratch location and was not committed.
- ⏳ Docker volume persistence was not executed.

## RESOURCES

- Repository: `https://github.com/queenjj11/NeurIR`
- Docs:
  - `PHASE_0_AUDIT.md`
  - `PHASE_1_COMPLETION.md`
  - `PHASE_2_IMPLEMENTATION_PLAN.md`
  - `PHASE_2_COMPLETION.md`
  - `PHASE_3_IMPLEMENTATION_PLAN.md`
  - `PHASE_3_COMPLETION.md`
  - `PHASE_3_1_IMPLEMENTATION_PLAN.md`
  - `PHASE_3_1_COMPLETION.md`
  - `IMPLEMENTATION_STATUS.md`

---

**Last updated:** 2026-12-17 · **Phase status:** Phases 1, 1.1, 2, 3 and 3.1 complete; Phase 4 not started
