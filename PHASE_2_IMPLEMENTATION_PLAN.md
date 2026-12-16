# Phase 2 — Scientific Knowledge Graph: Implementation Plan

**Base commit:** `fc1e15f` (Phase 1.1). **Branch:** `feature/neurir-2.0-research-intelligence`.

## 1. Existing architecture (audited)

| Area | State at `fc1e15f` | Consequence for Phase 2 |
|---|---|---|
| Retrieval (`main.py`, `sources.py`, `retrieval.py`) | Live arXiv, Europe PMC and Crossref search. The source fan-out is copy-pasted in `/api/search`, `/api/similar` and `/api/lab`. | Extract one `fetch_candidates` helper and reuse it for graph ingestion. Add API regression tests first. |
| Source parsing | `Paper.authors` holds plain strings. arXiv categories and DOI are discarded. Europe PMC already requests `resultType=core` but drops ORCIDs, affiliations, MeSH and keywords. Crossref drops ORCIDs and affiliations. | Keep the structured data in additive `Paper` fields (`external_ids`, `author_details`, `subjects`). Existing fields are unchanged. |
| Placeholders | Records without identifiers get generic URLs (`https://europepmc.org/`, `https://search.crossref.org/`) and placeholder titles. | These must never be used as identifiers or titles in the graph, or unrelated papers would merge. |
| Persistence | SQLite migrations 0.1.0–0.5.0. `papers.url` and `papers.doi` are `UNIQUE`; paper IDs are random UUIDs. Legacy relationship tables `authored_by`, `discusses`, `uses_method`, `uses_dataset` are unused by any code. | The `papers` table must be rebuilt (the uniqueness lives on in `paper_identifiers`). The legacy relationships move into the typed edge table. |
| Author identity | `AuthorDAL.resolve`: identifier-only linking, with provenance and review candidates. | It is reused. It gains one narrow rule: **same paper + compatible name** links an author, so re-ingesting a paper or reading it from a second source does not duplicate its authors. |
| Frontend | One `App.tsx` with five tabs, CSS design tokens (`--ink`, `--rust`, `--olive`, …) and no graph library. | Add a tab whose components and API client live in their own modules. |
| Docker | No volume, and the database path is relative to the working directory. | Use a fixed default path (`backend/data/`) and a named volume. |

## 2. Proposed graph architecture

```mermaid
flowchart LR
  SRC[arXiv / Europe PMC / Crossref] -->|search| FC[fetch_candidates]
  FC --> AD[adapters: Paper → GraphPaperRecord]
  API2[POST /api/graph/ingest/records] --> B
  AD --> B[GraphBuilder.ingest]
  B --> PR[PaperDAL.resolve<br/>DOI · arXiv · PMID · PMCID · URL]
  B --> AR[AuthorDAL.resolve<br/>ORCID · source IDs · paper context]
  B --> ER[entity resolution<br/>institutions · concepts · methods · datasets]
  B --> GE[GraphEdgeDAL.upsert<br/>edge + evidence]
  CIT[Crossref / Europe PMC references & citations] --> B
  GE --> DB[(SQLite: graph_nodes · graph_edges · graph_edge_evidence)]
  DB --> Q[queries: neighborhood · connection · related · stats]
  Q --> R[/api/graph/*/]
  R --> UI[React + Cytoscape explorer]
```

## 3. Entity types

| Node type | Table | Identity (strongest first) |
|---|---|---|
| `paper` | `papers` | DOI (case-insensitive, URL prefixes removed) → PMID → PMCID → arXiv ID (version dropped) → source-specific ID → canonical URL. **Title is never used to link papers**; matching titles create review candidates only. |
| `author` | `authors` | ORCID (checksum) → source IDs → same-paper context. Names alone never link. |
| `institution` | `institutions` | ROR ID → exact normalised affiliation string. |
| `concept` | `concepts` | Vocabulary code (e.g. `arxiv_category:cs.CL`) → exact normalised label. |
| `methodology` | `methodologies` | Gazetteer canonical name → exact normalised name. |
| `dataset` | `datasets` | Gazetteer canonical name → exact normalised name. |

Node IDs are typed (`paper:<uuid>`). Every entity row gets exactly one `graph_nodes` row, maintained by SQLite triggers.

## 4. Relationship types (direction is source → target)

| Edge | From → To | Produced by |
|---|---|---|
| `CITES` | paper → paper | The citing paper's reference list (Crossref `/works/{doi}`, Europe PMC `/references`) or Europe PMC `/citations` |
| `AUTHORED_BY` | paper → author | Source author lists (attribute: `position`) |
| `AFFILIATED_WITH` | author → institution, **scoped to a paper** | The affiliation as printed on that paper (`context_paper_id`) |
| `USES_METHODOLOGY` | paper → methodology | Explicit input, or a gazetteer match in the abstract (`evidence_type=text_mention`, shown as "mentioned, use not verified") |
| `USES_DATASET` | paper → dataset | Same as above |
| `STUDIES_CONCEPT` | paper → concept | Source subject metadata: arXiv categories, MeSH headings, author keywords |
| `RELATED_TO` | paper ↔ paper (stored in canonical order) | Explicit assertion with evidence text only |
| `EXTENDS` | paper → paper | Explicit assertion with evidence text only |
| `CONTRADICTS` | paper ↔ paper (stored in canonical order) | Explicit assertion with evidence text only |

There is no automatic producer for `RELATED_TO`, `EXTENDS` or `CONTRADICTS`. Inferring them without evidence would fabricate relationships; Phase 4 extraction is the intended producer. "Related papers" is therefore a computed query (shared concepts, methods, datasets and references) and is not stored as `RELATED_TO`.

## 5. Database changes

- **0.6.0 Paper identity.** Rebuild `papers` using SQLite's documented 12-step procedure, with foreign keys off for that one migration and a `foreign_key_check` before commit.
  - `url` and `doi` become non-unique and `title` becomes nullable (for reference-only papers).
  - New columns: `normalized_title`, `record_status` (`complete` or `reference_only`).
  - New tables: `paper_identifiers`, `paper_provenance` (which also carries the source's external citation count), `paper_identity_candidates`.
  - Existing rows are backfilled. Legacy collisions are flagged, not merged.
- **0.7.0 Graph.**
  - `graph_nodes` with insert, update and delete triggers on all six entity tables.
  - `edge_type_rules` plus a validation trigger that checks edge endpoint types.
  - `graph_edges`: a unique index on `(type, src, dst, context)`; a check that `AFFILIATED_WITH` has a context paper; canonical ordering for symmetric types; traversal indexes.
  - `graph_edge_evidence`: several sources per edge, with evidence type, confidence, evidence text, extraction method and timestamps.
  - `entity_identifiers`; `name_key` columns for institutions, concepts, methodologies and datasets; author-provenance de-duplication.
  - The legacy relationship tables are copied into edges and then dropped.

## 6. API endpoints (`/api/graph`)

| Endpoint | Purpose |
|---|---|
| `GET /stats` | Counts per node type, edges per type and per evidence type, most-connected nodes, most-cited papers within the graph. Each is labelled "calculated". |
| `GET /search` | Find entities by label and type. |
| `GET /nodes/{id}` | Entity details, identifiers, provenance, degree per edge type, and external citation counts labelled "external". |
| `GET /nodes/{id}/edges` | Typed relationships with evidence. Filters: direction and type. Paginated. |
| `GET /neighborhood` | Bounded traversal from one or more seed nodes (depth ≤ 3, ≤ 400 nodes). Recursive CTE. |
| `GET /papers/{id}/citations` | References and citing papers, depth ≤ 2. |
| `GET /papers/{id}/related` | Computed related papers with the signal breakdown. |
| `GET /authors/{id}/network` | Papers, co-authors and per-paper affiliations. |
| `GET /concepts/{id}` | Papers, co-occurring concepts, and methodologies used. |
| `GET /connection` | Shortest connection between two entities (BFS, depth ≤ 4). |
| `GET /identity-candidates` | Read-only review queue (papers and authors). |
| `POST /ingest/search` | Run the existing literature search and ingest its results. |
| `POST /ingest/records` | Ingest normalised records (programmatic use). |
| `POST /papers/{id}/citations/fetch` | Fetch references and citations from Crossref and Europe PMC, and create `CITES` edges. |

## 7. Frontend components

`src/graph/`:
- `api.ts`: typed client.
- `types.ts`.
- `graphModel.ts`: pure merge, filter and convert-to-elements functions, unit-tested.
- `GraphCanvas.tsx`: Cytoscape.js with zoom and pan, shapes and colours per type, labelled directed edges, a distinct style for citations.
- `KnowledgeGraph.tsx`: entity search, build-from-search form, type filters, detail panel with expand, citation fetch and related papers, legend, stats, and loading, empty and error states.

Cytoscape.js was chosen because it supports labelled directed edges, zoom and pan, and the CoSE layout, and stays usable with several hundred elements. It ships its own TypeScript types. No graph library existed before.

## 8. Testing strategy

All backend tests use temporary SQLite databases.
- **Identifier normalisation:** DOI case and prefixes, arXiv versions and old-style IDs, PMID/PMCID, URL canonicalisation, placeholder URLs.
- **Paper resolution:** duplicates, cross-source records, conflicting identifiers, missing identifiers, matching titles (candidates only), reference-only upgrade, provenance.
- **Migrations:** 0.6.0 rebuild preserves rows and foreign keys; legacy relationships survive as edges.
- **Graph:** entity resolution, edge type rules, deduplication, symmetric ordering, citation direction, affiliation scoping, multiple evidence sources per edge, idempotent re-ingestion, missing metadata.
- **Traversal:** depth limits, cycles, node limits, connection paths, related papers, author network.
- **API:** every endpoint, including 404 and 422, ingestion with mocked sources, regression on `/api/search` and `/api/lab`.
- **Frontend:** Vitest on the pure graph model, `tsc -b`, `vite build`, and a manual check in a browser against the real backend.
