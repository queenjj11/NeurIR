import os

import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "neural: runs real model inference (needs backend/requirements-neural.txt "
                                       "and NEURIR_RUN_NEURAL_TESTS=1; downloads models on first use)")


@pytest.fixture(autouse=True)
def _no_real_models_by_default(request, monkeypatch):
    """Unit tests never load neural models implicitly, so results do not depend on the environment.

    Tests marked ``neural`` opt back in and perform real inference.
    """
    # test_retrieval.py configures the original re-ranker's model settings itself.
    if request.node.get_closest_marker("neural") is None and request.module.__name__ != "test_retrieval":
        monkeypatch.setenv("NEURIR_DENSE_ENABLED", "false")
        monkeypatch.setenv("NEURIR_CROSS_ENCODER_ENABLED", "false")


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """Path to a throwaway database; NEURIR_DB_PATH points at it for this test only."""
    db_path = str(tmp_path / "test.db")
    monkeypatch.setenv("NEURIR_DB_PATH", db_path)
    return db_path
