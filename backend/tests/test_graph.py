import sqlite3

import pytest

from app.database import get_db, init_db
from app.database import migrations as m
from app.database.migrations import parse_version
from app.graph import queries
from app.graph.builder import GraphBuilder
from app.graph.gazetteer import find_mentions
from app.graph.records import AffiliationInput, AuthorInput, EntityInput, PaperRecord, PaperRef
from app.graph.store import EntityDAL, GraphEdgeDAL

ORCID_A = "0000-0002-1825-0097"


@pytest.fixture
def conn(temp_db):
    init_db(temp_db)
    with get_db(temp_db) as connection:
        yield connection


def edge_count(conn, edge_type=None):
    if edge_type:
        return conn.execute("SELECT COUNT(*) FROM graph_edges WHERE edge_type = ?", (edge_type,)).fetchone()[0]
    return conn.execute("SELECT COUNT(*) FROM graph_edges").fetchone()[0]


def record(**kw):
    base = dict(source="Europe PMC", source_record_id="pmc:1", title="Graph neural networks for drug discovery",
                doi="10.1000/gnn", year=2023)
    base.update(kw)
    return PaperRecord(**base)


def full_record():
    return record(
        authors=[
            AuthorInput(name="Ada Lovelace", orcid=ORCID_A,
                        affiliations=[AffiliationInput(name="University of London", ror="https://ror.org/04cw6st05")]),
            AuthorInput(name="Wei Zhang"),
        ],
        concepts=[EntityInput(name="Drug Discovery", identifiers={"mesh": "D055808"}, evidence_type="source_metadata")],
        methodologies=[EntityInput(name="Graph neural network", evidence_type="text_mention",
                                   evidence_text="We apply graph neural networks.", extraction_method="gazetteer:v1")],
        datasets=[EntityInput(name="ChEMBL", evidence_type="asserted")],
        references=[PaperRef(doi="10.1000/ref1"), PaperRef(pmid="77"), PaperRef(title="Title-only reference")],
    )


# --- schema ----------------------------------------------------------------

def test_every_entity_row_gets_exactly_one_typed_node(conn):
    conn.execute("INSERT INTO concepts (id, label, name_key) VALUES ('c1', 'Attention', 'attention')")
    conn.execute("INSERT INTO papers (id, source, title) VALUES ('p1', 'arXiv', 'T')")
    assert {tuple(r) for r in conn.execute("SELECT id, node_type, label FROM graph_nodes")} == {
        ("concept:c1", "concept", "Attention"), ("paper:p1", "paper", "T")}
    conn.execute("UPDATE papers SET title = 'Renamed' WHERE id = 'p1'")
    assert conn.execute("SELECT label FROM graph_nodes WHERE id = 'paper:p1'").fetchone()[0] == "Renamed"
    conn.execute("DELETE FROM papers WHERE id = 'p1'")
    assert conn.execute("SELECT COUNT(*) FROM graph_nodes WHERE id = 'paper:p1'").fetchone()[0] == 0


def test_edge_type_rules_reject_wrong_endpoint_types(conn):
    conn.execute("INSERT INTO papers (id, source, title) VALUES ('p1', 'x', 'A'), ('p2', 'x', 'B')")
    conn.execute("INSERT INTO authors (id, name) VALUES ('a1', 'Ann')")
    with pytest.raises(sqlite3.IntegrityError, match="edge type not allowed"):
        conn.execute("INSERT INTO graph_edges (edge_type, src_id, dst_id) VALUES ('CITES', 'paper:p1', 'author:a1')")
    with pytest.raises(sqlite3.IntegrityError, match="edge type not allowed"):  # reversed direction
        conn.execute("INSERT INTO graph_edges (edge_type, src_id, dst_id) VALUES ('AUTHORED_BY', 'author:a1', 'paper:p1')")
    with pytest.raises(ValueError):
        GraphEdgeDAL.upsert(conn, "AUTHORED_BY", "author:a1", "paper:p1", source="t", evidence_type="asserted")


def test_edges_are_unique_and_collect_evidence_from_several_sources(conn):
    conn.execute("INSERT INTO papers (id, source, title) VALUES ('p1', 'x', 'A'), ('p2', 'x', 'B')")
    first = GraphEdgeDAL.upsert(conn, "CITES", "paper:p1", "paper:p2", source="Crossref", evidence_type="reference_list")
    again = GraphEdgeDAL.upsert(conn, "CITES", "paper:p1", "paper:p2", source="Crossref", evidence_type="reference_list")
    other = GraphEdgeDAL.upsert(conn, "CITES", "paper:p1", "paper:p2", source="Europe PMC", evidence_type="citation_list")
    assert first.created and not again.created and not other.created
    assert first.evidence_created and not again.evidence_created and other.evidence_created
    assert first.edge_id == again.edge_id == other.edge_id
    assert edge_count(conn) == 1
    assert conn.execute("SELECT COUNT(*) FROM graph_edge_evidence").fetchone()[0] == 2
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO graph_edges (edge_type, src_id, dst_id) VALUES ('CITES', 'paper:p1', 'paper:p2')")


def test_citation_direction_is_preserved(conn):
    conn.execute("INSERT INTO papers (id, source, title) VALUES ('p1', 'x', 'A'), ('p2', 'x', 'B')")
    GraphEdgeDAL.upsert(conn, "CITES", "paper:p2", "paper:p1", source="t", evidence_type="reference_list")
    GraphEdgeDAL.upsert(conn, "CITES", "paper:p1", "paper:p2", source="t", evidence_type="reference_list")
    assert edge_count(conn, "CITES") == 2  # A cites B and B cites A are different facts


def test_symmetric_edges_are_stored_once_in_canonical_order(conn):
    conn.execute("INSERT INTO papers (id, source, title) VALUES ('p1', 'x', 'A'), ('p2', 'x', 'B')")
    GraphEdgeDAL.upsert(conn, "CONTRADICTS", "paper:p2", "paper:p1", source="t", evidence_type="asserted")
    GraphEdgeDAL.upsert(conn, "CONTRADICTS", "paper:p1", "paper:p2", source="t", evidence_type="asserted")
    rows = conn.execute("SELECT src_id, dst_id FROM graph_edges").fetchall()
    assert [tuple(r) for r in rows] == [("paper:p1", "paper:p2")]
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO graph_edges (edge_type, src_id, dst_id) VALUES ('RELATED_TO', 'paper:p2', 'paper:p1')")


def test_affiliation_requires_paper_context_and_self_loops_rejected(conn):
    conn.execute("INSERT INTO authors (id, name) VALUES ('a1', 'Ann')")
    conn.execute("INSERT INTO institutions (id, name, name_key) VALUES ('i1', 'MIT', 'mit')")
    conn.execute("INSERT INTO papers (id, source, title) VALUES ('p1', 'x', 'A')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO graph_edges (edge_type, src_id, dst_id) VALUES ('AFFILIATED_WITH', 'author:a1', 'institution:i1')")
    with pytest.raises(ValueError):
        GraphEdgeDAL.upsert(conn, "CITES", "paper:p1", "paper:p1", source="t", evidence_type="reference_list")


def test_edge_evidence_cascades_when_paper_deleted(conn):
    conn.execute("INSERT INTO papers (id, source, title) VALUES ('p1', 'x', 'A'), ('p2', 'x', 'B')")
    GraphEdgeDAL.upsert(conn, "CITES", "paper:p1", "paper:p2", source="t", evidence_type="reference_list")
    conn.execute("DELETE FROM papers WHERE id = 'p2'")
    assert edge_count(conn) == 0
    assert conn.execute("SELECT COUNT(*) FROM graph_edge_evidence").fetchone()[0] == 0


def test_upgrade_from_0_5_0_rebuilds_papers_and_keeps_data(temp_db, monkeypatch):
    monkeypatch.setattr(m, "MIGRATIONS", {v: f for v, f in m.MIGRATIONS.items() if parse_version(v) < (0, 6, 0)})
    init_db(temp_db)
    with get_db(temp_db) as c:
        c.execute("INSERT INTO papers (id, source, title, url, doi) VALUES "
                  "('p1', 'Crossref', 'Old A', 'https://doi.org/10.1000/A', '10.1000/A'), "
                  "('p2', 'arXiv', 'Old B', 'http://arxiv.org/abs/2101.00001v1', NULL)")
        c.execute("INSERT INTO concepts (id, label) VALUES ('c1', 'Attention'), ('c2', 'attention')")
        c.execute("INSERT INTO discusses (paper_id, concept_id, confidence, evidence_text) VALUES ('p1', 'c1', 0.9, 'quote')")
        c.execute("INSERT INTO extracted_information (id, paper_id, research_question) VALUES ('x1', 'p1', 'Q?')")
    monkeypatch.undo()
    init_db(temp_db)
    with get_db(temp_db) as c:
        assert [tuple(r) for r in c.execute("SELECT id, title, doi FROM papers ORDER BY id")] == [
            ("p1", "Old A", "10.1000/a"), ("p2", "Old B", None)]
        assert c.execute("SELECT paper_id FROM extracted_information WHERE id = 'x1'").fetchone()[0] == "p1"
        ids = {tuple(r) for r in c.execute("SELECT scheme, value, paper_id FROM paper_identifiers")}
        assert ("doi", "10.1000/a", "p1") in ids and ("arxiv", "2101.00001", "p2") in ids
        ev = c.execute("SELECT e.edge_type, e.src_id, e.dst_id, v.confidence, v.evidence_text FROM graph_edges e "
                       "JOIN graph_edge_evidence v ON v.edge_id = e.id").fetchone()
        assert tuple(ev) == ("STUDIES_CONCEPT", "paper:p1", "concept:c1", 0.9, "quote")
        # Two legacy concepts colliding on the normalised name: the second keeps no key, nothing deleted.
        assert [tuple(r) for r in c.execute("SELECT id, name_key FROM concepts ORDER BY id")] == [
            ("c1", "attention"), ("c2", None)]
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
        assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert c.execute("SELECT COUNT(*) FROM graph_nodes").fetchone()[0] == 4


# --- entity resolution -------------------------------------------------------

def test_entities_link_by_identifier_then_exact_normalised_name(conn):
    a = EntityDAL.resolve(conn, "institution", "University of Oxford", source="t", identifiers={"ror": "052gg0110"})
    b = EntityDAL.resolve(conn, "institution", "Oxford University", source="t", identifiers={"ror": "https://ror.org/052gg0110"})
    c = EntityDAL.resolve(conn, "institution", "university of  OXFORD", source="t")
    d = EntityDAL.resolve(conn, "institution", "University of Oxford, UK", source="t")
    assert a.entity_id == b.entity_id == c.entity_id and b.matched_by == "identifier:ror" and c.matched_by == "name"
    assert d.entity_id != a.entity_id  # no partial or fuzzy matching
    with pytest.raises(ValueError):
        EntityDAL.resolve(conn, "institution", "X", source="t", identifiers={"ror": "not-a-ror"})
    with pytest.raises(ValueError):
        EntityDAL.resolve(conn, "author", "X", source="t")


# --- builder ---------------------------------------------------------------

def test_builder_creates_typed_nodes_and_edges_with_provenance(conn):
    result = GraphBuilder(conn).ingest(full_record())
    assert result.paper_created and result.authors == 2
    assert result.references_linked == 2 and result.references_skipped == 1
    counts = {r[0]: r[1] for r in conn.execute("SELECT edge_type, COUNT(*) FROM graph_edges GROUP BY edge_type")}
    assert counts == {"AUTHORED_BY": 2, "AFFILIATED_WITH": 1, "STUDIES_CONCEPT": 1,
                      "USES_METHODOLOGY": 1, "USES_DATASET": 1, "CITES": 2}
    # No affiliation edge is invented for the author without one.
    assert conn.execute("""SELECT COUNT(*) FROM graph_edges e JOIN authors a ON e.src_id = 'author:' || a.id
                           WHERE a.name = 'Wei Zhang' AND e.edge_type = 'AFFILIATED_WITH'""").fetchone()[0] == 0
    positions = [r[0] for r in conn.execute(
        "SELECT json_extract(attributes, '$.position') FROM graph_edges WHERE edge_type = 'AUTHORED_BY' ORDER BY 1")]
    assert positions == [1, 2]
    affiliation = conn.execute("SELECT context_paper_id FROM graph_edges WHERE edge_type = 'AFFILIATED_WITH'").fetchone()[0]
    assert affiliation == result.paper_id
    mention = conn.execute("""SELECT v.evidence_type, v.extraction_method, v.evidence_text FROM graph_edges e
                              JOIN graph_edge_evidence v ON v.edge_id = e.id WHERE e.edge_type = 'USES_METHODOLOGY'""").fetchone()
    assert tuple(mention) == ("text_mention", "gazetteer:v1", "We apply graph neural networks.")
    refs = conn.execute("SELECT record_status, COUNT(*) FROM papers GROUP BY 1").fetchall()
    assert {tuple(r) for r in refs} == {("complete", 1), ("reference_only", 2)}


def test_reingesting_is_idempotent(conn):
    builder = GraphBuilder(conn)
    builder.ingest(full_record())
    snapshot = [conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in
                ("papers", "authors", "institutions", "concepts", "graph_nodes", "graph_edges",
                 "graph_edge_evidence", "author_provenance", "paper_provenance", "paper_identifiers")]
    again = builder.ingest(full_record())
    assert not again.paper_created and again.edges_created == 0 and again.edges_confirmed == 8
    assert snapshot == [conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in
                        ("papers", "authors", "institutions", "concepts", "graph_nodes", "graph_edges",
                         "graph_edge_evidence", "author_provenance", "paper_provenance", "paper_identifiers")]


def test_same_paper_from_second_source_reuses_authors_and_adds_evidence(conn):
    builder = GraphBuilder(conn)
    builder.ingest(record(authors=[AuthorInput(name="Wei Zhang"), AuthorInput(name="Ann Lee")]))
    builder.ingest(record(source="Crossref", source_record_id="crossref:1", doi="https://doi.org/10.1000/GNN",
                          authors=[AuthorInput(name="Wei Zhang", orcid=ORCID_A), AuthorInput(name="Ann Lee")]))
    assert conn.execute("SELECT COUNT(*) FROM authors").fetchone()[0] == 2
    assert conn.execute("SELECT orcid FROM authors WHERE name = 'Wei Zhang'").fetchone()[0] == ORCID_A
    sources = conn.execute("""SELECT COUNT(DISTINCT v.source) FROM graph_edge_evidence v JOIN graph_edges e
                              ON e.id = v.edge_id WHERE e.edge_type = 'AUTHORED_BY'""").fetchone()[0]
    assert sources == 2


def test_same_name_on_different_papers_stays_separate_authors(conn):
    builder = GraphBuilder(conn)
    builder.ingest(record(authors=[AuthorInput(name="Wei Zhang")]))
    builder.ingest(record(doi="10.1000/other", title="Another unrelated paper entirely",
                          source_record_id="pmc:2", authors=[AuthorInput(name="Wei Zhang")]))
    assert conn.execute("SELECT COUNT(*) FROM authors WHERE name = 'Wei Zhang'").fetchone()[0] == 2
    assert conn.execute("SELECT reason FROM author_identity_candidates").fetchone()[0] == "same_name"


def test_invalid_orcid_is_dropped_not_attached(conn):
    result = GraphBuilder(conn).ingest(record(authors=[AuthorInput(name="Bad Id", orcid="0000-0002-1825-0098")]))
    assert result.authors == 1 and any("ORCID ignored" in w for w in result.warnings)
    assert conn.execute("SELECT orcid FROM authors").fetchone()[0] is None


def test_record_without_authors_or_metadata_creates_only_the_paper(conn):
    result = GraphBuilder(conn).ingest(PaperRecord(source="arXiv", title="Bare record", arxiv_id="2101.00009"))
    assert result.paper_created and edge_count(conn) == 0
    assert conn.execute("SELECT COUNT(*) FROM graph_nodes").fetchone()[0] == 1


def test_self_reference_is_skipped(conn):
    result = GraphBuilder(conn).ingest(record(references=[PaperRef(doi="10.1000/GNN")]))
    assert edge_count(conn, "CITES") == 0 and result.warnings


def test_citing_papers_point_at_the_cited_paper(conn):
    builder = GraphBuilder(conn)
    target = builder.ingest(record()).paper_id
    result = builder.add_citing_papers(target, [PaperRef(pmid="5"), PaperRef(title="no id")], source="Europe PMC")
    assert result.references_linked == 1 and result.references_skipped == 1
    src, dst = conn.execute("SELECT src_id, dst_id FROM graph_edges WHERE edge_type = 'CITES'").fetchone()
    assert dst == f"paper:{target}" and src != dst


def test_relationship_assertions_need_evidence(conn):
    builder = GraphBuilder(conn)
    a = builder.ingest(record()).paper_id
    b = builder.ingest(record(doi="10.1000/b", title="Second paper", source_record_id="pmc:2")).paper_id
    with pytest.raises(ValueError):
        builder.assert_relationship("EXTENDS", a, b, source="manual", evidence_text="  ")
    with pytest.raises(ValueError):
        builder.assert_relationship("CITES", a, b, source="manual", evidence_text="x")
    assert builder.assert_relationship("EXTENDS", a, b, source="manual", evidence_text="Section 2 extends B.")
    assert edge_count(conn, "EXTENDS") == 1


def test_gazetteer_records_mentions_conservatively():
    text = ("We train a graph neural network on CIFAR-10. Results beat a CNN baseline. "
            "The GAN-free model was tested on COCO.")
    assert find_mentions(text, "methodology") == [("Graph neural network", "We train a graph neural network on CIFAR-10.")]
    assert [n for n, _ in find_mentions(text, "dataset")] == ["CIFAR-10"]
    assert find_mentions("", "dataset") == []


# --- traversal ---------------------------------------------------------------

@pytest.fixture
def chain(conn):
    """p0 -> p1 -> p2 -> p3 -> p0 (a citation cycle), plus authors and a shared concept."""
    ids = []
    for i in range(4):
        conn.execute("INSERT INTO papers (id, source, title, year) VALUES (?, 'x', ?, ?)", (f"p{i}", f"Paper {i}", 2020 + i))
        ids.append(f"paper:p{i}")
    for i in range(4):
        GraphEdgeDAL.upsert(conn, "CITES", ids[i], ids[(i + 1) % 4], source="t", evidence_type="reference_list")
    conn.execute("INSERT INTO authors (id, name) VALUES ('a1', 'Ann'), ('a2', 'Bob')")
    GraphEdgeDAL.upsert(conn, "AUTHORED_BY", ids[0], "author:a1", source="t", evidence_type="source_metadata")
    GraphEdgeDAL.upsert(conn, "AUTHORED_BY", ids[2], "author:a1", source="t", evidence_type="source_metadata")
    GraphEdgeDAL.upsert(conn, "AUTHORED_BY", ids[2], "author:a2", source="t", evidence_type="source_metadata")
    conn.execute("INSERT INTO concepts (id, label, name_key) VALUES ('c1', 'Retrieval', 'retrieval')")
    GraphEdgeDAL.upsert(conn, "STUDIES_CONCEPT", ids[0], "concept:c1", source="t", evidence_type="source_metadata")
    GraphEdgeDAL.upsert(conn, "STUDIES_CONCEPT", ids[1], "concept:c1", source="t", evidence_type="source_metadata")
    return ids


def test_neighborhood_respects_depth_and_terminates_on_cycles(conn, chain):
    one = queries.neighborhood(conn, ["paper:p0"], depth=1)
    assert {n["id"] for n in one["nodes"]} == {"paper:p0", "paper:p1", "paper:p3", "author:a1", "concept:c1"}
    assert {n["id"]: n["depth"] for n in one["nodes"]}["paper:p0"] == 0
    three = queries.neighborhood(conn, ["paper:p0"], depth=3)
    assert len(three["nodes"]) == 7 and not three["truncated"]  # every node in the fixture
    assert all(e["source"] in {n["id"] for n in three["nodes"]} for e in three["edges"])


def test_neighborhood_limits_and_filters(conn, chain):
    limited = queries.neighborhood(conn, ["paper:p0"], depth=3, limit=3)
    assert len(limited["nodes"]) == 3 and limited["truncated"]
    assert limited["nodes"][0]["id"] == "paper:p0"
    cites_only = queries.neighborhood(conn, ["paper:p0"], depth=1, edge_types=["CITES"])
    assert {n["id"] for n in cites_only["nodes"]} == {"paper:p0", "paper:p1", "paper:p3"}
    assert {e["type"] for e in cites_only["edges"]} == {"CITES"}
    papers_only = queries.neighborhood(conn, ["author:a1"], depth=1, node_types=["paper"])
    assert {n["type"] for n in papers_only["nodes"]} == {"paper", "author"}  # seed kept
    with pytest.raises(ValueError):
        queries.neighborhood(conn, ["paper:p0"], edge_types=["LIKES"])


def test_citation_walk_follows_direction(conn, chain):
    refs = queries.citations(conn, "paper:p0", direction="references", depth=2)
    assert {n["id"]: n["depth"] for n in refs["nodes"]} == {"paper:p0": 0, "paper:p1": 1, "paper:p2": 2}
    cited_by = queries.citations(conn, "paper:p0", direction="cited_by", depth=1)
    assert {n["id"] for n in cited_by["nodes"]} == {"paper:p0", "paper:p3"}
    assert cited_by["counts"] == {"references_in_graph": 1, "cited_by_in_graph": 1}
    assert all(e["type"] == "CITES" for e in refs["edges"])


def test_connection_finds_shortest_path_with_edges(conn, chain):
    path = queries.connection(conn, "author:a2", "concept:c1")
    assert path["found"] and path["length"] == 3
    assert [n["id"] for n in path["path"]][0] == "author:a2" and path["path"][-1]["id"] == "concept:c1"
    assert len(path["edges"]) == 3
    assert not queries.connection(conn, "author:a2", "concept:c1", max_depth=2)["found"]
    conn.execute("INSERT INTO datasets (id, name, name_key) VALUES ('d1', 'Island', 'island')")
    assert not queries.connection(conn, "paper:p0", "dataset:d1")["found"]


def test_related_papers_report_each_signal(conn, chain):
    related = {r["paper"]["id"]: r["signals"] for r in queries.related_papers(conn, "paper:p0")}
    assert related["paper:p1"] == {"shared_concept": 1, "direct_citation": 1}
    assert related["paper:p2"] == {"shared_author": 1}
    assert "paper:p0" not in related


def test_author_network_and_concept_overview(conn, chain):
    net = queries.author_network(conn, "author:a1")
    assert net["papers"] == 2 and net["coauthors"] == [{"id": "author:a2", "shared_papers": 1}]
    concept = queries.concept_overview(conn, "concept:c1")
    assert {p["id"] for p in concept["papers"]} == {"paper:p0", "paper:p1"}


def test_stats_are_computed_from_the_graph(conn, chain):
    s = queries.stats(conn)
    assert s["nodes"]["paper"] == 4 and s["nodes"]["author"] == 2 and s["nodes"]["dataset"] == 0
    assert s["edges"]["CITES"] == 4 and s["edges"]["EXTENDS"] == 0
    assert s["most_connected"][0]["id"] in {"paper:p0", "paper:p2"}
    assert all(r["citations_in_graph"] == 1 for r in s["most_cited_in_graph"])


def test_external_citation_counts_stay_separate_from_graph_counts(conn):
    GraphBuilder(conn).ingest(record(external_citation_count=1234))
    paper = conn.execute("SELECT id FROM graph_nodes WHERE node_type = 'paper'").fetchone()[0]
    details = queries.node_details(conn, paper)
    assert details["external_citation_counts"] == [{"source": "Europe PMC", "count": 1234, "provenance": "external"}]
    assert details["citations_in_graph"] == {"cited_by": 0, "references": 0, "provenance": "calculated"}
