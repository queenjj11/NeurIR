# NeurIR

**Scientific literature search with inspectable ranking and a local knowledge graph.**

NeurIR is a research prototype. It searches arXiv, Europe PMC (PubMed) and Crossref live, ranks the results with
lexical and neural retrieval, explains every rank, and stores papers you collect in a local knowledge graph of
authors, institutions, concepts and citations. Its retrieval components are evaluated on two public BEIR benchmarks
(SciFact and NFCorpus) with validation-only tuning and one run on each test set.

---

## 1. What NeurIR does

- **Literature search** over three public sources at once, with source and year filters.
- **Adaptive retrieval** (default): interprets the query (DOI, PMID, arXiv ID, exact title, author, comparison,
  definition, dataset, recency, citation or open topic) and picks a retrieval strategy for it.
- **Classic hybrid retrieval**: the original fixed pipeline (BM25, optional dense embeddings and cross-encoder,
  reciprocal rank fusion), kept for comparison.
- **Ranking explanations**: for every result, the lexical rank and score, the semantic rank and cosine, graph
  signals, fusion contributions and, when used, the cross-encoder score and how far it moved the paper.
- **Optional reranking** with a cross-encoder, including the biomedical **MedCPT** model.
- **Knowledge graph**: build a local graph from a live search, then search entities, open paper details, expand
  neighbours, see related papers, fetch citations and find paths between nodes.
- **Find similar papers** from a pasted title or abstract, a **neural ranking lab** that compares rankers side by
  side, an **efficiency report**, and a **system & evaluation** page.
- **Degraded mode**: when a source, a model or the graph is unavailable, search continues with what remains and the
  response says what was skipped and why.

## 2. The problem it addresses

Keyword search misses papers that use different terminology. Neural search finds them but is hard to inspect,
and a single fixed pipeline treats a DOI lookup like an open research question. NeurIR combines lexical and
semantic retrieval, chooses how to search from what the query asks for, and shows the evidence behind each rank,
so a researcher can judge results rather than trust a score. The knowledge graph keeps the papers a researcher
collects, with the provenance of every relationship.

## 3. Architecture

```mermaid
flowchart LR
    UI["React + Vite UI<br/>search · graph · lab"] -->|HTTP JSON| API["FastAPI backend"]
    API --> SRC["Live sources<br/>arXiv · Europe PMC · Crossref"]
    API --> ADP["Adaptive pipeline<br/>understanding → strategy → retrieval → fusion → optional rerank"]
    API --> CLS["Classic hybrid pipeline"]
    API --> KG["Knowledge graph<br/>(SQLite, migrations 0.1.0 → 0.8.0)"]
    ADP --> MOD["Optional models<br/>bge-small · MiniLM · MedCPT"]
    ADP <--> KG
```

| Part | Location |
|---|---|
| API entry point, classic search, similar papers, lab, diagnostics | `backend/app/main.py`, `retrieval.py`, `sources.py` |
| Adaptive retrieval (`/api/adaptive/*`) | `backend/app/adaptive/` |
| Knowledge graph (`/api/graph/*`) | `backend/app/graph/`, `backend/app/database.py`, `backend/app/migrations/` |
| Frontend | `frontend/src/` (`App.tsx`, `adaptive/`, `graph/`) |
| Benchmarks and routing evaluation | `eval/benchmark/`, `eval/routing/`, results in `eval/results/` |
| Fine-tuning scripts (not used by the app) | `experiments/` |

## 4. Main features and where to find them

| Feature | UI | API |
|---|---|---|
| Adaptive search with explanations | Literature search → Retrieval: Adaptive | `GET /api/adaptive/search` |
| Classic hybrid search | Literature search → Retrieval: Classic hybrid | `GET /api/search` |
| Optional reranking | "Rerank top results (slower)" | `rerank=true` |
| Query interpretation only | Shown above adaptive results | `GET /api/adaptive/interpret` |
| Knowledge graph | Knowledge graph tab | `/api/graph/ingest/search`, `/search`, `/nodes/{id}`, `/neighborhood`, `/papers/{id}/related`, `/papers/{id}/citations[/fetch]`, `/connection` |
| Similar papers | Find similar papers | `POST /api/similar` |
| Ranking lab | Neural ranking lab | `GET /api/lab` |
| Health, models, schema version | System & evaluation | `GET /health`, `/api/diagnostics`, `/api/adaptive/status` |

Interactive API documentation is at `http://localhost:8000/docs` when the backend runs.

## 5. Technologies and models

- **Backend**: Python 3.12 (tested with 3.12.7), FastAPI, Uvicorn, HTTPX, Pydantic, SQLite (WAL mode).
- **Frontend**: React 18, TypeScript, Vite 5, Cytoscape.js; tests with Vitest. Node.js 20 or newer.
- **Optional neural stack** (`backend/requirements-neural.txt`): sentence-transformers 5.x with PyTorch, and hnswlib.
  Verified with torch 2.14.0, transformers 5.27.1, sentence-transformers 5.7.0.

| Model | Role | Revision | Licence | Default? |
|---|---|---|---|---|
| `BAAI/bge-small-en-v1.5` | Adaptive dense retrieval | `5c38ec7c…` | MIT | Yes, when the neural stack is installed |
| `cross-encoder/ms-marco-MiniLM-L-6-v2` | Reranker when reranking is requested | `233902d2…` (benchmarks) | Apache-2.0 | Only on request |
| `ncbi/MedCPT-Cross-Encoder` | Biomedical reranker | `71caf65d4927987813984f54c284405a13fcca49` (pinned in code) | Public domain (NCBI/NLM) | Only on request, with `NEURIR_ADAPTIVE_CROSS_ENCODER_MODEL` |
| `nomic-embed-text` via Ollama | Classic-mode dense retrieval | — | Apache-2.0 | Only if Ollama runs |

Models download from Hugging Face on first use and are cached outside the repository. Nothing is downloaded by
the base install. No API keys are needed.

## 6. How retrieval works

**Adaptive retrieval** (`backend/app/adaptive/`):

1. **Candidates.** The query is sent to the selected sources (30 per source). A DOI, PMID or arXiv ID is also
   fetched directly by identifier. Papers stored in the knowledge graph join the candidate set, deduplicated by
   identifier.
2. **Understanding.** Rule-based parsing detects identifiers, quoted or exact titles, authors, years, acronyms,
   methods and datasets, and assigns one of nine intents.
3. **Strategy.** The intent selects a strategy (`identifier_lookup`, `known_item`, `author`, `comparative`,
   `semantic`, `structured`, `hybrid_technical`, `citation`, `hybrid_default`), which sets list weights, query
   expansion and graph use.
4. **Retrieval.** BM25F over title, abstract and metadata; dense cosine similarity with bge-small (exact search by
   default); exact identifier, title and author lookups; graph signals in targeted strategies.
5. **Fusion.** Topical strategies use min-max-normalised score fusion (CombSUM). Identifier, title and author
   lookups use weighted reciprocal rank fusion (RRF), because their lists give every hit the same score.
6. **Optional reranking.** On request, a cross-encoder reorders the top 50. It is off by default because it adds
   seconds per query.

Each response records the stages run, their timings, the models and revisions, and every fallback
(`dense_unavailable:…`, `rerank_unavailable:…`, `source_unavailable:…`).

**Classic hybrid** (`backend/app/retrieval.py`) ranks with BM25 plus a coverage score, optional dense embeddings
(Ollama or sentence-transformers) and an optional cross-encoder, and fuses the lists with RRF (k = 60).

## 7. How the knowledge graph works

- **Nodes**: papers, authors, institutions, concepts, methodologies and datasets.
- **Relationships**: cites, authored by, affiliated with, studies, uses method, uses dataset, plus asserted relations
  (related to, extends, contradicts) that the schema supports but nothing produces yet.
- **Building**: "Build graph" runs a live search and stores the records. Papers are merged only through shared
  identifiers (DOI, PMID, PMCID, arXiv ID); uncertain matches go to a review queue, never to an automatic merge.
- **Provenance**: every relationship records the source that reported it. Concepts come from provider metadata.
  Methods and datasets are gazetteer mentions in abstracts and are marked unverified (dashed in the UI).
- **Citations** are fetched on demand per paper from Europe PMC and Crossref. arXiv has no citation API.
- **Exploration**: neighbourhood expansion, related papers by shared neighbours, citation networks, paths between nodes.
- **Storage**: SQLite at `backend/data/neurir_research.db` by default (`NEURIR_DB_PATH` to change it). Every API start
  applies pending migrations. The current schema is 0.8.0.

## 8. Install and run

Requirements: Git, Python 3.12, Node.js 20+ and npm. Commands are for macOS or Linux. On Windows, use
`setup-windows.ps1` (see `PYTHON-COMPATIBILITY.md`) and `.venv\Scripts\python.exe` in place of `.venv/bin/python`.

```bash
git clone https://github.com/queenjj11/NeurIR.git
cd NeurIR
git checkout feature/neurir-2.0-research-intelligence
```

**Backend.** The base install gives lexical search, the knowledge graph and every API endpoint:

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt
```

Optional: dense retrieval, reranking and HNSW (several GB, includes PyTorch):

```bash
.venv/bin/pip install -r backend/requirements-neural.txt
```

Optional configuration (see the comments in `.env.example`; no variable is required):

```bash
cp .env.example .env
set -a; source .env; set +a
```

Start the API. The database and its schema are created on first start:

```bash
cd backend && ../.venv/bin/python -m uvicorn app.main:app --port 8000
```

Check it at `http://localhost:8000/health` and `http://localhost:8000/api/diagnostics` (expect `schema_version`
`0.8.0`).

**Frontend.** In a second terminal, from the repository root:

```bash
cd frontend && npm ci && npm run dev
```

Open `http://localhost:5173`. The UI expects the API at `http://localhost:8000`; set `VITE_API_BASE` to change it.

**Optional: MedCPT reranking.** Download the model once while online:

```bash
.venv/bin/python -c "from sentence_transformers import CrossEncoder; CrossEncoder('ncbi/MedCPT-Cross-Encoder', revision='71caf65d4927987813984f54c284405a13fcca49', model_kwargs={'use_safetensors': False})"
```

Then start the API with `NEURIR_ADAPTIVE_CROSS_ENCODER_MODEL=ncbi/MedCPT-Cross-Encoder` (and `NEURIR_DEVICE=mps` on
Apple silicon, or `cuda`), and tick "Rerank top results" in the UI. If the model cannot be loaded, the search still
runs and reports `rerank_unavailable`.

**Docker.** `docker compose up --build` starts a lexical-only API and the UI, with the database in a named volume.
The Docker setup has not been run in this project's verification (no Docker on the test machine).

**What happens when something is missing**

| Missing | Behaviour |
|---|---|
| Neural packages or model weights | Adaptive search runs lexical-only and reports `dense_unavailable` / `rerank_unavailable` |
| One literature source fails | The other sources and stored papers are used; the UI names the failed source |
| All sources fail and the graph is empty | HTTP 502 naming each failed source |
| Nothing matches | HTTP 404, shown as "No results" |
| Backend not running | The UI shows "Could not reach the NeurIR API at …" |
| Ollama not running (classic mode) | Classic search falls back to lexical ranking and says so |
| Database cannot migrate | The API refuses to start and logs the failing migration |

**Tests**

```bash
PYTHONPATH=backend .venv/bin/python -m pytest backend/tests -q                 # unit and API tests
PYTHONPATH=backend NEURIR_RUN_NEURAL_TESTS=1 .venv/bin/python -m pytest backend/tests -q   # plus real models and hnswlib
cd frontend && npm test && npm run build
```

## 9. How to evaluate it

All benchmark code is in `eval/`. See `eval/README.md` for every script and command.

- **Data**: BEIR SciFact and NFCorpus, downloaded and checksum-verified into `eval/data/` (not committed), with the
  datasets' own relevance judgments. NeurIR creates no relevance labels.
- **Protocol**: choices are made on **validation** splits only (SciFact train, 809 queries; NFCorpus dev, 324),
  frozen in a committed file (`eval/results/phase3_1-frozen.json`, `phase3_2-frozen.json`), then each **test** split
  (SciFact 300, NFCorpus 323) is run once.
- **Statistics**: paired randomisation tests (10,000 permutations on test, seed 42) and 95% bootstrap intervals.
- **Routing**: a development suite (334 generated + 51 hand-written cases) that was used to build the rules, and
  an **independent** suite (410 generated + 48 hand-written = 458 cases) that was never used to change anything.

**Test-set results (nDCG@10)**

| System | SciFact | NFCorpus |
|---|---|---|
| BM25F | 0.702 | 0.327 |
| Dense (bge-small) | 0.708 | 0.342 |
| Hybrid, RRF | 0.724 | 0.363 |
| Hybrid, CombSUM | 0.744 | 0.365 |
| Adaptive, Phase 3.1 (RRF) | 0.731 | 0.354 |
| **Adaptive, current default** | **0.748** (vs hybrid RRF +0.024, p=0.0009) | 0.360 (vs hybrid RRF −0.003, p=0.48) |
| Adaptive + MedCPT rerank (opt-in) | **0.795** (vs adaptive +0.046, p=0.0002) | 0.364 (vs adaptive +0.005, p=0.51) |

- On SciFact, the adaptive default beats the RRF hybrid, but not the CombSUM hybrid (+0.005, p=0.23). The gain
  comes from score fusion; ablations of routing, expansion and strategy weights changed nothing significantly.
- On NFCorpus, no system differs significantly from the RRF hybrid.
- MedCPT's gain is established for SciFact only.
- Query routing on the independent suite reaches 0.557 intent accuracy and 0.490 routing accuracy, against 0.821
  and 0.809 on the in-sample development suite.

Full reports: `PHASE_3_COMPLETION.md`, `PHASE_3_1_COMPLETION.md`, `PHASE_3_2_COMPLETION.md`.

## 10. Known limitations

- **Two benchmarks, both biomedical or scientific claims.** Results may not transfer to other fields or query styles.
- **Query understanding is rule-based and English-only.** It generalises poorly to new phrasings, e.g. "pubmed N"
  (0/8) or "publications of X" (0/9) on the independent suite. Exact titles are still found by the title lookup.
- **MedCPT** is slow (about 3.6 s per query on an Apple M3 GPU, around 20 s on CPU, 3 GB memory) and helped only on
  SciFact. It was trained on PubMed search logs, so overlap with these PubMed-based benchmarks cannot be ruled out.
  Its scores pass through a sigmoid that saturates for strongly relevant papers: on the validation splits 1–3% of
  pairs score ≈1.0, and 12% (SciFact) to 30% (NFCorpus) of queries have tied top scores. Ties keep the pre-rerank
  order. This is the configuration that was evaluated; raw logits were not tested.
- **Knowledge graph**: no measurable effect on ranking. For finding co-relevant papers, dense similarity
  (recall@20 0.91) beats graph relations (0.49), on 77 claims and 306 pairs. Concepts depend on provider metadata,
  methods and datasets are unverified mentions, citations are sparse, and the asserted relations have no producer.
- **Live sources** have rate limits and outages; Europe PMC timed out repeatedly during testing. Results change as
  the sources change, so live searches are not reproducible.
- **Scale**: the graph uses SQLite `LIKE` search and has been exercised with hundreds of papers, not millions.
- **Not verified**: Docker Compose, Windows setup, browsers other than the built-in Chromium-based test browser.
- **Licence**: the repository has no `LICENSE` file. Add one before public release. Source metadata and abstracts
  remain subject to each provider's terms.

---

A step-by-step demonstration is in `DEMO.md`. Development history: `PHASE_0_AUDIT.md` through
`PHASE_3_2_COMPLETION.md`, and `IMPLEMENTATION_STATUS.md` for the current state.
