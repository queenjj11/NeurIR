# Phase 2 — Scientific Knowledge Graph: Completion Report

**Date:** 2026-12-16 · **Branch:** `feature/neurir-2.0-research-intelligence` · **Base:** `fc1e15f` (Phase 1.1)
**Schema version after this phase:** `0.7.0` · **Plan:** `PHASE_2_IMPLEMENTATION_PLAN.md`

Every statement below was checked by running code. The places where verification was partial are listed under [What was not verified](#what-was-not-verified).

---

## 1. Architecture

```mermaid
flowchart LR
  subgraph Sources [Live public sources]
    AX[arXiv API]
    EP[Europe PMC REST]
    CR[Crossref REST]
  end
  AX & EP & CR -->|fetch_candidates| AD[adapters.paper_to_record]
  AD --> GB[GraphBuilder.ingest]
  REC[POST /api/graph/ingest/records] --> GB
  GB --> PR[PaperDAL.resolve<br/>identifier-only]
  GB --> AR[AuthorDAL.resolve<br/>ORCID · source IDs · same paper]
  GB --> ER[EntityDAL.resolve<br/>ROR / vocabulary code · exact name]
  GB --> GE[GraphEdgeDAL.upsert<br/>edge + per-source evidence]
  EP -->|references / citations + PMID→DOI crosswalk| CF[POST /papers/{id}/citations/fetch]
  CR -->|deposited reference list| CF
  CF --> GB
  PR & AR & ER & GE --> DB[(SQLite 0.7.0<br/>graph_nodes · graph_edges · graph_edge_evidence)]
  DB --> Q[queries.py<br/>recursive CTEs, bounded]
  Q --> API[/api/graph/*/]
  API --> UI[React · Cytoscape.js explorer]
```

| Module | Responsibility |
|---|---|
| `backend/app/database/identity.py` | Normalisers for DOI, arXiv ID, PMID, PMCID, URL and ROR; `collect_paper_identifiers` |
| `backend/app/database/models.py` | `PaperDAL.resolve`; `AuthorDAL.resolve` with the same-paper rule; compatibility wrappers |
| `backend/app/database/migrations.py` | Migrations 0.6.0 (paper identity, table rebuild) and 0.7.0 (graph); the runner supports foreign-keys-off rebuilds |
| `backend/app/graph/store.py` | `EntityDAL` and `GraphEdgeDAL` |
| `backend/app/graph/records.py` | Pydantic input records, also used as the ingest API's request body |
| `backend/app/graph/builder.py` | Idempotent `GraphBuilder` |
| `backend/app/graph/gazetteer.py` | Conservative method and dataset mention detection |
| `backend/app/graph/adapters.py` | Provider record to graph record; citation fetching; PMID→DOI crosswalk |
| `backend/app/graph/queries.py` | Traversal and analytics |
| `backend/app/graph/api.py` | FastAPI router at `/api/graph` |
| `backend/app/sources.py` | Keeps structured metadata (ORCIDs, affiliations, subjects, identifiers); shared `fetch_candidates` |
| `frontend/src/graph/*` | Explorer: typed API client, pure graph model, Cytoscape canvas, explorer view |

The source fan-out that had been copied into `/api/search`, `/api/similar` and `/api/lab` is now the single function `sources.fetch_candidates`. The response shapes of all three endpoints are unchanged; the new `Paper` fields (`external_ids`, `author_details`, `subjects`) are additive.

## 2. Paper identity and deduplication (T1)

- **Normalisation.**
  - DOIs are lower-cased, with `https://doi.org/`, `dx.doi.org` and `doi:` prefixes stripped and percent-encoding decoded.
  - arXiv IDs drop the version and accept URL, `arXiv:`, and old `subject.CLASS/NNNNNNN` forms. arXiv's DataCite DOIs (`10.48550/arXiv.*`) are recorded as arXiv IDs.
  - PMIDs and PMCIDs are canonicalised.
  - URLs are canonicalised: https, host lower-cased, `www.` removed, trailing slash removed, tracking parameters removed, query sorted. A URL with no path, such as the provider placeholder `https://europepmc.org/`, is rejected and never used as an identifier.
  - Landing pages (doi.org, arxiv.org, PubMed, Europe PMC, PMC) yield the identifier they encode.
- **Resolution.** `PaperDAL.resolve` tries identifiers strongest first: DOI → PMID → PMCID → arXiv → source-specific (`europe_pmc`) → canonical URL.
  - **Title is never used to link.** Identical normalised titles (4+ words) create a `same_title` review candidate.
  - **Conflicts.** A record whose identifier contradicts the matched paper (for example a different PMID) has that identifier withheld and reported.
  - **Bridging records.** A record that bridges two stored papers flags them (`shared_record_identifiers`) instead of merging them.
  - **Overwrites.** Values already stored are never overwritten; gaps are filled.
  - **Reference stubs.** Reference-only stubs (`record_status = reference_only`) are upgraded when a full record arrives.
- **Provenance.** `paper_provenance` keeps one row per (paper, source, source record), with the raw identifiers as received, the match rule, first and last seen times, and the provider's external citation count.
- **Migration 0.6.0.** Rebuilds `papers` using SQLite's table-rebuild procedure, with foreign keys switched off for that migration only and `PRAGMA foreign_key_check` required to pass before commit. `url` and `doi` were `UNIQUE` and are now plain indexed columns; uniqueness lives in `paper_identifiers`. Existing rows are backfilled, and legacy identifier collisions are flagged, not merged.

## 3. Graph schema (T2) — migration 0.7.0

**Entity types (6).** Each row of `papers`, `authors`, `institutions`, `concepts`, `methodologies` and `datasets` gets exactly one `graph_nodes` row (`<type>:<uuid>`). Insert, label-update and delete triggers maintain it.

**Relationship types (9).** Direction is always source → target. `edge_type_rules` and a `BEFORE INSERT` trigger reject wrong endpoint types, including reversed direction.

| Edge | From → To | Producer in this phase |
|---|---|---|
| `CITES` | paper → paper | Crossref deposited references; Europe PMC reference and citation lists |
| `AUTHORED_BY` | paper → author | Provider author lists (`attributes.position`) |
| `AFFILIATED_WITH` | author → institution, **scoped to one paper** (`context_paper_id` required by a CHECK) | Affiliation as printed on that paper |
| `STUDIES_CONCEPT` | paper → concept | arXiv categories, MeSH headings, author keywords |
| `USES_METHODOLOGY` / `USES_DATASET` | paper → methodology / dataset | Gazetteer mention in title or abstract (`text_mention`, shown as **unverified**) or explicit input |
| `RELATED_TO`, `CONTRADICTS` | paper ↔ paper (stored once in canonical order, enforced by a CHECK) | Explicit assertion with evidence text only (`GraphBuilder.assert_relationship`) |
| `EXTENDS` | paper → paper | Same as above |

**Integrity rules:**
- Edges are unique per (type, src, dst, context).
- Self-loops are rejected.
- Foreign keys cascade from entities to nodes to edges to evidence.
- Traversal indexes exist on (src, type), (dst, type) and context.
- `graph_edge_evidence` holds one row per supporting source: evidence type, source record, confidence, evidence text, extraction method, created and updated timestamps.

**Other schema changes:**
- `entity_identifiers` (ROR, vocabulary codes).
- `name_key` columns with partial unique indexes.
- Author-provenance deduplication.
- The four unused legacy relationship tables (`authored_by`, `discusses`, `uses_method`, `uses_dataset`) are copied into typed edges with `legacy` evidence, then dropped.

## 4. Graph construction (T3)

`GraphBuilder.ingest(PaperRecord)` resolves the paper, its authors (through `AuthorDAL.resolve`), affiliations, concepts, methods, datasets and references, and writes typed edges with evidence.

**Idempotency.** Re-ingesting the same record changes no counts; this is tested on ten tables.

**Same-paper rule.** One rule was added to author resolution: an unidentified author whose normalised name already appears on **the same paper** is the same person. Without it, re-reading a paper, or reading it from a second source, duplicated its authors. Names on different papers still never link.

**Missing data produces nothing:**
- An author without an affiliation gets no `AFFILIATED_WITH` edge.
- A reference without any identifier is skipped and counted.
- A record with neither title nor identifier is rejected.
- An invalid ORCID is dropped with a warning, never attached.

**Fixed during verification.** Europe PMC reference lists give PMIDs and Crossref's give DOIs. Live testing showed the same cited work becoming two stubs, which doubled a paper's reference count. `add_crosswalk_identifiers` now looks up the DOI for each PMID from Europe PMC's own records in one batched request per 50 references. Re-tested live: 46 of 46 references resolved to single papers, each `CITES` edge carrying evidence from both providers.

## 5. Traversal (T4) and analytics (T7)

All walks are recursive CTEs with a depth bound and `UNION` over (node, depth) for cycle safety. A hard cap of 50,000 generated rows applies, plus node limits; truncation is reported.

| Query | Bounds |
|---|---|
| Neighbourhood from one or more seeds, with edge- and node-type filters | depth ≤ 3, ≤ 400 nodes |
| Citation walk: `references`, `cited_by` or `both` | depth ≤ 2 |
| Connection between two entities (shortest path with its edges; path-string cycle check) | depth ≤ 4 |
| Related papers: shared concept, method, dataset or author, bibliographic coupling, co-citation, direct citation. Each signal is counted separately; computed, never stored as `RELATED_TO` | ≤ 100 |
| Author network: papers, co-authors with shared-paper counts, per-paper affiliations | ≤ 400 |
| Concept overview: papers, co-occurring concepts, methods, datasets | ≤ 200 |
| Statistics: node and edge counts by type, evidence-type distribution, most-connected nodes, most cited within the graph, review-queue sizes, `provenance` labels | top ≤ 50 |

**Citation counts.** Graph counts are labelled **calculated**. Provider citation counts are shown separately as **external** with the provider's name, and are never added into graph statistics.

## 6. API (T5) — `/api/graph`

| Method and path | Purpose |
|---|---|
| `GET /schema` | Node types, edge types and endpoint rules |
| `GET /stats?top=` | Analytics (calculated) |
| `GET /search?q=&types=` | Entity search by label |
| `GET /overview?limit=` | Best-connected papers and their neighbours |
| `GET /nodes/{id}` | Details, identifiers, provenance, degree per type, external vs calculated citation counts, unreviewed possible duplicates |
| `GET /nodes/{id}/edges?direction=&types=&limit=&offset=` | Relationships with full evidence; paginated |
| `GET /neighborhood?seed=&depth=&edge_types=&node_types=&limit=` | Bounded neighbourhood |
| `GET /papers/{id}/citations?direction=&depth=` | Citation network |
| `GET /papers/{id}/related` | Computed related papers |
| `GET /authors/{id}/network` | Author network |
| `GET /concepts/{id}` | Concept exploration |
| `GET /connection?source=&target=&max_depth=` | Shortest connection |
| `GET /identity-candidates?kind=papers\|authors` | Read-only review queue |
| `POST /ingest/search` | Live search, then graph construction (reports failed sources; 502 if all fail) |
| `POST /ingest/records` | Validated record ingestion with per-record errors |
| `POST /papers/{id}/citations/fetch` | Europe PMC and Crossref links, with per-provider status (`ok` / `unavailable` / `not_applicable`) |

**Status codes:**
- 404 for an unknown node.
- 422 for a malformed node ID, the wrong node type for a typed endpoint, out-of-range limits or depths, unknown edge or node types, or identical source and target.
- 502 when no source responds.

Existing endpoints (`/health`, `/api/search`, `/api/similar`, `/api/lab`, `/api/diagnostics`) are covered by regression tests that use mocked providers.

## 7. Visualisation (T6) — "Knowledge graph" tab

**Rendering and layout:**
- Cytoscape.js 3.35.1 (ships its own TypeScript types).
- The tab is lazy-loaded, so the search page's bundle did not grow: 172 kB main, plus a 478 kB graph chunk loaded on first use.
- Six node types are distinguished by **colour and shape**: paper rectangle, author circle, institution hexagon, concept diamond, methodology triangle, dataset barrel.
- Reference-only papers are hollow, with a dashed outline.

**Edges:**
- Edges are labelled, with labels hidden when zoomed out to limit clutter.
- Citations are solid rust arrows from the citing paper to the cited paper.
- Mention-only edges are dashed; symmetric types have no arrowhead.

**Interaction:**
- Zoom and pan.
- Click to select, which highlights the neighbourhood and opens the details panel.
- Double-click or "Expand neighbours" to grow the graph.
- Node-type and relationship-type filters with counts.
- Entity search.
- "Add papers from a live search" (build from sources).
- "Citation network", "Fetch citations from providers" and "Related papers" actions.
- A legend.
- Loading, empty, all-filtered and error states.

**Details panel:**
- Identifiers with links.
- Provenance.
- Calculated and external citation counts, labelled as such.
- Relationships grouped by type and direction, with each evidence source.
- A "possible duplicate, kept separate pending review" notice when applicable.

**Data:** only the real API is used; there is no demo data.

## 8. Persistence (T8)

**Database path:**
- Default: `backend/data/neurir_research.db`, resolved from the code's location, so it is the same file whichever directory uvicorn starts in. Previously it was relative to the working directory.
- `NEURIR_DB_PATH` overrides it; an empty value means the default.
- `backend/data/` is gitignored.

**Docker:**
- `docker-compose.yml` sets `NEURIR_DB_PATH=/app/data/neurir_research.db` and mounts the named volume `neurir-data` at `/app/data`.
- The Dockerfile declares the volume.
- `.dockerignore` files keep local databases, caches, tests and `.env` out of the images.

**Migrations** run on every API start; the persistence test restarts the API and finds the data intact.

## 9. Test results (executed 2026-12-16)

| Suite | Result |
|---|---|
| Backend `pytest backend/tests` (Python 3.12.7) | **137 passed**, 1 warning (Starlette deprecation in the installed TestClient, not project code) |
| — `test_paper_identity.py` | 36 |
| — `test_graph.py` (schema, builder, traversal) | 27 |
| — `test_graph_api.py` (endpoints, validation, regression, mocked providers, crosswalk) | 21 |
| — `test_migrations.py` (2 assertions updated for the dropped legacy tables) | 21 |
| — `test_author_identity.py` / `test_database.py` / `test_retrieval.py` / `test_persistence.py` | 16 / 5 / 9 / 2 |
| Frontend `npm test` (Vitest 2.1.9, pure graph model) | **4 passed** |
| Frontend `npm run build` (`tsc -b && vite build`) | Exit 0, no warnings |

**Mutation checks.** Each safety rule was broken on purpose and the suite was re-run. Every mutation was caught:
- merging papers by title;
- accepting site-root URLs as identifiers;
- removing symmetric-edge ordering;
- removing the same-paper author rule;
- overwriting stored values;
- removing the PMID→DOI crosswalk.

**Manual browser check against the real API and live sources** (desktop, and 768 px tablet widths):
- Built a graph from a live search: 30 papers, 173 relationships. The Europe PMC timeout was shown as an unavailable source.
- Selection, details, filters, entity search, expansion, wheel zoom and related papers all worked.
- Citation fetch: Crossref returned 84 references; 35 were linked and 49 without identifiers were skipped and reported.
- Mention-only methodology edges showed as dashed and labelled "use not verified".
- The duplicate-title notice appeared.

**Defects found in the browser and fixed:**
- Wheel zoom was sluggish because of a custom sensitivity setting.
- Small graphs were over-zoomed when fitted.
- The type chip in search results was stretched.
- The details panel crashed on an older API response.
- Cytoscape errors appeared after leaving the tab mid-layout. After the fix, five rapid tab switches produced none.

## 10. Limitations

- **Docker was not run.** Neither Docker nor Podman is installed on this machine. `docker-compose.yml` was validated by parsing only, so the volume behaviour is unverified in a container.
- **Europe PMC was intermittently unavailable** during the session: HTTP 503 on every endpoint, several times. The app reports this as an unavailable source. Europe PMC parsing was verified live once the service recovered.
- **Institutions are exact affiliation strings.**
  - "Dept. of X, University Y, City" and "University Y" are different nodes.
  - Providers rarely supply ROR IDs, and no ROR lookup is performed.
- **Concepts come only from provider metadata:** arXiv categories, MeSH and author keywords. Crossref supplies none, so Crossref-only papers have no concept edges.
- **Methods and datasets are gazetteer mentions** (26 methods, 24 datasets). They are mentions, not verified use. Phase 4 extraction is the intended producer of verified edges.
- **No automatic producer for `RELATED_TO`, `EXTENDS` or `CONTRADICTS`.** The builder supports evidence-backed assertions, but there is no HTTP endpoint for them yet.
- **The identity review queue is read-only.**
  - There is no API to mark candidates `same_work` or `different_works`, and no merge tool.
  - Stubs created before the crosswalk existed are not repaired automatically.
- **Citation links are fetched per paper on demand**, not during ingestion.
  - arXiv has no citation API.
  - Crossref returns only publisher-deposited open references.
  - Europe PMC lists are read as one page of up to 1,000 entries.
- **Same-paper author rule.** Two distinct co-authors with identical normalised names on the same paper would become one author node.
- **Scale.** Entity search uses `LIKE`, not full-text search. Traversal was tested on small graphs and on a live graph of about 180 papers; it was not benchmarked at scale.
- **Frontend tests** cover the pure graph model only; there are no automated end-to-end UI tests.
- **No downgrade path.** 0.7.0 drops the legacy relationship tables after copying them.

## 11. Run instructions

The two server commands run in separate terminals, from the repository root.

```bash
pip install -r backend/requirements.txt
```

```bash
PYTHONPATH=backend python -m uvicorn app.main:app --port 8000
```

```bash
cd frontend && npm ci && npm run dev
```

Then open http://localhost:5173 → **Knowledge graph** → "Add papers from a live search". To run the checks:

```bash
PYTHONPATH=backend python -m pytest backend/tests -q
```

```bash
cd frontend && npm test && npm run build
```

```bash
docker compose up --build
```

The last command is untested here (Docker is not installed); its database persists in the volume `neurir-data`.
