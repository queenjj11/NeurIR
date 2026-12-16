"""Pytest configuration and fixtures."""

import pytest
import tempfile
import os

@pytest.fixture
def temp_db():
    """Provide a temporary database for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        os.environ["NEURIR_DB_PATH"] = db_path
        yield db_path
        # Cleanup
        if os.path.exists(db_path):
            os.remove(db_path)
