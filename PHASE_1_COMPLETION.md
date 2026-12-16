# PHASE 1: FOUNDATION - COMPLETION REPORT

**Date:** 2026-12-16  
**Branch:** feature/neurir-2.0-research-intelligence  
**Commit:** 058049e  
**Status:** ✅ COMPLETE

## Overview
Phase 1 established the persistent data layer for NeurIR 2.0, moving from a stateless API to a database-backed system that enables all subsequent research intelligence features.

## Deliverables

### 1. Database Infrastructure ✅
- **SQLite Connection Manager** (`backend/app/database/connection.py`)
  - Context manager for safe connection handling
  - Write-ahead logging (WAL) mode for concurrency
  - Foreign key enforcement
  - Configuration via `NEURIR_DB_PATH` environment variable
  - Default: `neurir_research.db`

- **Migration System** (`backend/app/database/migrations.py`)
  - Version-based migration tracking
  - Four migration versions implemented (0.1.0 → 0.4.0)
  - Migrations run on startup **only when the database is new** (see Known Defects)
  - On failure the connection is rolled back, but SQLite DDL is not fully transactional here, so a partially applied migration may not be undone

### 2. Database Schema ✅

**Core Entities (v0.1.0):**
- `papers` - Full paper records (id, title, abstract, url, doi, year, venue, source)
- `authors` - Author profiles (name, ORCID, normalized_name)
- `institutions` - Institution records (name, ROR ID, country)
- `concepts` - Research concepts (label, source, description)
- `methodologies` - Research methodologies (name, description)
- `datasets` - Research datasets (name, url, description)

**Relationships (v0.2.0):**
- `authored_by` - Paper-author relationships
- `discusses` - Paper-concept relationships with confidence
- `uses_method` - Paper-methodology relationships
- `uses_dataset` - Paper-dataset relationships

**Extraction & Evaluation (v0.3.0-0.4.0):**
- `extracted_information` - Structured research info (question, methodology, findings, limitations)
- `benchmark_datasets` - Benchmark definitions
- `experiments` - Experiment runs with results and metrics

### 3. Data Access Layer (DAL) ✅

Implemented in `backend/app/database/models.py`:

**PaperDAL:**
- `create(conn, paper_data)` - Create new paper
- `get(conn, paper_id)` - Retrieve paper
- `find_by_doi()` - Deduplication via DOI
- `find_by_url()` - Deduplication via URL
- `count()` - Total paper count

**AuthorDAL:**
- `create_or_get(conn, name, orcid)` - Create or retrieve with deduplication
- Prioritizes ORCID for entity resolution

**ConceptDAL:**
- `create_or_get(conn, label, source)` - Create or retrieve concepts
- Prevents concept duplication

**ExtractionDAL:**
- `create_or_update()` - Store/update extracted research information
- `get()` - Retrieve extractions with parsed JSON

**RelationshipDAL:**
- `add_discusses()` - Add concept relationships
- `get_paper_concepts()` - Retrieve paper's concepts

### 4. API Integration ✅

Updated `backend/app/main.py`:
- Added database initialization in FastAPI lifespan (startup hook)
- Updated version to 2.0.0
- Enhanced `/api/diagnostics` to report:
  - Database path
  - Schema version

### 5. Testing ✅

**New Tests** (`backend/tests/test_database.py` - 5 tests):
1. ✅ Database initialization
2. ✅ Paper creation and retrieval
3. ✅ Author deduplication via ORCID
4. ✅ Extraction creation and retrieval
5. ✅ Paper counting

**Existing Tests** (preserved - 9 tests):
1. ✅ Lexical retrieval preferences
2. ✅ Evidence selection logic
3. ✅ Query term auditing
4. ✅ Ranker comparison
5. ✅ Neural model mocking
6. ✅ Cosine similarity
7. ✅ Ollama batching
8. ✅ Dense score selection
9. ✅ All passing

**Total: 14/14 tests passing ✅**

## Technical Decisions

### Why SQLite?
- Local-first, no external infrastructure required
- Supports schema evolution with migrations
- Fast enough for research prototyping
- File-based for reproducibility and version control friendliness

### Why WAL Mode?
- Better concurrency for read-heavy workloads
- Faster writes
- Recovery-safe

### Why Context Manager Pattern?
- Ensures connection cleanup
- Automatic commit on success, rollback on error
- Prevents resource leaks

### Why DAL Abstraction?
- Separates data access from business logic
- Makes testing easier (can mock DALs)
- Enables future ORM migration if needed

## Backward Compatibility ✅

- ✅ All existing API endpoints functional
- ✅ Existing tests all passing
- ✅ No changes to public schemas
- ⚠️ The API now calls `init_db()` at startup, so the database path must be writable or startup fails. Retrieval itself does not read or write the database.
- ✅ Live API calls still work

## What This Enables

**Phase 2: Knowledge Graph**
- Builds on PaperDAL, AuthorDAL, ConceptDAL
- Uses Relationships schema
- Queries papers, concepts, authors from persistent storage

**Phase 3: Adaptive Retrieval**
- Stores query understanding results in database
- Tracks query expansions
- Enables user history

**Phase 4: Research Intelligence**
- Leverages ExtractionDAL
- Stores structured research information
- Enables cross-paper comparison

**Phase 5: Research Evolution**
- Queries methodologies and concepts over time
- Aggregates findings from extracted_information
- Analyzes trend data

**Phase 6: Self-Evaluation**
- Stores benchmark_datasets
- Tracks experiments with full metrics
- Enables reproducible evaluation

## Known Limitations

1. **No data ingestion yet** - Database schema exists but no papers are populated
2. **No relationship ingestion** - Graph is empty
3. **No extraction automation** - manual insertion only
4. **Limited query optimization** - SQLite is acceptable for research scale
5. **No multi-database support** - hardcoded to SQLite (by design)

## Known Defects (verified 2026-12-16 against a temporary database)

1. **`init_db()` returns early on an existing database.** Migrations added later are never applied to it. Verified: a probe migration 0.5.0 registered after the initial init stayed unapplied, and the version remained 0.4.0.
2. **Migration versions are sorted as strings.** `"0.10.0"` sorts before `"0.2.0"`.
3. **`AuthorDAL.create_or_get` merges authors on exact name when ORCID is absent.** Two different people named "Wei Zhang" become one node, which violates the entity-resolution requirement.
4. `PaperDAL.create` performs no deduplication itself. A repeated URL or DOI raises `IntegrityError`. Paper IDs are random UUIDs rather than stable identifiers (DOI, arXiv ID, PMID).
5. `get_schema_version` is defined in both `connection.py` and `migrations.py`.
6. The `temp_db` test fixture sets `NEURIR_DB_PATH` and never restores it.
7. `.env.example` does not document `NEURIR_DB_PATH`.

## Schema gaps Phase 2 must address

- Missing relationships: no `cites`, `affiliated_with`, `RELATED_TO`, `EXTENDS` or `BUILDS_ON` tables, and no generic typed-edge table with provenance.
- Missing identifiers: no `arxiv_id` or `pmid` columns. Concepts and methodologies match labels case-sensitively and have no normalised key.
- No unknown/missing state: absent information cannot be distinguished from a negative.
- Extraction storage is one text field per attribute, with a single `evidence_snippets` JSON blob. There is no per-claim evidence record (paper, source URL, span, method, support status).
- `experiments` does not record dataset version, model version or hardware, all of which the Phase 6 spec requires.

## Files Modified/Created

**Created:**
- `backend/app/database/__init__.py`
- `backend/app/database/connection.py`
- `backend/app/database/migrations.py`
- `backend/app/database/models.py`
- `backend/tests/conftest.py`
- `backend/tests/test_database.py`
- `PHASE_1_COMPLETION.md` (this file)
- `PHASE_0_AUDIT.md` (recreated during repository recovery; the original was lost before it was committed)

**Modified:**
- `backend/app/main.py` - Added database initialization

**Preserved:**
- All existing functionality
- All existing tests
- All existing API contracts

## Next Steps: Phase 2 - Knowledge Graph

The database foundation is in place. Phase 2 will implement:

1. Graph builder module to extract entities from papers
2. Entity resolution to prevent duplicates
3. Graph queries and traversal
4. Graph visualization endpoints
5. Frontend Knowledge Graph explorer
6. Integration with existing search results

**Estimated completion:** When next session resumes on Phase 2

## Git Status

- Branch: `feature/neurir-2.0-research-intelligence`, based on `main` (`2ba69ef`).
- Phase 1 code commit: `058049e`. Documentation commits: `e2ef981`, `80783a4`, and the recovery cleanup commit.
- Permanent repository: `~/Desktop/NeurIR/neurir/`. Git history was recovered there from the original working copy.

---

**Phase 1 Status:** Implemented and tested (14/14 tests pass). Known defects 1–3 must be fixed before Phase 2 builds on this layer.
