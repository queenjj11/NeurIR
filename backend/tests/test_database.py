"""Tests for database layer."""

import pytest
import os
from app.database import init_db, get_db, get_schema_version
from app.database.models import PaperDAL, AuthorDAL, ExtractionDAL, RelationshipDAL

def test_database_initialization(temp_db):
    """Test database initialization."""
    init_db(temp_db)
    version = get_schema_version(temp_db)
    assert version == "0.4.0"  # Latest migration version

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
    """Test author creation with deduplication."""
    init_db(temp_db)
    
    with get_db(temp_db) as conn:
        # Create author
        author_id1 = AuthorDAL.create_or_get(conn, "John Smith", orcid="0000-0001-2345-6789")
        
        # Retrieve same author by ORCID
        author_id2 = AuthorDAL.create_or_get(conn, "Different Name", orcid="0000-0001-2345-6789")
        
        # Should return same ID (ORCID match)
        assert author_id1 == author_id2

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
