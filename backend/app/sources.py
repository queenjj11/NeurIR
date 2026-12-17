import httpx, re, xml.etree.ElementTree as ET
from datetime import datetime
from .schemas import AuthorDetail, Paper, Subject

ARXIV_API = "https://export.arxiv.org/api/query"
EUROPE_PMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

ARXIV_CATEGORY_NAMES = {
    "cs.AI": "Artificial Intelligence", "cs.CL": "Computation and Language", "cs.CV": "Computer Vision and Pattern Recognition",
    "cs.IR": "Information Retrieval", "cs.LG": "Machine Learning", "cs.NE": "Neural and Evolutionary Computing",
    "cs.RO": "Robotics", "cs.CR": "Cryptography and Security", "cs.DB": "Databases", "cs.DL": "Digital Libraries",
    "cs.HC": "Human-Computer Interaction", "cs.SI": "Social and Information Networks", "cs.SE": "Software Engineering",
    "stat.ML": "Machine Learning (Statistics)", "stat.ME": "Statistics Methodology", "math.OC": "Optimization and Control",
    "q-bio.BM": "Biomolecules", "q-bio.GN": "Genomics", "q-bio.NC": "Neurons and Cognition", "q-bio.QM": "Quantitative Methods",
    "physics.bio-ph": "Biological Physics", "physics.chem-ph": "Chemical Physics", "eess.IV": "Image and Video Processing",
    "eess.SP": "Signal Processing", "eess.AS": "Audio and Speech Processing", "quant-ph": "Quantum Physics",
}


def _arxiv_subject(code: str) -> Subject:
    name = ARXIV_CATEGORY_NAMES.get(code)
    return Subject(label=f"{name} ({code})" if name else code, vocabulary="arxiv_category", code=code)


def _year(value):
    try: return int((value or "")[:4])
    except (TypeError, ValueError): return None

async def search_arxiv(query: str, limit: int = 30) -> list[Paper]:
    return await _arxiv_request({"search_query": f"all:{query}", "start": 0, "max_results": min(limit, 50), "sortBy": "relevance"})


async def _arxiv_request(params: dict) -> list[Paper]:
    headers = {"User-Agent": "NeurIR/0.3 (research prototype)"}
    async with httpx.AsyncClient(timeout=18, headers=headers, follow_redirects=True) as client:
        r = await client.get(ARXIV_API, params=params)
        r.raise_for_status()
    ns = {"a": "http://www.w3.org/2005/Atom", "ax": "http://arxiv.org/schemas/atom"}
    root = ET.fromstring(r.text)
    papers = []
    for entry in root.findall("a:entry", ns):
        url = (entry.findtext("a:id", default="", namespaces=ns)).strip()
        pid = url.rstrip("/").split("/")[-1]
        title = re.sub(r"\s+", " ", entry.findtext("a:title", default="", namespaces=ns)).strip()
        abstract = re.sub(r"\s+", " ", entry.findtext("a:summary", default="", namespaces=ns)).strip()
        authors = [a.findtext("a:name", default="", namespaces=ns) for a in entry.findall("a:author", ns)]
        published = entry.findtext("a:published", default="", namespaces=ns)
        doi = (entry.findtext("ax:doi", default="", namespaces=ns) or "").strip() or None
        details = [AuthorDetail(
            name=a.findtext("a:name", default="", namespaces=ns).strip(),
            affiliations=[x.text.strip() for x in a.findall("ax:affiliation", ns) if x.text and x.text.strip()],
        ) for a in entry.findall("a:author", ns) if (a.findtext("a:name", default="", namespaces=ns) or "").strip()]
        codes = list(dict.fromkeys(c.get("term") for c in entry.findall("a:category", ns) if c.get("term")))
        papers.append(Paper(id=f"arxiv:{pid}", title=title, abstract=abstract, authors=authors,
            year=_year(published), venue="arXiv preprint", source="arXiv",
            url=url, doi=doi, evidence=abstract[:280], external_ids={"arxiv": pid},
            author_details=details, subjects=[_arxiv_subject(c) for c in codes]))
    return papers

async def search_europe_pmc(query: str, limit: int = 30) -> list[Paper]:
    params = {"query": query, "format": "json", "pageSize": min(limit, 50), "resultType": "core"}
    async with httpx.AsyncClient(timeout=18, headers={"User-Agent": "NeurIR/0.3 research prototype"}) as client:
        r = await client.get(EUROPE_PMC, params=params)
        r.raise_for_status()
    data = r.json()
    papers = []
    for item in data.get("resultList", {}).get("result", []):
        title = item.get("title") or "Untitled record"
        abstract = re.sub(r"<[^>]+>", " ", item.get("abstractText") or "")
        abstract = re.sub(r"\s+", " ", abstract).strip()
        pmid, pmcid, doi = item.get("pmid"), item.get("pmcid"), item.get("doi")
        if pmcid: url = f"https://europepmc.org/articles/{pmcid}"
        elif pmid: url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
        elif doi: url = f"https://doi.org/{doi}"
        else: url = "https://europepmc.org/"
        pid = pmcid or pmid or doi or str(item.get("id", title[:40]))
        authors_text = item.get("authorString") or ""
        authors = [x.strip() for x in authors_text.split(",") if x.strip()][:8]
        external_ids = {k: str(v) for k, v in {"pmid": pmid, "pmcid": pmcid}.items() if v}
        if item.get("id") and item.get("source"):
            external_ids["europe_pmc"] = f"{item['source']}:{item['id']}"
        papers.append(Paper(id=f"pmc:{pid}", title=title, abstract=abstract, authors=authors,
            year=_year(item.get("firstPublicationDate") or item.get("pubYear")), venue=item.get("journalTitle") or "Europe PMC",
            source="Europe PMC", url=url, doi=doi, citation_count=item.get("citedByCount"), evidence=abstract[:280],
            external_ids=external_ids, author_details=_europe_pmc_authors(item), subjects=_europe_pmc_subjects(item)))
    return papers


def _europe_pmc_authors(item: dict) -> list[AuthorDetail]:
    out = []
    for author in (item.get("authorList") or {}).get("author", [])[:50]:
        name = author.get("fullName") or " ".join(x for x in [author.get("firstName"), author.get("lastName")] if x)
        if not name or not name.strip():
            continue
        author_id = author.get("authorId") or {}
        orcid = author_id.get("value") if (author_id.get("type") or "").upper() == "ORCID" else None
        affiliations = [a.get("affiliation", "").strip() for a in
                        (author.get("authorAffiliationDetailsList") or {}).get("authorAffiliation", [])
                        if (a.get("affiliation") or "").strip()]
        out.append(AuthorDetail(name=name.strip(), orcid=orcid, affiliations=affiliations))
    return out


def _europe_pmc_subjects(item: dict) -> list[Subject]:
    subjects = []
    for heading in (item.get("meshHeadingList") or {}).get("meshHeading", [])[:30]:
        if heading.get("descriptorName"):
            subjects.append(Subject(label=heading["descriptorName"], vocabulary="mesh"))
    for keyword in (item.get("keywordList") or {}).get("keyword", [])[:20]:
        if isinstance(keyword, str) and keyword.strip():
            subjects.append(Subject(label=keyword.strip(), vocabulary="author_keyword"))
    return subjects


def crossref_author_details(item: dict) -> list[AuthorDetail]:
    out = []
    for author in item.get("author", [])[:50]:
        name = " ".join(x for x in [author.get("given"), author.get("family")] if x) or author.get("name") or ""
        if not name.strip():
            continue
        out.append(AuthorDetail(
            name=name.strip(), orcid=author.get("ORCID"),
            affiliations=[a["name"].strip() for a in author.get("affiliation", []) if (a.get("name") or "").strip()],
        ))
    return out


async def search_crossref(query: str, limit: int = 30) -> list[Paper]:
    """Search Crossref's public scholarly metadata REST API."""
    endpoint = "https://api.crossref.org/works"
    params = {
        "query.bibliographic": query,
        "rows": min(limit, 50),
        "select": "DOI,title,author,published-print,published-online,container-title,abstract,is-referenced-by-count,type",
    }
    headers = {"User-Agent": "NeurIR/0.3 (student research prototype)"}
    async with httpx.AsyncClient(timeout=18, headers=headers, follow_redirects=True) as client:
        response = await client.get(endpoint, params=params)
        response.raise_for_status()
    return [_crossref_paper(item) for item in response.json().get("message", {}).get("items", [])]


async def crossref_work(doi: str) -> list[Paper]:
    """One Crossref record by DOI (/works/{doi}); an unknown DOI returns no paper rather than an error."""
    headers = {"User-Agent": "NeurIR/0.3 (student research prototype)"}
    async with httpx.AsyncClient(timeout=18, headers=headers, follow_redirects=True) as client:
        response = await client.get(f"https://api.crossref.org/works/{doi}")
        if response.status_code == 404:
            return []
        response.raise_for_status()
    return [_crossref_paper(response.json().get("message", {}))]


def _crossref_paper(item: dict) -> Paper:
    titles = item.get("title") or []
    title = titles[0] if titles else "Untitled scholarly record"
    abstract = re.sub(r"<[^>]+>", " ", item.get("abstract") or "")
    abstract = re.sub(r"\s+", " ", abstract).strip()
    date_parts = (item.get("published-online") or item.get("published-print") or {}).get("date-parts", [[]])[0]
    year = date_parts[0] if date_parts else None
    authors = []
    for author in item.get("author", [])[:8]:
        name = " ".join(x for x in [author.get("given"), author.get("family")] if x)
        if name: authors.append(name)
    doi = item.get("DOI")
    url = f"https://doi.org/{doi}" if doi else "https://search.crossref.org/"
    venue_list = item.get("container-title") or []
    return Paper(
        id=f"crossref:{doi or title[:60]}",
        title=title,
        abstract=abstract,
        authors=authors,
        year=year,
        venue=venue_list[0] if venue_list else "Crossref metadata",
        source="Crossref",
        url=url,
        doi=doi,
        citation_count=item.get("is-referenced-by-count"),
        evidence=abstract[:280],
        author_details=crossref_author_details(item),
    )


SOURCE_KEYS = {"arxiv": "search_arxiv", "europe-pmc": "search_europe_pmc", "crossref": "search_crossref"}
SOURCE_LABELS = {"arxiv": "arXiv", "europe-pmc": "Europe PMC", "crossref": "Crossref"}


async def fetch_candidates(query: str, source: str, limit: int) -> tuple[list[Paper], list[str]]:
    """Query the selected live sources concurrently. Failed sources are reported, never filled in."""
    import asyncio
    names = list(SOURCE_KEYS) if source == "all" else [source]
    chunks = await asyncio.gather(*(globals()[SOURCE_KEYS[n]](query, limit) for n in names), return_exceptions=True)
    papers: list[Paper] = []
    failures: list[str] = []
    for name, chunk in zip(names, chunks):
        if isinstance(chunk, Exception):
            failures.append(f"{SOURCE_LABELS[name]}: {type(chunk).__name__}")
        else:
            papers.extend(chunk)
    return papers, failures


async def fetch_by_identifiers(identifiers: dict[str, str]) -> tuple[list[Paper], list[str]]:
    """Fetch the records a query names by identifier, so a DOI, PMID or arXiv ID query finds its paper even when a
    keyword search of the sources would not return it. Failures are reported like fetch_candidates'."""
    import asyncio
    calls = []
    if identifiers.get("doi"):
        calls += [("Europe PMC", search_europe_pmc(f'DOI:"{identifiers["doi"]}"', 5)), ("Crossref", crossref_work(identifiers["doi"]))]
    if identifiers.get("pmid"):
        calls.append(("Europe PMC", search_europe_pmc(f"EXT_ID:{identifiers['pmid']} AND SRC:MED", 5)))
    if identifiers.get("arxiv"):
        calls.append(("arXiv", _arxiv_request({"id_list": identifiers["arxiv"], "max_results": 5})))
    results = await asyncio.gather(*(c for _, c in calls), return_exceptions=True)
    papers: list[Paper] = []
    failures: list[str] = []
    for (label, _), r in zip(calls, results):
        if isinstance(r, Exception):
            failures.append(f"{label}: {type(r).__name__}")
        else:
            papers.extend(r)
    return papers, failures
