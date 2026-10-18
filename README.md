
<div align="center">

# NeurIR

### Scientific Literature Retrieval, Re-engineered.

**Find the papers. Understand the ranking. Measure the cost.**

A hybrid scientific search engine combining explainable lexical retrieval, neural embeddings, and rank fusion — built to make research discovery more transparent, reproducible, and resource-aware.

<br/>

[![Python](https://img.shields.io/badge/Python-Backend-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-Frontend-61DAFB?style=flat-square&logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-Typed_UI-3178C6?style=flat-square&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Retrieval](https://img.shields.io/badge/Retrieval-BM25_%2B_Dense-7057ff?style=flat-square)](#-inside-the-retrieval-engine)
[![Embeddings](https://img.shields.io/badge/Embeddings-Ollama_%2B_Nomic-8A5CF6?style=flat-square)](https://ollama.com/library/nomic-embed-text)

<br/>

**[Explore the Architecture](#-system-architecture) · [Get Started](#-get-started) · [Retrieval Engine](#-inside-the-retrieval-engine) · [Evaluation](#-evaluation--green-ai) · [API Reference](#-api-reference)**

</div>

---

## The Problem

Scientific literature is growing faster than researchers can manually explore it. Yet finding a useful paper is not simply a matter of matching keywords.

A query may contain a precise gene symbol, an algorithm name, or a technical acronym. Another relevant paper might describe the same concept using different terminology. Purely lexical systems can miss semantic relationships, while neural retrieval introduces its own scoring, explainability, and computational trade-offs.

**NeurIR investigates how these retrieval approaches can work together without hiding the reasoning behind the ranking.**

## What NeurIR Does

NeurIR is a full-stack scientific-literature retrieval prototype that combines:

- **Lexical retrieval** for terminology-sensitive, inspectable matching.
- **Dense neural retrieval** for embedding-based semantic similarity.
- **Reciprocal Rank Fusion (RRF)** for combining heterogeneous rankings.
- **Per-query diagnostics** for inspecting component scores, ranking changes, and execution timing.
- **Resource-aware telemetry** for exploring latency and estimated computational cost.

The objective is not merely to return papers. It is to make the retrieval process inspectable enough to experiment with, evaluate, and improve.

---

## ✨ Core Capabilities

| Capability | Implementation |
|---|---|
| Multi-source literature search | Live public-source APIs, including arXiv and Europe PMC |
| Lexical relevance | Custom, dependency-free Okapi BM25-style scoring |
| Semantic retrieval | Local embeddings through Ollama and `nomic-embed-text` |
| Hybrid ranking | Reciprocal Rank Fusion over available ranked lists |
| Explainability | Query-term coverage, lexical components, evidence, and rank diagnostics |
| Similar-paper discovery | Search using a supplied paper title or abstract |
| Neural Retrieval Lab | Compare lexical, dense, optional cross-encoder, and hybrid rankings |
| Operational telemetry | Request counts, latency, and assumption-based energy estimates |
| Backend API | FastAPI, typed schemas, health checks, and interactive API documentation |
| Evaluation workflow | Benchmark harness and guidance for relevance-based evaluation |

---

## 🏗️ System Architecture

NeurIR separates data acquisition, ranking, fusion, and presentation into distinct stages.

```mermaid
flowchart TD
    USER["Researcher"] --> UI["React + TypeScript UI"]

    UI --> API["FastAPI Backend"]

    API --> SRC["Live Literature Sources"]
    SRC --> ARX["arXiv"]
    SRC --> PMC["Europe PMC"]
    SRC --> CR["Crossref"]

    ARX --> NORM["Shared Paper Schema"]
    PMC --> NORM
    CR --> NORM

    NORM --> LEX["Lexical Retrieval<br/>Title BM25 + Abstract BM25<br/>+ Query-Term Coverage"]

    NORM --> DENSE["Dense Retrieval<br/>Ollama + Nomic Embeddings<br/>+ Cosine Similarity"]

    LEX --> FUSION["Reciprocal Rank Fusion"]
    DENSE --> FUSION

    FUSION --> RESULTS["Ranked Papers<br/>Metadata + Evidence + Diagnostics"]
    RESULTS --> UI

    API --> TELEMETRY["Latency + Estimated-Cost Telemetry"]
```

### Retrieval lifecycle

1. **Acquire candidates** from the configured public literature sources.
2. **Normalize records** into a shared paper schema.
3. **Compute lexical relevance** using title and abstract BM25-style scores and query-term coverage.
4. **Compute dense similarity** using a configured embedding provider, when available.
5. **Fuse rankings** using Reciprocal Rank Fusion.
6. **Return results** with paper metadata, source links, and available ranking diagnostics.
7. **Record operational information** to help inspect request behaviour and computational estimates.

The architecture keeps the retrieval components distinct so their contributions can be inspected rather than hidden inside a single opaque score.

### Component responsibilities

| Component | Responsibility |
|---|---|
| React frontend | Search interaction, result presentation, and evaluation views |
| FastAPI routes | Request validation, orchestration, and API responses |
| Source adapters | Fetch records from external literature services |
| Shared paper schema | Normalize source-specific metadata |
| Lexical ranker | Tokenize and score title/abstract relevance |
| Dense retrieval client | Request embeddings and calculate similarity |
| RRF fusion | Combine the available ranked lists |
| Neural Retrieval Lab | Compare component rankings for individual queries |
| Metrics module | Track request telemetry and estimate computational cost |
| Evaluation harness | Support reproducible retrieval experiments |

---

## 🧠 Inside the Retrieval Engine

### 1. Lexical retrieval: explainable relevance

NeurIR implements a lightweight Okapi BM25-style scorer without requiring the external `rank-bm25` package.

Instead of treating every field equally, the current lexical score combines title relevance, abstract relevance, and query-term coverage.

\[
L(d,q)=0.55T(d,q)+0.30A(d,q)+0.15C(d,q)
\]

Where:

- \(T(d,q)\) is the min–max-scaled title BM25 score.
- \(A(d,q)\) is the min–max-scaled abstract BM25 score.
- \(C(d,q)\) is the fraction of unique query terms appearing in the title or abstract.

Current BM25 parameters:

| Parameter | Value | Purpose |
|---|---:|---|
| \(k_1\) | 1.5 | Controls term-frequency saturation |
| \(b\) | 0.75 | Controls document-length normalization |
| Title weight | 0.55 | Gives greater weight to title matches |
| Abstract weight | 0.30 | Accounts for contextual relevance |
| Coverage weight | 0.15 | Rewards coverage of distinct query terms |

The tokenizer preserves useful technical characters, including `+`, `.`, `#`, `_`, and `-`, which can matter in scientific and software terminology.

#### Lexical scoring pipeline

```mermaid
flowchart LR
    Q["Search Query"] --> TOK["Tokenization"]
    TOK --> TITLE["Title BM25"]
    TOK --> ABSTRACT["Abstract BM25"]
    TOK --> COVERAGE["Query-Term Coverage"]

    TITLE --> TS["Scale Title Score"]
    ABSTRACT --> AS["Scale Abstract Score"]

    TS --> COMBINE["Weighted Combination"]
    AS --> COMBINE
    COVERAGE --> COMBINE

    COMBINE --> L["Lexical Score L(d,q)"]
```

#### Why retain a lexical baseline?

- **Terminology sensitivity:** scientific search frequently depends on exact methods, acronyms, model names, and gene symbols.
- **Interpretability:** matched terms and component scores help explain why a paper ranked.
- **Efficiency:** the basic lexical scorer avoids a heavyweight neural inference dependency.
- **Robustness:** lexical retrieval remains useful when the dense provider is unavailable.
- **Experimental value:** a transparent baseline makes it possible to measure what semantic retrieval actually adds.

BM25 is not a complete solution to semantic search. It is a lightweight, inspectable baseline against which more complex retrieval methods can be evaluated.

### 2. Dense retrieval: neural representations

NeurIR can use **Ollama with `nomic-embed-text`** to generate embedding vectors locally.

The query and each candidate paper's title/abstract text are encoded, and cosine similarity is used to compare their representations.

For Nomic's retrieval format, the inputs use task-specific prefixes:

```text
Query:
search_query: graph neural networks for drug discovery

Candidate:
search_document: title and abstract of a scientific paper
```

The dense retrieval workflow is:

```mermaid
flowchart TD
    Q["Research Query"] --> QP["search_query: ..."]
    D["Candidate Title + Abstract"] --> DP["search_document: ..."]

    QP --> MODEL["Ollama Embedding API<br/>nomic-embed-text"]
    DP --> MODEL

    MODEL --> QV["Query Vector"]
    MODEL --> DV["Document Vectors"]

    QV --> COS["Cosine Similarity"]
    DV --> COS

    COS --> RANK["Dense Ranked List"]
```

This is **pretrained bi-encoder inference**, not model training or fine-tuning by NeurIR.

The model runs through Ollama rather than being loaded into the Python backend. This keeps the default dense implementation independent of PyTorch and NumPy in the backend's embedding path.

**Runtime requirement:** genuine dense scores require Ollama to be available and the configured embedding model to be installed. If the provider is unavailable, NeurIR should report that status rather than fabricate scores.

### 3. Hybrid retrieval: Reciprocal Rank Fusion

BM25 scores and cosine similarities are not naturally calibrated to the same scale. Directly adding them can make the hybrid score sensitive to arbitrary differences in score magnitude.

NeurIR uses Reciprocal Rank Fusion to combine the available rankings.

\[
\operatorname{RRF}(d)=
\sum_{r\in R}
\frac{1}{k+\operatorname{rank}_r(d)}
\]

Where:

- \(d\) is a candidate document.
- \(R\) is the set of available ranked lists.
- \(\operatorname{rank}_r(d)\) is the document's position in ranking \(r\).
- \(k=60\) is the current RRF constant.

```mermaid
flowchart LR
    L["Lexical Ranking"] --> RRF["Reciprocal Rank Fusion<br/>k = 60"]
    D["Dense Ranking"] --> RRF
    RRF --> H["Hybrid Ranked List"]
```

RRF combines **rank positions**, not raw model scores. This provides a practical fusion baseline when the component scores have different scales.

It does not guarantee that the fused ranking is more relevant. That must be tested using a fixed query set and relevance judgments.

### 4. Optional cross-encoder reranking

The Neural Retrieval Lab can also compare an optional cross-encoder when its provider and dependencies are available.

Unlike a bi-encoder, which encodes the query and candidate documents separately, a cross-encoder evaluates a query–document pair jointly. This can provide a stronger relevance signal for a smaller candidate pool, at the cost of additional computation per pair.

The cross-encoder is an optional experimental component. It is not required for the default Ollama-based dense retrieval path, and compatibility depends on the installed dependencies and Python environment.

---

## 🚀 Get Started

### Prerequisites

- Git
- Python compatible with the dependencies in `backend/requirements.txt`
- Node.js 20 or newer and npm
- Optional: [Ollama](https://ollama.com/download) for local dense embeddings
- Optional: Docker Desktop with a working Docker Engine

### 1. Clone the repository

```bash
git clone https://github.com/sehersiddiqui/NeurIR.git
cd NeurIR
```

### 2. Start the backend

Open PowerShell in the repository root:

```powershell
cd backend

python -m venv .venv

.\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip

python -m pip install -r requirements.txt

python -m uvicorn app.main:app --reload --port 8000
```

If PowerShell blocks virtual-environment activation, run the environment's Python directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

The backend provides:

| Resource | URL |
|---|---|
| API base | `http://localhost:8000` |
| Interactive API documentation | `http://localhost:8000/docs` |
| Health check | `http://localhost:8000/health` |

### 3. Start the frontend

Open a **second terminal** at the repository root:

```powershell
cd frontend

npm install

npm run dev
```

Open the local URL printed by Vite, typically:

`http://localhost:5173`

The frontend expects the backend at `http://localhost:8000` by default. Set `VITE_API_BASE` if the backend uses a different address.

### 4. Optional: use Docker Compose

From the repository root:

```bash
docker compose up --build
```

Then open:

- Frontend: `http://localhost:5173`
- API documentation: `http://localhost:8000/docs`

Docker Compose requires Docker Desktop's Linux engine or a compatible Docker Engine to be running.

---

## ⚡ Enable Local Neural Embeddings

The lexical retrieval path can work without Ollama. To enable dense retrieval:

### Step 1 — Install Ollama

Download and install it from [ollama.com/download](https://ollama.com/download).

### Step 2 — Download the embedding model

```powershell
ollama pull nomic-embed-text
```

Verify that it is installed:

```powershell
ollama list
```

### Step 3 — Configure NeurIR

From the `backend/` directory, set these variables in the same PowerShell session used to start the backend:

```powershell
$env:NEURIR_DENSE_ENABLED = "true"
$env:NEURIR_EMBEDDING_PROVIDER = "ollama"
$env:NEURIR_EMBEDDING_MODEL = "nomic-embed-text"
$env:NEURIR_OLLAMA_URL = "http://127.0.0.1:11434"

python -m uvicorn app.main:app --reload --port 8000
```

### Step 4 — Verify dense retrieval

Run a search, then inspect **System & evaluation** in the UI or open:

`http://localhost:8000/api/lab?q=graph+neural+networks+for+drug+discovery`

Check that:

- Dense retrieval reports an active status.
- The selected provider/model is `ollama:nomic-embed-text`.
- Dense scores and ranks are populated.

The first inference may take longer while the model loads.

If Ollama is unavailable, inspect the reported status and failure reason. Missing dense results must not be interpreted as a valid zero similarity.

SentenceTransformers is an alternative provider in environments where its dependencies are compatible.

---

## 🧪 Neural Retrieval Lab

The Neural Retrieval Lab exposes a per-query comparison through:

`GET /api/lab?q=...`

It compares available ranking approaches over the **same live candidate set**.

| Retrieval mode | What it helps investigate |
|---|---|
| Lexical | How well term-based ranking performs |
| Dense | How embedding similarity orders the candidates |
| Cross-encoder | How optional pairwise relevance scoring changes the order |
| Hybrid RRF | How rank fusion combines the available rankings |

The lab can expose:

- Candidate ranks and component signals
- Matched and unmatched query terms
- Lexical, dense, and fused ranking information
- Rank changes relative to lexical retrieval
- Component timing
- Reasons a model component is unavailable

This makes it possible to inspect individual queries and identify cases where lexical and semantic retrieval disagree.

**Important distinction:** a ranking change is a diagnostic, not evidence of a quality improvement. Establishing an improvement requires relevance judgments and a controlled benchmark.

---

## 📊 Evaluation & Green AI

NeurIR separates **operational telemetry** from **retrieval effectiveness**.

### Operational telemetry

The application tracks request-level information such as:

- Request counts
- Latency
- Candidate and source counts where available
- Component timing and ranking diagnostics
- Estimated energy use and associated emissions

The metrics endpoint is:

`GET /api/metrics`

### Retrieval-quality evaluation

To evaluate whether a ranking method is genuinely better, use a fixed query set with human relevance judgments, or a documented benchmark such as [BEIR](https://arxiv.org/abs/2104.08663).

| Metric | What it measures |
|---|---|
| **nDCG@10** | Ranking quality near the top of the results, including graded relevance |
| **MRR@10** | Position of the first relevant result |
| **Recall@K** | Fraction of relevant documents retrieved in the top K |
| **MAP** | Average precision across the evaluated query set |

A reproducible experiment should compare lexical-only, dense-only, hybrid RRF, and optional reranking using the same candidates and evaluation protocol.

Also record:

- Model and software versions
- Dataset or source snapshot
- Query set and relevance judgments
- p50, p95, and p99 latency
- Memory use and index size where applicable
- Hardware and runtime configuration
- Failure cases and uncertainty

The project includes an evaluation harness; see [`eval/README.md`](eval/README.md).

### 🌱 Green AI measurement

The current metrics module estimates CPU energy from a configurable power assumption. Estimated Wh and gCO₂e are **not hardware-metered measurements** and must not be presented as measured carbon results.

For more rigorous energy reporting, consider hardware-backed instrumentation such as Intel RAPL where supported, or tools such as CodeCarbon with clearly documented boundaries.

A defensible report should specify:

- Hardware and software configuration
- Grid emissions factor
- Idle-baseline treatment
- Warm-up and repeated-trial policy
- Measurement boundaries and uncertainty

Configuration variables include:

```text
NEURIR_CPU_WATTS
NEURIR_GRID_GCO2_PER_KWH
```

The proposed million-document corpus and high-throughput targets are future scaling goals. The current live-API architecture does not, by itself, establish those capabilities.

---

## 📡 API Reference

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Health check |
| `GET` | `/api/search?q=...&source=all&year_from=2020&limit=20` | Search supported literature sources |
| `POST` | `/api/similar` | Discover papers related to a supplied title or abstract |
| `GET` | `/api/metrics` | Request telemetry and estimated-cost metrics |
| `GET` | `/api/benchmarks/sample` | Sample benchmark/harness endpoint |
| `GET` | `/api/lab?q=...` | Compare rankings and inspect diagnostics |

### Example: paper-as-query

```bash
curl -X POST "http://localhost:8000/api/similar" \
  -H "Content-Type: application/json" \
  -d '{"text":"Graph neural networks for molecular property prediction","limit":10}'
```

For authoritative request and response schemas, start the backend and open:

`http://localhost:8000/docs`

---

## ⚖️ Engineering Decisions & Trade-offs

| Decision | Rationale | Trade-off |
|---|---|---|
| Live literature APIs | Fresh metadata without shipping a massive corpus | Provider latency, rate limits, availability, and limited candidate pools |
| Custom BM25-style scorer | Lightweight, dependency-free, and inspectable | Not a replacement for a production inverted index |
| Ollama embedding service | Real local neural inference without loading a heavy ML stack into the backend | Requires a separate service and model download |
| Reciprocal Rank Fusion | Combines rankings without assuming raw scores are calibrated | Fusion still requires empirical evaluation |
| FastAPI + Pydantic | Typed contracts and interactive API documentation | Production deployment needs further hardening |
| Explicit cost estimates | Makes assumptions visible | Does not replace hardware-metered energy measurements |
| Optional cross-encoder | Enables reranking experiments without making it a mandatory dependency | Higher inference cost and environment-dependent compatibility |

---

## 🗺️ Roadmap

- [ ] Establish a fixed, relevance-labelled scientific query set.
- [ ] Publish query relevance judgments and evaluation methodology.
- [ ] Benchmark lexical, dense, hybrid, and reranked configurations.
- [ ] Investigate retrieval failures and query categories where methods disagree.
- [ ] Build a larger local corpus from supported bulk metadata sources.
- [ ] Introduce dedicated lexical and vector indexes for scalable retrieval.
- [ ] Load-test under a documented workload and report p50/p95/p99 latency.
- [ ] Add hardware-backed energy measurement and uncertainty reporting.
- [ ] Publish reproducible experiments with source snapshots, model versions, and configuration.

---

## 🔐 Data, Privacy & Responsible Use

- NeurIR queries external public literature services subject to their terms, rate limits, and availability.
- Metadata and abstracts remain subject to the policies of their respective sources and publishers.
- The repository does not bundle full-text PDFs.
- Do not commit API credentials, `.env` files, virtual environments, local model artifacts, or downloaded datasets.
- Answer synthesis is intentionally outside the current scope until retrieval quality and attribution can be evaluated reliably.

---

## 📚 References

**Scientific literature APIs**

- [arXiv API User Manual](https://github.com/arXiv/arxiv-docs/blob/develop/source/help/api/user-manual.md)
- [Europe PMC REST API](https://europepmc.org/RestfulWebService)
- [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)

**Neural retrieval**

- [Ollama Embeddings Documentation](https://github.com/ollama/ollama/blob/main/docs/capabilities/embeddings.mdx)
- [Nomic Embed Text on Ollama](https://ollama.com/library/nomic-embed-text)
- [BEIR: A Heterogeneous Benchmark for Information Retrieval](https://arxiv.org/abs/2104.08663)

---

## 🤝 Contributing

Issues, bug reports, and reproducible experiments are welcome.

When proposing a ranking change, include the query, candidate context, configuration, and evaluation method where possible. Prefer controlled experiments over claims based on a few hand-picked examples.

The most valuable improvements make one or more of the following measurably better:

**Relevance · Latency · Explainability · Reproducibility · Resource Efficiency**

---

## 📄 License

The project code is described as MIT licensed. Consult the repository's `LICENSE` file for the exact license text.

External literature metadata and abstracts remain subject to their respective source terms and policies.

<div align="center">

---

**NeurIR** · Scientific search with inspectable ranking decisions.

</div>
