import asyncio, time, logging, os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from .schemas import SearchResponse, SimilarRequest
from .sources import search_arxiv, search_europe_pmc, search_crossref
from .retrieval import rerank, compare_rankers
from .metrics import record, snapshot
from .database import init_db, get_db_path

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("neurir")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    log.info(f"Initializing NeurIR 2.0 database at {get_db_path()}")
    init_db()
    log.info("Database initialization complete")
    yield
    # Shutdown
    log.info("Shutting down NeurIR API")

app = FastAPI(title="NeurIR API", version="2.0.0", description="Hybrid scientific literature retrieval API with knowledge graph, research intelligence and self-evaluation.", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"], allow_credentials=False, allow_methods=["GET","POST"], allow_headers=["*"])

@app.get("/health")
async def health():
    return {"status": "ok", "service": "neurir-api", "version": app.version}

@app.get("/api/search", response_model=SearchResponse)
async def search(q: str = Query(min_length=2, max_length=400), source: str = "all",
                 year_from: int | None = None, year_to: int | None = None, limit: int = Query(20, ge=1, le=40)):
    started = time.perf_counter()
    query = q.strip()
    if source not in {"all", "arxiv", "europe-pmc", "crossref"}:
        raise HTTPException(400, "source must be all, arxiv, europe-pmc, or crossref")
    tasks = []
    if source in {"all", "arxiv"}: tasks.append(search_arxiv(query, limit))
    if source in {"all", "europe-pmc"}: tasks.append(search_europe_pmc(query, limit))
    if source in {"all", "crossref"}: tasks.append(search_crossref(query, limit))
    try:
        chunks = await asyncio.gather(*tasks, return_exceptions=True)
        papers = []
        failures = []
        for chunk in chunks:
            if isinstance(chunk, Exception):
                failures.append(type(chunk).__name__)
                log.warning("Source failed: %s", type(chunk).__name__)
            else: papers.extend(chunk)
        if not papers:
            raise HTTPException(502, "No source returned results. Please retry shortly.")
        if year_from: papers = [p for p in papers if p.year is None or p.year >= year_from]
        if year_to: papers = [p for p in papers if p.year is None or p.year <= year_to]
        ranked, mode, diagnostics = rerank(query, papers)
        elapsed = (time.perf_counter() - started) * 1000
        record(elapsed)
        note = ("Some sources were unavailable: " + ", ".join(failures)) if failures else None
        diagnostics.update({"source_records": {src: sum(1 for p in papers if p.source == src) for src in ["arXiv", "Europe PMC", "Crossref"]}, "year_filter": {"from": year_from, "to": year_to}})
        return SearchResponse(query=query, total=len(ranked), papers=ranked[:limit], elapsed_ms=round(elapsed,2), mode=mode, note=note, diagnostics=diagnostics)
    except HTTPException: raise
    except Exception as exc:
        log.exception("Search failed")
        raise HTTPException(502, "Search failed while contacting public literature providers.") from exc

@app.post("/api/similar", response_model=SearchResponse)
async def similar(body: SimilarRequest):
    started = time.perf_counter()
    # Extract a robust query from pasted paper title/abstract, avoiding a huge provider query.
    words = [w for w in body.text.split() if len(w) > 3]
    query = " ".join(words[:18])
    try:
        a, b, c = await asyncio.gather(search_arxiv(query, body.limit), search_europe_pmc(query, body.limit), search_crossref(query, body.limit), return_exceptions=True)
        papers = []
        for result in (a,b,c):
            if not isinstance(result, Exception): papers.extend(result)
        if not papers: raise HTTPException(502, "Could not retrieve similar papers from public sources.")
        ranked, mode, diagnostics = rerank(query, papers)
        elapsed = (time.perf_counter()-started)*1000
        record(elapsed)
        diagnostics.update({"source_records": {src: sum(1 for p in papers if p.source == src) for src in ["arXiv", "Europe PMC", "Crossref"]}})
        return SearchResponse(query=query, total=len(ranked), papers=ranked[:body.limit], elapsed_ms=round(elapsed,2), mode=mode, diagnostics=diagnostics)
    except HTTPException: raise


@app.get("/api/lab")
async def ranking_lab(q: str = Query(min_length=2, max_length=400), source: str = "all",
                      year_from: int | None = None, year_to: int | None = None,
                      limit: int = Query(24, ge=1, le=40)):
    """Compare retrieval ablations over one identical live candidate set."""
    started = time.perf_counter()
    if source not in {"all", "arxiv", "europe-pmc", "crossref"}:
        raise HTTPException(400, "source must be all, arxiv, europe-pmc, or crossref")
    query = q.strip()
    tasks = []
    if source in {"all", "arxiv"}: tasks.append(search_arxiv(query, limit))
    if source in {"all", "europe-pmc"}: tasks.append(search_europe_pmc(query, limit))
    if source in {"all", "crossref"}: tasks.append(search_crossref(query, limit))
    chunks = await asyncio.gather(*tasks, return_exceptions=True)
    papers, failures = [], []
    for chunk in chunks:
        if isinstance(chunk, Exception): failures.append(type(chunk).__name__)
        else: papers.extend(chunk)
    if not papers:
        raise HTTPException(502, "No source returned candidates for the ranking lab.")
    if year_from is not None: papers = [p for p in papers if p.year is None or p.year >= year_from]
    if year_to is not None: papers = [p for p in papers if p.year is None or p.year <= year_to]
    report = compare_rankers(query, papers)
    report["source_records"] = {src: sum(1 for p in papers if p.source == src) for src in ["arXiv", "Europe PMC", "Crossref"]}
    report["year_filter"] = {"from": year_from, "to": year_to}
    report["source_failures"] = failures
    report["request_elapsed_ms"] = round((time.perf_counter() - started) * 1000, 2)
    record(report["request_elapsed_ms"])
    return report


@app.get("/api/metrics")
async def metrics():
    return snapshot()

@app.get("/api/benchmarks/sample")
async def benchmark_sample():
    return {"status":"template_only","metrics":["nDCG@10","Recall@100","MRR@10","p50/p95/p99 latency","Wh per 1k queries","gCO2e per 1k queries"],"warning":"No relevance judgments or hardware-metered energy data are bundled. Run a controlled benchmark before publishing scores."}


@app.get("/api/diagnostics")
async def diagnostics():
    from .database import get_schema_version
    return {
        "system": "NeurIR",
        "release": "2.0.0",
        "database": {
            "path": get_db_path(),
            "schema_version": get_schema_version(),
        },
        "embedding_configuration": {
            "provider": os.getenv("NEURIR_EMBEDDING_PROVIDER", "ollama"),
            "model": os.getenv("NEURIR_EMBEDDING_MODEL", "nomic-embed-text" if os.getenv("NEURIR_EMBEDDING_PROVIDER", "ollama").lower() == "ollama" else "sentence-transformers/all-MiniLM-L6-v2"),
            "enabled": os.getenv("NEURIR_DENSE_ENABLED", "auto").lower() not in {"false", "0", "no", "off"},
            "ollama_url": os.getenv("NEURIR_OLLAMA_URL", "http://127.0.0.1:11434") if os.getenv("NEURIR_EMBEDDING_PROVIDER", "ollama").lower() == "ollama" else None,
            "note": "Live inference availability is reported per search and ranking-lab response; no scores are fabricated when the service is unavailable."
        },
        "data_sources": [
            {"name": "arXiv", "kind": "live API", "coverage": "Open scholarly preprints, especially STEM", "url": "https://export.arxiv.org/api/query", "status": "configured"},
            {"name": "Europe PMC", "kind": "live REST API", "coverage": "Biomedical articles, abstracts, metadata and citations", "url": "https://www.ebi.ac.uk/europepmc/webservices/rest/search", "status": "configured"},
            {"name": "Crossref", "kind": "live REST API", "coverage": "Scholarly publication metadata, DOI links and reference counts; abstracts are not always available", "url": "https://api.crossref.org/works", "status": "configured"}
        ],
        "pipeline": [
            {"step": 1, "name": "Query intake", "detail": "Validate query and normalize whitespace.", "output": "Normalized query"},
            {"step": 2, "name": "Candidate retrieval", "detail": "Query arXiv Atom API and Europe PMC REST API concurrently.", "output": "Provider records with abstracts and metadata"},
            {"step": 3, "name": "Normalization", "detail": "Map all provider records into one Paper schema; year filters are applied when requested.", "output": "Unified candidate list"},
            {"step": 4, "name": "Lexical scoring", "detail": "Title BM25, abstract BM25 and query-term coverage are exposed separately; scaled components form an explainable lexical score.", "output": "Lexical rank and score"},
            {"step": 5, "name": "Optional dense scoring", "detail": "Ollama-hosted neural bi-encoder batches query and title/abstract text over HTTP and computes cosine similarity from returned vectors; SentenceTransformers is an alternate provider.", "output": "Cosine similarity ranking and model status"},
            {"step": 6, "name": "Neural reranking and fusion", "detail": "Optional cross-encoder jointly scores query-document pairs; RRF combines available rank lists using 1/(k + rank), with k=60.", "output": "Fused ranked papers"},
            {"step": 7, "name": "Evidence extraction", "detail": "Choose the abstract sentence with the most query-token overlap.", "output": "Inspectable evidence snippet"},
            {"step": 8, "name": "Response and telemetry", "detail": "Return paper metadata, component scores, source counts, elapsed time and operational metrics.", "output": "JSON response for UI"}
        ],
        "limitations": [
            "Live provider retrieval is not a locally indexed million-paper corpus.",
            "Dense bi-encoder requires the Ollama app and configured embedding model, or an alternate SentenceTransformers setup; cross-encoder still requires compatible neural dependencies. Check each query's model status.",
            "The ranking lab compares model ablations on the same live candidates; it does not substitute for a labelled benchmark.",
            "No nDCG, Recall, MRR or accuracy score is reported until relevance judgments are supplied and an evaluation run is completed.",
            "Energy/carbon numbers are constant-power estimates, not hardware-metered measurements."
        ]
    }
