# NeurIR

**Scientific literature retrieval, built for measurable quality and efficiency.**

NeurIR is a full-stack starter for hybrid scientific search. The web app searches arXiv and Europe PMC's public APIs, combines lexical relevance with an optional local dense-retrieval layer, exposes paper metadata and source links, and records lightweight request-level latency/energy estimates. It is designed to be runnable locally and extensible toward a reproducible Green AI evaluation.

> Important: the included live-source connector is a practical first release, not a claim that a million-document corpus is already indexed. Public APIs have rate limits and availability constraints. Large-scale ingestion, validated energy instrumentation, and a measured benchmark report are explicit next milestones.

## Features

- Search arXiv and Europe PMC from one interface
- FastAPI backend with typed request/response schemas and OpenAPI docs
- BM25-style lexical ranking plus genuine dense embeddings through Ollama (no PyTorch in the Python backend); optional SentenceTransformers provider remains available
- Reciprocal Rank Fusion (RRF) to combine rankings
- Field filters, paper-as-query via pasted abstract/title, evidence snippets
- Source links, DOI/PMID/arXiv identifiers, abstracts and publication dates
- Request metrics endpoint, latency tracking, exportable benchmark harness
- Docker Compose, tests, environment-based configuration and health checks
- Warm editorial UI: parchment background, charcoal typography, rust/olive accents, no gradients or decorative iconography

## Quick start

### Docker
```bash
docker compose up --build
```
Open http://localhost:5173. API docs: http://localhost:8000/docs.

### Local development (Windows, including newer Python builds)
The default backend intentionally uses only lightweight runtime packages. It does not install `uvicorn[standard]`, NumPy, `rank-bm25`, PyTorch, or SentenceTransformers, avoiding common native-wheel build failures. A built-in BM25 implementation is used for lexical retrieval.

Backend in PowerShell:
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```
If PowerShell blocks activation, skip activation and run ` .\.venv\Scripts\python.exe -m pip install -r requirements.txt` followed by ` .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000` (remove the leading spaces before the dots).

Frontend in a second PowerShell window (Node 20 or newer):
```powershell
cd frontend
npm install
npm run dev
```
Frontend dependencies are pinned to stable Vite 5/React 18 versions instead of `latest`, avoiding accidental adoption of a new Vite/Rolldown toolchain.

The UI expects the API at `http://localhost:8000` by default. Set `VITE_API_BASE` if needed.

## Retrieval design

1. Fetch candidate records from arXiv and Europe PMC.
2. Normalize them into a shared paper schema.
3. Rank with the dependency-free Okapi BM25 implementation and query-term coverage.
4. Encode the query and each candidate title/abstract with the Ollama-hosted neural bi-encoder, then compute cosine similarity (or use SentenceTransformers on a compatible environment).
5. Fuse available ranked lists with Reciprocal Rank Fusion.
6. Return source-grounded abstracts and canonical source URLs.

This first version searches provider APIs live, which favors freshness and avoids shipping a massive dataset. It does **not** meet the proposed 1M-document / 50 QPS SLO by itself. For production-scale indexing, ingest arXiv OAI-PMH and Europe PMC bulk files into Parquet, use OpenSearch for BM25 and Qdrant for vectors, and evaluate on BEIR before making performance claims.

## Green AI measurement

`backend/app/metrics.py` tracks latency and estimates CPU energy from a configurable power assumption. This is a **rough engineering estimate**, not hardware-metered energy and not suitable as a scientific carbon claim. For publishable measurements, use Intel RAPL / pyJoules where supported, CodeCarbon with documented boundaries, repeated warm/cold trials, and report hardware, grid factor, uncertainty and idle-baseline treatment.

Set `NEURIR_CPU_WATTS` and `NEURIR_GRID_GCO2_PER_KWH` in `.env` to explore estimates. `/api/metrics` returns aggregate request counts, latency, estimated Wh and gCO2e. Do not report these as measured values.

## Research methods and evaluation dashboard

Open **System & evaluation** in the UI to inspect the configured sources, retrieval stages, RRF formula, quality metrics, and known limitations. Each search response includes source counts, candidate counts, query-token diagnostics, and per-paper lexical/dense/RRF score details.

The dashboard distinguishes operational telemetry from retrieval effectiveness. Latency and request counts are available live. nDCG, Recall, MRR and MAP require query-level relevance judgments, so this project includes an evaluation harness rather than displaying invented benchmark scores. See [`eval/README.md`](eval/README.md).

Configured public sources:
- [arXiv API manual](https://github.com/arXiv/arxiv-docs/blob/develop/source/help/api/user-manual.md)
- [Europe PMC REST API](https://europepmc.org/RestfulWebService)\n- [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)

## API

- `GET /health`
- `GET /api/search?q=...&source=all&year_from=2020&limit=20`
- `POST /api/similar` with `{"text":"paper title or abstract","limit":10}`
- `GET /api/metrics`
- `GET /api/benchmarks/sample`

## Evaluation checklist before portfolio claims

- Create a fixed query set with relevance judgments and publish the protocol.
- Compare BM25, dense, hybrid, reranking, quantized and cascade configurations.
- Report nDCG@10, Recall@100, MRR@10, p50/p95/p99, RAM and index size.
- Use a real power meter / RAPL-compatible CPU instrumentation and document boundaries.
- Load-test with Locust or k6 on declared hardware.
- Keep measured results separate from design targets.

## Non-goals

No foundation-model training from scratch, user accounts or billing, paywall circumvention, or multilingual search. Answer synthesis is intentionally omitted until passage retrieval and attribution evaluation are reliable.

## License and data

This project code is MIT licensed. Article metadata and abstracts are provided by external services under their respective terms. Follow arXiv, Europe PMC, and publisher policies when caching, redistributing, or downloading full text. No full-text PDFs are bundled.


## Neural retrieval laboratory (v0.3)

NeurIR now exposes a per-query ablation endpoint at `GET /api/lab?q=...`. It compares a transparent lexical ranker, the Ollama-hosted neural bi-encoder (or optional SentenceTransformers provider), an optional cross-encoder relevance model, and hybrid Reciprocal Rank Fusion over the **same live candidate set**. The report shows candidate ranks, raw model signals, matched query terms, rank deltas against lexical retrieval, component timing, and any unavailable model reasons. Rank deltas are a per-query diagnostic, not a retrieval-quality score.

The lexical score is a weighted combination of scaled title BM25 (0.55), scaled abstract BM25 (0.30), and query-term coverage (0.15). Per-document explanations expose raw/scaled BM25 components and matched/unmatched query terms. This helps explain cases where the BM25 IDF is near zero in a small live candidate set. RRF combines ranks instead of adding incomparable raw scores.

### Dense bi-encoder on Python 3.15 (recommended workaround)

NeurIR can run its dense bi-encoder through **Ollama's local HTTP API**. The model runs in the Ollama application, not inside Python, so the backend does not need PyTorch, NumPy, or SentenceTransformers. This is the recommended route for newer Python versions where PyTorch wheels may not yet be available. Ollama's `/api/embed` endpoint accepts a batch of input texts and returns real embedding vectors; NeurIR computes cosine similarity from those vectors and includes the dense ranking in RRF. See the [Ollama embeddings documentation](https://github.com/ollama/ollama/blob/main/docs/capabilities/embeddings.mdx) and [nomic-embed-text model](https://ollama.com/library/nomic-embed-text).

1. Install Ollama for Windows from [ollama.com/download](https://ollama.com/download).
2. Open PowerShell and download the embedding model (about 274 MB):
   ```powershell
   ollama pull nomic-embed-text
   ```
3. Confirm Ollama responds and the model is installed:
   ```powershell
   ollama list
   ```
4. In the PowerShell window where you start NeurIR's backend, set these variables before launching Uvicorn:
   ```powershell
   $env:NEURIR_DENSE_ENABLED = "true"
   $env:NEURIR_EMBEDDING_PROVIDER = "ollama"
   $env:NEURIR_EMBEDDING_MODEL = "nomic-embed-text"
   $env:NEURIR_OLLAMA_URL = "http://127.0.0.1:11434"
   python -m uvicorn app.main:app --reload --port 8000
   ```
5. Run a search, then open **System & evaluation** or `GET /api/lab?q=...`. Confirm `dense_status` is `active`, the model is `ollama:nomic-embed-text`, and dense scores/ranks are populated. First inference can take longer while the model loads.

The first search requires Ollama to be running locally and the model to have been pulled. If it is unavailable, NeurIR reports the failure reason and continues with lexical retrieval; it never fabricates dense scores. The default embedding provider is now Ollama. To use SentenceTransformers instead, set `NEURIR_EMBEDDING_PROVIDER=sentence-transformers` in an environment where its dependencies are installed. The cross-encoder remains a separate optional component and is not needed for the bi-encoder/dense-similarity feature.

### Reproducible evaluation

Use a fixed query set and human relevance judgments (qrels), or a benchmark such as BEIR. Report nDCG@10, MRR@10, Recall@K, latency and model versions; do not treat the per-query ranking lab as proof of benchmark improvement.
