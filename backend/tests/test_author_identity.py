import pytest

from app.database import get_db, init_db
from app.database.identity import comparison_key, normalize_orcid
from app.database.models import AuthorDAL

ORCID_A = "0000-0002-1825-0097"
ORCID_B = "0000-0001-5109-3700"


@pytest.fixture
def conn(temp_db):
    init_db(temp_db)
    with get_db(temp_db) as connection:
        yield connection


def candidates(conn):
    return {(r[0], r[1]): r[2] for r in conn.execute(
        "SELECT author_id_a, author_id_b, reason FROM author_identity_candidates")}


def pair(a, b):
    return tuple(sorted((a, b)))


def test_two_wei_zhangs_without_identifiers_stay_separate(conn):
    first = AuthorDAL.resolve(conn, "Wei Zhang", source="arXiv", affiliation="Tsinghua University")
    second = AuthorDAL.resolve(conn, "Wei Zhang", source="Europe PMC", affiliation="University of Toronto")
    assert first.author_id != second.author_id
    assert first.identity_status == second.identity_status == "unresolved"
    assert second.matched_by == "new_record"
    assert second.possible_matches == (first.author_id,)
    assert candidates(conn) == {pair(first.author_id, second.author_id): "same_name"}
    assert conn.execute("SELECT COUNT(*) FROM authors WHERE normalized_name = 'wei zhang'").fetchone()[0] == 2


def test_same_name_and_affiliation_is_flagged_not_merged(conn):
    first = AuthorDAL.resolve(conn, "Wei Zhang", source="arXiv", affiliation="Tsinghua University")
    second = AuthorDAL.resolve(conn, "ZHANG, Wei.", source="Crossref", affiliation="tsinghua  university")
    assert comparison_key("ZHANG, Wei.") != comparison_key("Wei Zhang")  # word order is not guessed
    third = AuthorDAL.resolve(conn, "wei zhang", source="Crossref", affiliation="Tsinghua University")
    assert len({first.author_id, second.author_id, third.author_id}) == 3
    assert candidates(conn)[pair(first.author_id, third.author_id)] == "same_name_and_affiliation"


def test_wei_zhangs_with_different_orcids_are_never_candidates(conn):
    first = AuthorDAL.resolve(conn, "Wei Zhang", source="arXiv", orcid=ORCID_A)
    second = AuthorDAL.resolve(conn, "Wei Zhang", source="arXiv", orcid=ORCID_B)
    assert first.author_id != second.author_id
    assert first.identity_status == second.identity_status == "resolved"
    assert second.possible_matches == ()
    assert candidates(conn) == {}


def test_orcid_links_records_across_sources_and_name_variants(conn):
    first = AuthorDAL.resolve(conn, "Wei Zhang", source="arXiv", orcid=ORCID_A, paper_id=None)
    second = AuthorDAL.resolve(conn, "W. Zhang", source="Europe PMC", orcid=f"https://orcid.org/{ORCID_A}",
                               affiliation="Peking University", source_record_id="PMC123")
    assert second.author_id == first.author_id
    assert second.matched_by == "orcid"
    rows = conn.execute(
        "SELECT raw_name, source, source_record_id, affiliation, matched_by FROM author_provenance "
        "WHERE author_id = ? ORDER BY id", (first.author_id,)).fetchall()
    assert [tuple(r) for r in rows] == [
        ("Wei Zhang", "arXiv", None, None, "new_record"),
        ("W. Zhang", "Europe PMC", "PMC123", "Peking University", "orcid"),
    ]
    assert conn.execute("SELECT name FROM authors WHERE id = ?", (first.author_id,)).fetchone()[0] == "Wei Zhang"


def test_source_identifier_links_and_upgrades_unresolved_author(conn):
    first = AuthorDAL.resolve(conn, "Wei Zhang", source="Europe PMC", identifiers={"europe_pmc_author": "EPMC-77"})
    assert first.identity_status == "resolved"
    second = AuthorDAL.resolve(conn, "Zhang W", source="Europe PMC", orcid=ORCID_A,
                               identifiers={"europe_pmc_author": "EPMC-77"})
    assert second.author_id == first.author_id
    assert second.matched_by == "identifier:europe_pmc_author"
    third = AuthorDAL.resolve(conn, "Wei Zhang", source="arXiv", orcid=ORCID_A)
    assert third.author_id == first.author_id and third.matched_by == "orcid"


def test_identifiers_are_namespaced_by_scheme(conn):
    first = AuthorDAL.resolve(conn, "Wei Zhang", source="arXiv", identifiers={"arxiv_author": "12345"})
    second = AuthorDAL.resolve(conn, "Wei Zhang", source="Europe PMC", identifiers={"europe_pmc_author": "12345"})
    assert first.author_id != second.author_id


def test_source_identifier_held_by_author_with_other_orcid_is_a_conflict(conn):
    first = AuthorDAL.resolve(conn, "Wei Zhang", source="arXiv", orcid=ORCID_A, identifiers={"arxiv_author": "wz1"})
    second = AuthorDAL.resolve(conn, "Wei Zhang", source="arXiv", orcid=ORCID_B, identifiers={"arxiv_author": "wz1"})
    assert second.author_id != first.author_id
    assert candidates(conn) == {pair(first.author_id, second.author_id): "identifier_conflict"}
    owner = conn.execute("SELECT author_id FROM author_identifiers WHERE value = 'wz1'").fetchone()[0]
    assert owner == first.author_id


def test_identifiers_pointing_at_two_authors_create_unmerged_record(conn):
    a = AuthorDAL.resolve(conn, "Wei Zhang", source="arXiv", identifiers={"arxiv_author": "x"})
    b = AuthorDAL.resolve(conn, "Wei Zhang", source="Europe PMC", identifiers={"europe_pmc_author": "y"})
    c = AuthorDAL.resolve(conn, "Wei Zhang", source="Crossref",
                          identifiers={"arxiv_author": "x", "europe_pmc_author": "y"})
    assert c.author_id not in (a.author_id, b.author_id)
    assert c.identity_status == "unresolved"
    assert set(c.possible_matches) == {a.author_id, b.author_id}
    assert conn.execute("SELECT COUNT(*) FROM authors").fetchone()[0] == 3


def test_invalid_orcid_is_rejected_not_stored(conn):
    with pytest.raises(ValueError, match="checksum"):
        AuthorDAL.resolve(conn, "Wei Zhang", source="arXiv", orcid="0000-0002-1825-0098")
    assert conn.execute("SELECT COUNT(*) FROM authors").fetchone()[0] == 0


@pytest.mark.parametrize("kwargs", [{"identifiers": {"orcid": ORCID_A}}, {"identifiers": {"Bad Scheme": "1"}}])
def test_bad_identifier_arguments_rejected(conn, kwargs):
    with pytest.raises(ValueError):
        AuthorDAL.resolve(conn, "Wei Zhang", source="arXiv", **kwargs)


def test_empty_name_rejected(conn):
    with pytest.raises(ValueError):
        AuthorDAL.resolve(conn, "   ", source="arXiv")


@pytest.mark.parametrize("raw,expected", [
    (ORCID_A, ORCID_A),
    ("https://orcid.org/0000-0002-1694-233x", "0000-0002-1694-233X"),
    ("0000000218250097", ORCID_A),
])
def test_orcid_normalization(raw, expected):
    assert normalize_orcid(raw) == expected


def test_comparison_key_folds_case_accents_and_punctuation():
    assert comparison_key("  José   NÚÑEZ-García ") == "jose nunez garcia"
