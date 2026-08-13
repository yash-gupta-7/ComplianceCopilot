"""Pydantic request/response schemas for the API.

The QueryResponse shape here is the `{ answer, citations[], confidence }`
contract from the assignment brief. It's defined now (task 2) so the DB
schema and the API contract agree on what a "citation" is; it'll be the
literal tool-call schema handed to Groq in task 5.
"""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class Citation(BaseModel):
    document_id: int
    doc_code: str
    title: str
    entity: str
    status: str  # 'current' | 'superseded' -- surfaced so the UI/eval can tell if a
    #  citation leans on a superseded document (should only happen if asked about history)
    clause_no: Optional[str] = None
    snippet: str


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)


class QueryResponse(BaseModel):
    answer: Optional[str] = None
    citations: list[Citation] = Field(default_factory=list)
    confidence: float = Field(..., ge=0, le=1)
    refused: bool = False
    refusal_reason: Optional[str] = None


class HistoryItem(BaseModel):
    id: int
    question: str
    answer: Optional[str] = None
    citations: list[Citation] = Field(default_factory=list)
    confidence: float
    refused: bool
    refusal_reason: Optional[str] = None
    created_at: datetime


class HistoryResponse(BaseModel):
    items: list[HistoryItem]
