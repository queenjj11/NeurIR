# NeurIR 2.0 IMPLEMENTATION STATUS

**Current Date:** 2026-12-16
**Overall progress:**
- Phases 1 (foundation), 2 (scientific knowledge graph) and 3 (adaptive multi-stage retrieval) of 8 are implemented, tested and benchmarked.
- Of the five NeurIR 2.0 features, the knowledge graph and adaptive retrieval exist. Research intelligence, evolution and self-evaluation do not. A BEIR benchmark harness exists; Phase 6 will extend it.

**Branch:** `feature/neurir-2.0-research-intelligence`
**Repository:** `~/Desktop/NeurIR/neurir/`
**Schema version:** `0.8.0`
**Tests:** 198 passed + 3 opt-in real-inference skipped (base env); 201/201 with real models (`.venv`, `NEURIR_RUN_NEURAL_TESTS=1`); 7/7 frontend unit; production build passes (run 2026-12-16)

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

## REMAINING: Phases 4–8 (not started)

| Phase | Scope |
|---|---|
| 4 | Research intelligence: evidence-grounded extraction (this is also the intended producer of verified `USES_*`, `EXTENDS`, `CONTRADICTS` and `RELATED_TO` edges), comparison, synthesis |
| 5 | Research evolution: trends, methodology evolution, limitation analysis, evidence-backed gap discovery |
| 6 | Self-evaluation: benchmarks with relevance judgments, nDCG/MRR/Recall/MAP, robustness, experiment tracking |
| 7 | Integration and polish |
| 8 | Final validation and report |

Phase 4 has not been started. Phase 3 was implemented, evaluated and verified first, as required.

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

```bash
pip install -r backend/requirements.txt
```

```bash
PYTHONPATH=backend python -m uvicorn app.main:app --port 8000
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
- 198 backend tests pass and 3 are skipped (opt-in real-inference tests).
- 7 frontend tests pass.
- The build exits 0.

To run the real-model tests, install `backend/requirements-neural.txt` (the `.venv` used here was created with `--system-site-packages`), then:

```bash
cd backend && NEURIR_RUN_NEURAL_TESTS=1 ../.venv/bin/python -m pytest tests -q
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
| Reranking | The MS MARCO cross-encoder lowers nDCG@10 on SciFact and is neutral on NFCorpus, yet the adaptive strategies still rerank by default |
| Adaptive routing | No measured effectiveness gain; BEIR queries cannot exercise author, date or identifier intents |
| Dense search | Exact brute-force cosine, no ANN index; about 1.3 s per query with reranking on CPU |
| Query understanding | Rule-based, English-only; coverage limited to the curated vocabulary |

## VERIFICATION STATUS (2026-12-16)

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
  - `IMPLEMENTATION_STATUS.md`

---

**Last updated:** 2026-12-16 · **Phase status:** Phases 1, 1.1, 2 and 3 complete; Phase 4 not started
