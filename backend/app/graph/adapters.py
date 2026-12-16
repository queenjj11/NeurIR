"""Convert provider records into graph records, and fetch citation links."""

from __future__ import annotations

import httpx

from ..schemas import Paper
from .gazetteer import GAZETTEER_VERSION, find_mentions
from .records import AffiliationInput, AuthorInput, EntityInput, PaperRecord, PaperRef

PLACEHOLDER_URLS = {"https://europepmc.org/", "https://search.crossref.org/"}
USER_AGENT = "NeurIR/2.0 (research prototype)"


def paper_to_record(paper: Paper, *, detect_mentions: bool = True) -> PaperRecord:
    """Only metadata the provider returned is carried over; nothing is filled in."""
    details = paper.author_details or [AuthorInput(name=n) for n in paper.authors if n.strip()]
    authors = []
    for author in details:
        if isinstance(author, AuthorInput):
            authors.append(author)
            continue
        authors.append(AuthorInput(
            name=author.name, orcid=author.orcid, identifiers=author.identifiers,
            affiliations=[AffiliationInput(name=a[:500]) for a in author.affiliations[:20]],
        ))
    concepts = [EntityInput(
        name=s.label, identifiers={s.vocabulary: s.code} if s.code else {},
        evidence_type="source_metadata", extraction_method=s.vocabulary,
    ) for s in paper.subjects]
    mentions = {"methodology": [], "dataset": []}
    if detect_mentions:
        text = f"{paper.title}. {paper.abstract}"
        for kind in mentions:
            mentions[kind] = [EntityInput(name=name, evidence_type="text_mention", evidence_text=sentence,
                                          extraction_method=GAZETTEER_VERSION)
                              for name, sentence in find_mentions(text, kind)]
    ids = dict(paper.external_ids)
    return PaperRecord(
        source=paper.source, source_record_id=paper.id, title=paper.title, abstract=paper.abstract or None,
        year=paper.year, venue=paper.venue or None, doi=paper.doi,
        arxiv_id=ids.pop("arxiv", None), pmid=ids.pop("pmid", None), pmcid=ids.pop("pmcid", None),
        identifiers=ids, url=None if paper.url in PLACEHOLDER_URLS else paper.url,
        external_citation_count=paper.citation_count, authors=authors, concepts=concepts,
        methodologies=mentions["methodology"], datasets=mentions["dataset"],
    )


# --- Citation providers ----------------------------------------------------

EUROPE_PMC_REST = "https://www.ebi.ac.uk/europepmc/webservices/rest"


def _europe_pmc_ref(item: dict) -> PaperRef:
    source, ident = item.get("source"), item.get("id")
    ids = {"europe_pmc": f"{source}:{ident}"} if source and ident else {}
    return PaperRef(
        title=item.get("title"), year=int(item["pubYear"]) if str(item.get("pubYear") or "").isdigit() else None,
        doi=item.get("doi"), pmid=ident if source == "MED" else None,
        pmcid=ident if source == "PMC" else item.get("pmcid"), identifiers=ids,
    )


async def europe_pmc_links(source: str, ident: str, client: httpx.AsyncClient) -> tuple[list[PaperRef], list[PaperRef]]:
    """(references, citing papers) for one Europe PMC record."""
    r = await client.get(f"{EUROPE_PMC_REST}/{source}/{ident}/references", params={"format": "json", "pageSize": 1000})
    r.raise_for_status()
    refs = [_europe_pmc_ref(x) for x in (r.json().get("referenceList") or {}).get("reference", [])]
    r = await client.get(f"{EUROPE_PMC_REST}/{source}/{ident}/citations", params={"format": "json", "pageSize": 1000})
    r.raise_for_status()
    cites = [_europe_pmc_ref(x) for x in (r.json().get("citationList") or {}).get("citation", [])]
    await add_crosswalk_identifiers(refs + cites, client)
    return refs, cites


async def add_crosswalk_identifiers(refs: list[PaperRef], client: httpx.AsyncClient, batch: int = 50) -> int:
    """Fill in DOI and PMCID for PubMed references from Europe PMC's own records.

    Europe PMC reference and citation lists give PMIDs but usually no DOI,
    while Crossref reference lists give DOIs only. Without the crosswalk the
    same cited work would become two unlinked stubs. The DOI comes from
    Europe PMC's record for that PMID (an identifier mapping, not a guess);
    if the lookup fails the references are kept with the identifiers they had.
    """
    missing = [ref for ref in refs if ref.pmid and not ref.doi]
    filled = 0
    for start in range(0, len(missing), batch):
        chunk = missing[start:start + batch]
        query = "SRC:MED AND (" + " OR ".join(f"EXT_ID:{ref.pmid}" for ref in chunk) + ")"
        try:
            r = await client.get(f"{EUROPE_PMC_REST}/search",
                                 params={"query": query, "format": "json", "resultType": "lite", "pageSize": batch})
            r.raise_for_status()
            rows = (r.json().get("resultList") or {}).get("result", [])
        except (httpx.HTTPError, ValueError):
            continue
        by_pmid = {str(row.get("pmid") or row.get("id")): row for row in rows}
        for ref in chunk:
            row = by_pmid.get(str(ref.pmid))
            if row and row.get("doi"):
                ref.doi = row["doi"]
                ref.pmcid = ref.pmcid or row.get("pmcid")
                filled += 1
    return filled


async def crossref_references(doi: str, client: httpx.AsyncClient) -> list[PaperRef]:
    """Deposited reference list for a DOI (only when the publisher made it open)."""
    r = await client.get(f"https://api.crossref.org/works/{doi}")
    r.raise_for_status()
    out = []
    for ref in r.json().get("message", {}).get("reference", []) or []:
        out.append(PaperRef(title=ref.get("article-title"), doi=ref.get("DOI"),
                            year=int(ref["year"]) if str(ref.get("year") or "").isdigit() else None))
    return out
