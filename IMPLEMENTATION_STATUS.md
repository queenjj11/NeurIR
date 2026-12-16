# NeurIR 2.0 IMPLEMENTATION STATUS

**Current Date:** 2026-12-16
**Overall progress:**
- Phases 1 (foundation) and 2 (scientific knowledge graph) of 8 are implemented and tested.
- Of the five NeurIR 2.0 features, the knowledge graph exists. Adaptive retrieval, research intelligence, evolution and self-evaluation do not.

**Branch:** `feature/neurir-2.0-research-intelligence`
**Repository:** `~/Desktop/NeurIR/neurir/`
**Schema version:** `0.7.0`
**Tests:** 137/137 backend, 4/4 frontend unit, frontend production build passes (run 2026-12-16)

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

## REMAINING: Phases 3–8 (not started)

| Phase | Scope |
|---|---|
| 3 | Adaptive multi-stage retrieval: query understanding and expansion, multi-stage candidates, adaptive ranking |
| 4 | Research intelligence: evidence-grounded extraction (this is also the intended producer of verified `USES_*`, `EXTENDS`, `CONTRADICTS` and `RELATED_TO` edges), comparison, synthesis |
| 5 | Research evolution: trends, methodology evolution, limitation analysis, evidence-backed gap discovery |
| 6 | Self-evaluation: benchmarks with relevance judgments, nDCG/MRR/Recall/MAP, robustness, experiment tracking |
| 7 | Integration and polish |
| 8 | Final validation and report |

Phase 3 has not been started. Phase 2 was tested and verified first, as required.

---

## ARCHITECTURE

```
React (Vite :5173)
  Search · Similar · Ranking lab · Knowledge graph (lazy-loaded Cytoscape.js) · Efficiency · System
        │ HTTP
FastAPI (:8000)
  /api/search  /api/similar  /api/lab   ── sources.fetch_candidates ── arXiv · Europe PMC · Crossref
  /api/graph/* ── graph.builder / graph.queries / graph.adapters
        │
SQLite (backend/data/neurir_research.db, schema 0.7.0)
  papers · authors · institutions · concepts · methodologies · datasets
  paper_identifiers · paper_provenance · paper_identity_candidates
  author_identifiers · author_provenance · author_identity_candidates
  graph_nodes · graph_edges · graph_edge_evidence · edge_type_rules · entity_identifiers
  extracted_information · benchmark_datasets · experiments · _migrations
```

## DATABASE SCHEMA (0.7.0)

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

Expected: 137 backend tests pass; 4 frontend tests pass; the build exits 0.

### API

- Health: `curl http://localhost:8000/health`
- Docs: `http://localhost:8000/docs`
- Graph statistics: `curl http://localhost:8000/api/graph/stats`
- Schema version: `curl http://localhost:8000/api/diagnostics`, field `database.schema_version`

## KNOWN LIMITATIONS (summary; see `PHASE_2_COMPLETION.md` §10)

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

## VERIFICATION STATUS (2026-12-16)

- ✅ 137/137 backend tests pass; mutation checks catch the defects each safety rule guards against.
- ✅ Migrations 0.1.0 → 0.7.0 apply to fresh databases and upgrade a 0.5.0 database with data preserved (tested).
- ✅ The API restarts against the same database with graph data intact (tested).
- ✅ Frontend: 4/4 unit tests, `tsc -b` and `vite build` pass.
- ✅ Manually exercised in a browser against the real API and live providers. The database lived in a temporary scratch location and was not committed.
- ⏳ Docker volume persistence was not executed.

## RESOURCES

- Repository: `https://github.com/queenjj11/NeurIR`
- Docs:
  - `PHASE_0_AUDIT.md`
  - `PHASE_1_COMPLETION.md`
  - `PHASE_2_IMPLEMENTATION_PLAN.md`
  - `PHASE_2_COMPLETION.md`
  - `IMPLEMENTATION_STATUS.md`

---

**Last updated:** 2026-12-16 · **Phase status:** Phases 1, 1.1 and 2 complete; Phase 3 not started
