"""Tests for database layer."""

import pytest
import os
from app.database import init_db, get_db, get_schema_version
from app.database.models import PaperDAL, AuthorDAL, ExtractionDAL, RelationshipDAL

def test_database_initialization(temp_db):
    """Test database initialization."""
    init_db(temp_db)
    from app.database.migrations import MIGRATIONS, ordered_versions
    assert get_schema_version(temp_db) == ordered_versions(MIGRATIONS)[-1]

def test_paper_creation(temp_db):
    """Test creating and retrieving papers."""
    init_db(temp_db)
    
    with get_db(temp_db) as conn:
        paper_id = PaperDAL.create(conn, {
            "source": "arXiv",
            "title": "Test Paper",
            "abstract": "A test abstract",
            "url": "https://arxiv.org/abs/1234.5678",
            "doi": "10.1234/test",
            "year": 2024,
            "venue": "arXiv preprint"
        })
        
        paper = PaperDAL.get(conn, paper_id)
        assert paper is not None
        assert paper["title"] == "Test Paper"
        assert paper["source"] == "arXiv"

def test_author_creation_and_resolution(temp_db):
    """The same ORCID resolves to one author even when the name differs."""
    init_db(temp_db)

    with get_db(temp_db) as conn:
        first = AuthorDAL.resolve(conn, "John Smith", source="test", orcid="0000-0002-1825-0097")
        second = AuthorDAL.resolve(conn, "J. Smith", source="test", orcid="https://orcid.org/0000-0002-1825-0097")
        assert first.author_id == second.author_id
        assert second.matched_by == "orcid"

def test_extraction_create_and_retrieve(temp_db):
    """Test information extraction storage."""
    init_db(temp_db)
    
    with get_db(temp_db) as conn:
        # Create a paper first
        paper_id = PaperDAL.create(conn, {
            "source": "arXiv",
            "title": "Machine Learning Methods",
            "url": "https://arxiv.org/abs/1234.5678",
        })
        
        # Create extraction
        extraction_id = ExtractionDAL.create_or_update(conn, paper_id, {
            "research_question": "How do transformers improve NLP?",
            "methodology": "Neural networks with attention",
            "main_findings": "Attention mechanisms are powerful",
            "confidence_score": 0.85,
        })
        
        # Retrieve extraction
        extraction = ExtractionDAL.get(conn, paper_id)
        assert extraction is not None
        assert extraction["research_question"] == "How do transformers improve NLP?"
        assert extraction["confidence_score"] == 0.85

def test_paper_count(temp_db):
    """Test paper counting."""
    init_db(temp_db)
    
    with get_db(temp_db) as conn:
        assert PaperDAL.count(conn) == 0
        
        for i in range(5):
            PaperDAL.create(conn, {
                "source": "arXiv",
                "title": f"Paper {i}",
                "url": f"https://arxiv.org/abs/{i}.5678",
            })
        
        assert PaperDAL.count(conn) == 5
