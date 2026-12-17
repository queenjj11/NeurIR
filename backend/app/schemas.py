from pydantic import BaseModel, Field
from typing import Literal

class AuthorDetail(BaseModel):
    """Author metadata exactly as the provider reported it."""
    name: str
    orcid: str | None = None
    identifiers: dict[str, str] = Field(default_factory=dict)
    affiliations: list[str] = Field(default_factory=list)


class Subject(BaseModel):
    """A subject term from provider metadata (arXiv category, MeSH heading, author keyword)."""
    label: str
    vocabulary: str
    code: str | None = None


class Paper(BaseModel):
    id: str
    title: str
    abstract: str = ""
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str = ""
    source: Literal["arXiv", "Europe PMC", "Crossref"]
    url: str
    doi: str | None = None
    citation_count: int | None = None
    score: float = 0.0
    lexical_score: float | None = None
    dense_score: float | None = None
    rrf_score: float | None = None
    cross_encoder_score: float | None = None
    score_components: dict = Field(default_factory=dict)
    rank_details: dict = Field(default_factory=dict)
    evidence: str = ""
    external_ids: dict[str, str] = Field(default_factory=dict)
    author_details: list[AuthorDetail] = Field(default_factory=list)
    subjects: list[Subject] = Field(default_factory=list)

class SearchResponse(BaseModel):
    query: str
    total: int
    papers: list[Paper]
    elapsed_ms: float
    mode: str
    note: str | None = None
    diagnostics: dict = Field(default_factory=dict)

class SimilarRequest(BaseModel):
    text: str = Field(min_length=10, max_length=12000)
    limit: int = Field(default=10, ge=1, le=30)
