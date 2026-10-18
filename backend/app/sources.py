import httpx, re, xml.etree.ElementTree as ET
from datetime import datetime
from .schemas import Paper

ARXIV_API = "https://export.arxiv.org/api/query"
EUROPE_PMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

def _year(value):
    try: return int((value or "")[:4])
    except (TypeError, ValueError): return None

async def search_arxiv(query: str, limit: int = 30) -> list[Paper]:
    params = {"search_query": f"all:{query}", "start": 0, "max_results": min(limit, 50), "sortBy": "relevance"}
    headers = {"User-Agent": "NeurIR/0.3 (research prototype)"}
    async with httpx.AsyncClient(timeout=18, headers=headers, follow_redirects=True) as client:
        r = await client.get(ARXIV_API, params=params)
        r.raise_for_status()
    ns = {"a": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(r.text)
    papers = []
    for entry in root.findall("a:entry", ns):
        url = (entry.findtext("a:id", default="", namespaces=ns)).strip()
        pid = url.rstrip("/").split("/")[-1]
        title = re.sub(r"\s+", " ", entry.findtext("a:title", default="", namespaces=ns)).strip()
        abstract = re.sub(r"\s+", " ", entry.findtext("a:summary", default="", namespaces=ns)).strip()
        authors = [a.findtext("a:name", default="", namespaces=ns) for a in entry.findall("a:author", ns)]
        published = entry.findtext("a:published", default="", namespaces=ns)
        papers.append(Paper(id=f"arxiv:{pid}", title=title, abstract=abstract, authors=authors,
            year=_year(published), venue="arXiv preprint", source="arXiv",
            url=url, evidence=abstract[:280]))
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
        papers.append(Paper(id=f"pmc:{pid}", title=title, abstract=abstract, authors=authors,
            year=_year(item.get("firstPublicationDate") or item.get("pubYear")), venue=item.get("journalTitle") or "Europe PMC",
            source="Europe PMC", url=url, doi=doi, citation_count=item.get("citedByCount"), evidence=abstract[:280]))
    return papers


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
    items = response.json().get("message", {}).get("items", [])
    papers = []
    for item in items:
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
        papers.append(Paper(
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
        ))
    return papers
