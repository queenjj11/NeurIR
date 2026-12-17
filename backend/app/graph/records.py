"""Normalised input records for graph construction (also the ingest API's request body)."""

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class AffiliationInput(BaseModel):
    name: str = Field(min_length=1, max_length=500)
    ror: Optional[str] = None


class AuthorInput(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    orcid: Optional[str] = None
    identifiers: dict[str, str] = Field(default_factory=dict)
    affiliations: list[AffiliationInput] = Field(default_factory=list, max_length=20)


class EntityInput(BaseModel):
    """A concept, methodology or dataset attached to a paper, with where the claim came from."""
    name: str = Field(min_length=1, max_length=300)
    identifiers: dict[str, str] = Field(default_factory=dict)
    evidence_type: Literal["source_metadata", "text_mention", "asserted"] = "asserted"
    evidence_text: Optional[str] = Field(default=None, max_length=2000)
    extraction_method: Optional[str] = Field(default=None, max_length=100)
    confidence: Optional[float] = Field(default=None, ge=0, le=1)


class PaperRef(BaseModel):
    """A paper known only by reference; it needs at least one identifier."""
    title: Optional[str] = Field(default=None, max_length=1000)
    year: Optional[int] = None
    doi: Optional[str] = None
    arxiv_id: Optional[str] = None
    pmid: Optional[str] = None
    pmcid: Optional[str] = None
    url: Optional[str] = None
    identifiers: dict[str, str] = Field(default_factory=dict)


class PaperRecord(PaperRef):
    source: str = Field(min_length=1, max_length=80)
    source_record_id: Optional[str] = Field(default=None, max_length=200)
    abstract: Optional[str] = Field(default=None, max_length=50000)
    venue: Optional[str] = Field(default=None, max_length=500)
    external_citation_count: Optional[int] = Field(default=None, ge=0)
    authors: list[AuthorInput] = Field(default_factory=list, max_length=200)
    concepts: list[EntityInput] = Field(default_factory=list, max_length=100)
    methodologies: list[EntityInput] = Field(default_factory=list, max_length=100)
    datasets: list[EntityInput] = Field(default_factory=list, max_length=100)
    references: list[PaperRef] = Field(default_factory=list, max_length=2000)

    @field_validator("source")
    @classmethod
    def _strip(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("source must not be blank")
        return value.strip()
