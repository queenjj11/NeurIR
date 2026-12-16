import pytest


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Path to a throwaway database; NEURIR_DB_PATH points at it for this test only."""
    db_path = str(tmp_path / "test.db")
    monkeypatch.setenv("NEURIR_DB_PATH", db_path)
    return db_path
