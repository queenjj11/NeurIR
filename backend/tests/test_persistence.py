import os
from pathlib import Path

from fastapi.testclient import TestClient

from app.database import connection, get_schema_version, init_db
from app.main import app


def test_default_path_is_fixed_and_independent_of_working_directory(tmp_path, monkeypatch):
    monkeypatch.delenv("NEURIR_DB_PATH", raising=False)
    first = connection.get_db_path()
    monkeypatch.chdir(tmp_path)
    assert connection.get_db_path() == first
    path = Path(first)
    assert path.is_absolute() and path.parent.name == "data" and path.parent.parent.name == "backend"
    monkeypatch.setenv("NEURIR_DB_PATH", "")
    assert connection.get_db_path() == first


def test_graph_data_survives_api_restarts(temp_db):
    record = {"records": [{"source": "manual", "title": "Persistent paper record", "doi": "10.1000/persist",
                           "authors": [{"name": "Ann Lee"}], "references": [{"doi": "10.1000/ref"}]}]}
    with TestClient(app) as client:
        assert client.post("/api/graph/ingest/records", json=record).status_code == 200
        before = client.get("/api/graph/stats").json()
    assert os.path.exists(temp_db)
    with TestClient(app) as client:  # a second process start runs init_db again
        after = client.get("/api/graph/stats").json()
        assert client.get("/api/diagnostics").json()["database"]["path"] == temp_db
    assert after == before and after["nodes"]["paper"] == 2 and after["total_edges"] == 2
    assert init_db(temp_db) == []
    assert get_schema_version(temp_db) == "0.8.0"
