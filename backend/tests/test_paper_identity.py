import pytest

from app.database import get_db, init_db
from app.database.identity import (
    canonical_url, collect_paper_identifiers, identifiers_from_url, normalize_arxiv_id, normalize_doi,
    normalize_pmcid, normalize_pmid,
)
from app.database.models import PaperDAL


@pytest.fixture
def conn(temp_db):
    init_db(temp_db)
    with get_db(temp_db) as connection:
        yield connection


def candidates(conn):
    return {(r[0], r[1]): r[2] for r in conn.execute(
        "SELECT paper_id_a, paper_id_b, reason FROM paper_identity_candidates")}


def pair(a, b):
    return tuple(sorted((a, b)))


# --- normalisation ---------------------------------------------------------

@pytest.mark.parametrize("raw", [
    "10.1038/NATURE12373", "https://doi.org/10.1038/nature12373", "http://dx.doi.org/10.1038/Nature12373",
    "doi:10.1038/nature12373", " DOI: 10.1038/nature12373 ", "https://doi.org/10.1038%2Fnature12373",
])
def test_doi_normalisation_is_case_and_prefix_insensitive(raw):
    assert normalize_doi(raw) == "10.1038/nature12373"


@pytest.mark.parametrize("bad", ["", "nature12373", "10.12/x", "https://example.org/10.1038/x"])
def test_malformed_doi_rejected(bad):
    with pytest.raises(ValueError):
        normalize_doi(bad)


@pytest.mark.parametrize("raw,expected", [
    ("2101.00001", "2101.00001"), ("2101.00001v3", "2101.00001"), ("arXiv:2101.00001v2", "2101.00001"),
    ("https://arxiv.org/abs/2101.00001v1", "2101.00001"), ("http://arxiv.org/pdf/2101.00001v2.pdf", "2101.00001"),
    ("hep-th/9901001v1", "hep-th/9901001"), ("math.GT/0309136", "math/0309136"),
    ("0704.0001", "0704.0001"),
])
def test_arxiv_id_normalisation(raw, expected):
    assert normalize_arxiv_id(raw) == expected


def test_pmid_pmcid_normalisation():
    assert normalize_pmid("PMID: 000123") == "123"
    assert normalize_pmcid("pmc000456") == "PMC456"
    assert normalize_pmcid("456") == "PMC456"
    for bad in ("0", "abc", "PMC0"):
        with pytest.raises(ValueError):
            normalize_pmcid(bad) if bad.startswith("PMC") else normalize_pmid(bad)


def test_canonical_url_strips_noise_but_rejects_site_roots():
    assert canonical_url("HTTP://WWW.Example.org/a/b/?utm_source=x&b=2&a=1#frag") == "https://example.org/a/b?a=1&b=2"
    for placeholder in ("https://europepmc.org/", "https://search.crossref.org/", "https://example.org"):
        with pytest.raises(ValueError):
            canonical_url(placeholder)
    with pytest.raises(ValueError):
        canonical_url("ftp://example.org/x")


def test_landing_page_urls_yield_their_identifiers():
    assert identifiers_from_url("https://pubmed.ncbi.nlm.nih.gov/12345/") == [("pmid", "12345")]
    assert identifiers_from_url("https://europepmc.org/articles/PMC999") == [("pmcid", "PMC999")]
    assert identifiers_from_url("http://arxiv.org/abs/2101.00001v1") == [("arxiv", "2101.00001")]
    assert identifiers_from_url("https://doi.org/10.1/abcd") == []  # not a valid DOI (registrant too short)
    assert identifiers_from_url("https://doi.org/10.1000/ABC") == [("doi", "10.1000/abc")]
    assert identifiers_from_url("https://europepmc.org/") == []


def test_arxiv_datacite_doi_is_the_arxiv_record():
    assert collect_paper_identifiers(doi="10.48550/arXiv.2101.00001") == [("arxiv", "2101.00001")]


def test_record_with_two_different_dois_rejected():
    with pytest.raises(ValueError, match="two different doi"):
        collect_paper_identifiers(doi="10.1000/a", url="https://doi.org/10.1000/b")


# --- resolution ------------------------------------------------------------

def test_same_doi_in_different_forms_is_one_paper(conn):
    first = PaperDAL.resolve(conn, {"title": "Attention Is All You Need", "doi": "10.5555/ABC.123"}, source="Crossref",
                             source_record_id="crossref:1")
    second = PaperDAL.resolve(conn, {"title": "attention is all you need.", "doi": "https://doi.org/10.5555/abc.123"},
                              source="Europe PMC", source_record_id="pmc:9")
    assert second.paper_id == first.paper_id and not second.created
    assert second.matched_by == "identifier:doi"
    assert PaperDAL.count(conn) == 1
    prov = conn.execute("SELECT source, source_record_id, matched_by FROM paper_provenance ORDER BY id").fetchall()
    assert [tuple(r) for r in prov] == [("Crossref", "crossref:1", "new_record"),
                                        ("Europe PMC", "pmc:9", "identifier:doi")]


def test_cross_source_record_links_through_arxiv_and_adds_doi(conn):
    arxiv = PaperDAL.resolve(conn, {"title": "Graph networks", "url": "http://arxiv.org/abs/2101.00001v2",
                                    "arxiv_id": "2101.00001v2"}, source="arXiv", source_record_id="arxiv:2101.00001v2")
    crossref = PaperDAL.resolve(conn, {"title": "Graph networks", "doi": "10.1000/GN",
                                       "identifiers": {"arxiv": "arXiv:2101.00001"}}, source="Crossref")
    assert crossref.paper_id == arxiv.paper_id
    assert {(r["scheme"], r["value"]) for r in PaperDAL.identifiers(conn, arxiv.paper_id)} == {
        ("arxiv", "2101.00001"), ("doi", "10.1000/gn"), ("url", "https://arxiv.org/abs/2101.00001v2")}
    assert PaperDAL.get(conn, arxiv.paper_id)["doi"] == "10.1000/gn"
    assert PaperDAL.find_by_doi(conn, "HTTPS://DOI.ORG/10.1000/gn") == arxiv.paper_id
    assert PaperDAL.find_by_url(conn, "https://arxiv.org/abs/2101.00001v9") == arxiv.paper_id


def test_existing_values_are_filled_never_overwritten(conn):
    first = PaperDAL.resolve(conn, {"title": "Original title", "pmid": "42", "year": 2020}, source="Europe PMC")
    PaperDAL.resolve(conn, {"title": "Different title", "pmid": "42", "year": 2021, "abstract": "New abstract",
                            "venue": "J"}, source="Crossref")
    row = PaperDAL.get(conn, first.paper_id)
    assert (row["title"], row["year"], row["abstract"], row["venue"]) == ("Original title", 2020, "New abstract", "J")


def test_identical_titles_without_identifiers_are_flagged_not_merged(conn):
    a = PaperDAL.resolve(conn, {"title": "Deep learning for protein structure prediction"}, source="arXiv")
    b = PaperDAL.resolve(conn, {"title": "Deep Learning for Protein-Structure Prediction"}, source="Crossref")
    assert a.paper_id != b.paper_id
    assert b.possible_matches == (a.paper_id,)
    assert candidates(conn) == {pair(a.paper_id, b.paper_id): "same_title"}


def test_short_titles_are_not_candidates(conn):
    a = PaperDAL.resolve(conn, {"title": "Editorial", "doi": "10.1000/e1"}, source="Crossref")
    b = PaperDAL.resolve(conn, {"title": "Editorial", "doi": "10.1000/e2"}, source="Crossref")
    assert a.paper_id != b.paper_id and candidates(conn) == {}


def test_conflicting_identifier_is_not_attached_and_is_reported(conn):
    a = PaperDAL.resolve(conn, {"title": "Paper A", "doi": "10.1000/a", "pmid": "1"}, source="Europe PMC")
    b = PaperDAL.resolve(conn, {"title": "Paper A", "doi": "10.1000/a", "pmid": "2"}, source="Crossref")
    assert b.paper_id == a.paper_id
    assert b.conflicts == ("pmid:2",)
    assert conn.execute("SELECT COUNT(*) FROM paper_identifiers WHERE scheme = 'pmid'").fetchone()[0] == 1


def test_record_bridging_two_stored_papers_flags_them(conn):
    arxiv = PaperDAL.resolve(conn, {"title": "Preprint version", "arxiv_id": "2101.00002"}, source="arXiv")
    journal = PaperDAL.resolve(conn, {"title": "Journal version", "doi": "10.1000/j"}, source="Crossref")
    bridge = PaperDAL.resolve(conn, {"title": "Journal version", "doi": "10.1000/j", "arxiv_id": "2101.00002"},
                              source="Europe PMC")
    assert bridge.paper_id == journal.paper_id  # strongest identifier (DOI) wins
    assert PaperDAL.count(conn) == 2  # never merged
    assert candidates(conn)[pair(arxiv.paper_id, journal.paper_id)] == "shared_record_identifiers"


def test_missing_identifiers_and_placeholder_title_rejected(conn):
    with pytest.raises(ValueError):
        PaperDAL.resolve(conn, {"title": "Untitled record", "url": "https://europepmc.org/"}, source="Europe PMC")
    assert PaperDAL.count(conn) == 0


def test_placeholder_url_never_links_records(conn):
    a = PaperDAL.resolve(conn, {"title": "First real study of things", "url": "https://europepmc.org/"}, source="Europe PMC")
    b = PaperDAL.resolve(conn, {"title": "Second unrelated study here", "url": "https://europepmc.org/"}, source="Europe PMC")
    assert a.paper_id != b.paper_id


def test_reference_only_stub_is_upgraded_by_full_record(conn):
    stub = PaperDAL.resolve(conn, {"doi": "10.1000/ref"}, source="Crossref", reference_only=True)
    assert PaperDAL.get(conn, stub.paper_id)["record_status"] == "reference_only"
    full = PaperDAL.resolve(conn, {"title": "Now complete", "doi": "10.1000/REF"}, source="Europe PMC")
    row = PaperDAL.get(conn, full.paper_id)
    assert full.paper_id == stub.paper_id and row["record_status"] == "complete" and row["title"] == "Now complete"


def test_reingesting_same_record_keeps_one_provenance_row_and_updates_external_count(conn):
    for count in (5, 7):
        PaperDAL.resolve(conn, {"title": "Counted paper", "doi": "10.1000/c"}, source="Crossref",
                         source_record_id="crossref:c", external_citation_count=count)
    rows = conn.execute("SELECT external_citation_count FROM paper_provenance").fetchall()
    assert [r[0] for r in rows] == [7]


def test_original_source_identifiers_are_preserved(conn):
    result = PaperDAL.resolve(conn, {"title": "Kept raw", "doi": "https://doi.org/10.1000/RAW",
                                     "identifiers": {"europe_pmc": "MED:99"}}, source="Europe PMC")
    raw = conn.execute("SELECT raw_identifiers FROM paper_provenance WHERE paper_id = ?",
                       (result.paper_id,)).fetchone()[0]
    assert "https://doi.org/10.1000/RAW" in raw and "MED:99" in raw


def test_node_details_surface_unreviewed_duplicates(conn):
    from app.graph.queries import node_details
    a = PaperDAL.resolve(conn, {"title": "Deep learning for protein structure prediction", "doi": "10.1000/p1"}, source="arXiv")
    b = PaperDAL.resolve(conn, {"title": "Deep learning for protein structure prediction", "doi": "10.1000/p2"}, source="Crossref")
    dups = node_details(conn, f"paper:{a.paper_id}")["possible_duplicates"]
    assert [(d["node"]["id"], d["reason"]) for d in dups] == [(f"paper:{b.paper_id}", "same_title")]
    conn.execute("UPDATE paper_identity_candidates SET status = 'different_works'")
    assert node_details(conn, f"paper:{a.paper_id}")["possible_duplicates"] == []
