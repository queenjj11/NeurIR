import sqlite3

import pytest

from app.database import get_db, get_schema_version, init_db
from app.database import migrations as m
from app.database.migrations import ordered_versions, parse_version

LATEST = ordered_versions(m.MIGRATIONS)[-1]
PRE_IDENTITY = {v: f for v, f in m.MIGRATIONS.items() if parse_version(v) < (0, 5, 0)}


def tables(db_path):
    with get_db(db_path) as conn:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def applied(db_path):
    with get_db(db_path) as conn:
        return [r[0] for r in conn.execute("SELECT version FROM _migrations ORDER BY id")]


def test_versions_sort_numerically_not_as_strings():
    shuffled = ["0.10.0", "1.0.0", "0.2.0", "0.9.0", "0.1.0", "0.4.0"]
    assert ordered_versions(shuffled) == ["0.1.0", "0.2.0", "0.4.0", "0.9.0", "0.10.0", "1.0.0"]
    assert sorted(shuffled) != ordered_versions(shuffled)


@pytest.mark.parametrize("bad", ["1.0", "v1.0.0", "1.0.0-rc1", "01.0.0", "", "1.0.0.0"])
def test_invalid_versions_rejected(bad):
    with pytest.raises(ValueError):
        parse_version(bad)


def test_duplicate_version_registration_rejected():
    with pytest.raises(ValueError):
        m.migration("0.1.0")(lambda conn: None)


def test_migrations_execute_in_semantic_order(temp_db, monkeypatch):
    calls = []
    registry = {v: (lambda conn, v=v: calls.append(v)) for v in ["0.10.0", "0.9.0", "1.0.0", "0.2.0", "0.1.0", "0.4.0"]}
    monkeypatch.setattr(m, "MIGRATIONS", registry)
    init_db(temp_db)
    assert calls == ["0.1.0", "0.2.0", "0.4.0", "0.9.0", "0.10.0", "1.0.0"]
    assert get_schema_version(temp_db) == "1.0.0"


def test_schema_version_is_numeric_max(temp_db, monkeypatch):
    monkeypatch.setattr(m, "MIGRATIONS", {"0.9.0": lambda c: None, "0.10.0": lambda c: None})
    init_db(temp_db)
    assert get_schema_version(temp_db) == "0.10.0"


def test_fresh_database_gets_every_migration(temp_db):
    assert init_db(temp_db) == ordered_versions(m.MIGRATIONS)
    assert applied(temp_db) == ordered_versions(m.MIGRATIONS)
    assert get_schema_version(temp_db) == LATEST
    assert {"papers", "authors", "author_identifiers", "experiments"} <= tables(temp_db)


def test_fully_migrated_database_is_left_alone(temp_db):
    init_db(temp_db)
    assert init_db(temp_db) == []
    assert applied(temp_db) == ordered_versions(m.MIGRATIONS)


def test_repeated_initialization_never_reruns_a_migration(temp_db, monkeypatch):
    calls = []
    monkeypatch.setitem(m.MIGRATIONS, "99.0.0", lambda conn: calls.append(1))
    for _ in range(3):
        init_db(temp_db)
    assert calls == [1]


def test_existing_database_receives_pending_migrations(temp_db, monkeypatch):
    monkeypatch.setattr(m, "MIGRATIONS", PRE_IDENTITY)
    init_db(temp_db)
    assert get_schema_version(temp_db) == "0.4.0"
    assert "author_identifiers" not in tables(temp_db)
    monkeypatch.undo()

    assert init_db(temp_db) == [v for v in ordered_versions(m.MIGRATIONS) if parse_version(v) > (0, 4, 0)]
    assert get_schema_version(temp_db) == LATEST
    assert "author_identifiers" in tables(temp_db)


def test_failed_migration_rolls_back_completely(temp_db, monkeypatch):
    init_db(temp_db)
    with get_db(temp_db) as conn:
        conn.execute("INSERT INTO concepts (id, label) VALUES ('c1', 'attention')")

    def broken(conn):
        conn.execute("CREATE TABLE half_done (x)")
        conn.execute("ALTER TABLE concepts ADD COLUMN extra TEXT")
        conn.execute("UPDATE concepts SET label = 'corrupted'")
        raise RuntimeError("boom")

    monkeypatch.setitem(m.MIGRATIONS, "99.0.0", broken)
    with pytest.raises(RuntimeError, match="boom"):
        init_db(temp_db)

    assert "half_done" not in tables(temp_db)
    assert get_schema_version(temp_db) == LATEST
    with get_db(temp_db) as conn:
        columns = [r[1] for r in conn.execute("PRAGMA table_info(concepts)")]
        assert "extra" not in columns
        assert conn.execute("SELECT label FROM concepts WHERE id = 'c1'").fetchone()[0] == "attention"


def test_failure_stops_later_migrations(temp_db, monkeypatch):
    ran = []
    monkeypatch.setitem(m.MIGRATIONS, "98.0.0", lambda conn: (_ for _ in ()).throw(ValueError("bad")))
    monkeypatch.setitem(m.MIGRATIONS, "99.0.0", lambda conn: ran.append(1))
    with pytest.raises(ValueError):
        init_db(temp_db)
    assert ran == []
    assert get_schema_version(temp_db) == LATEST


def test_migration_that_commits_itself_is_rejected(temp_db, monkeypatch):
    init_db(temp_db)
    monkeypatch.setitem(m.MIGRATIONS, "99.0.0", lambda conn: conn.execute("COMMIT"))
    with pytest.raises(RuntimeError, match="ended the transaction"):
        init_db(temp_db)
    assert "99.0.0" not in applied(temp_db)


def test_refuses_database_from_newer_build(temp_db):
    init_db(temp_db)
    with get_db(temp_db) as conn:
        conn.execute("INSERT INTO _migrations (version) VALUES ('99.0.0')")
    with pytest.raises(RuntimeError, match="does not know about"):
        init_db(temp_db)


def test_upgrade_preserves_existing_data(temp_db, monkeypatch):
    monkeypatch.setattr(m, "MIGRATIONS", PRE_IDENTITY)
    init_db(temp_db)
    with get_db(temp_db) as conn:
        conn.execute("INSERT INTO papers (id, source, title, url) VALUES ('p1', 'arXiv', 'Kept paper', 'https://arxiv.org/abs/1')")
        conn.execute(
            "INSERT INTO authors (id, name, orcid, normalized_name) VALUES "
            "('a1', 'José Núñez', 'https://orcid.org/0000-0002-1825-0097', 'josé núñez'), "
            "('a2', 'Wei Zhang', NULL, 'wei zhang'), "
            "('a3', 'Bad Orcid', '0000-0002-1825-0098', 'bad orcid')"
        )
        conn.execute("INSERT INTO authored_by (paper_id, author_id, author_position) VALUES ('p1', 'a1', 1)")
    monkeypatch.undo()

    init_db(temp_db)
    with get_db(temp_db) as conn:
        assert conn.execute("SELECT title FROM papers WHERE id = 'p1'").fetchone()[0] == "Kept paper"
        edge = conn.execute(
            "SELECT e.src_id, e.dst_id, json_extract(e.attributes, '$.position'), v.source, v.evidence_type "
            "FROM graph_edges e JOIN graph_edge_evidence v ON v.edge_id = e.id WHERE e.edge_type = 'AUTHORED_BY'"
        ).fetchone()
        assert tuple(edge) == ("paper:p1", "author:a1", 1, "legacy", "legacy")
        assert "authored_by" not in {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert [tuple(r) for r in conn.execute("SELECT scheme, value FROM paper_identifiers WHERE paper_id = 'p1'")] == [("url", "https://arxiv.org/abs/1")]
        rows = {r["id"]: r for r in conn.execute("SELECT id, name, orcid, normalized_name, identity_status FROM authors")}
        assert rows["a1"]["name"] == "José Núñez"
        assert rows["a1"]["orcid"] == "0000-0002-1825-0097"
        assert rows["a1"]["normalized_name"] == "jose nunez"
        assert rows["a1"]["identity_status"] == "resolved"
        assert rows["a2"]["identity_status"] == "unresolved"
        assert rows["a3"]["identity_status"] == "unresolved"
        assert rows["a3"]["orcid"] == "0000-0002-1825-0098"
        identifiers = conn.execute("SELECT scheme, value, author_id FROM author_identifiers").fetchall()
        assert [tuple(r) for r in identifiers] == [("orcid", "0000-0002-1825-0097", "a1")]
        assert conn.execute("SELECT COUNT(*) FROM author_provenance WHERE matched_by = 'legacy_import'").fetchone()[0] == 3


def test_connections_enforce_foreign_keys_and_wal(temp_db):
    init_db(temp_db)
    with get_db(temp_db) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO paper_identifiers (scheme, value, paper_id) VALUES ('doi', '10.1/x', 'missing')")


def test_schema_version_before_initialization(temp_db):
    assert get_schema_version(temp_db) == "not_initialized"
