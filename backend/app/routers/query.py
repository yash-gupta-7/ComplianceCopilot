"""POST /query -- the core endpoint: retrieve, generate, apply the refusal
gate, persist the full turn (including retrieved context and both refusal
signals) to query_history, and return the { answer, citations[], confidence }
contract.
"""
import time
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.generation.generator import GenerationUnavailableError, generate_answer
from app.models import QueryHistory
from app.schemas import QueryRequest, QueryResponse

router = APIRouter()


@router.post("/query", response_model=QueryResponse)
def query(req: QueryRequest, db: Session = Depends(get_db)) -> QueryResponse:
    start = time.monotonic()
    try:
        result = generate_answer(db, req.question)
    except GenerationUnavailableError as e:
        # Not a refusal -- we couldn't even ask the model. Don't persist a
        # query_history row for a turn that never completed; surface it as
        # a service error so the frontend can distinguish "the corpus
        # doesn't say" from "try again in a moment."
        raise HTTPException(status_code=503, detail=f"Generation temporarily unavailable: {e}") from e
    latency_ms = int((time.monotonic() - start) * 1000)

    history_row = QueryHistory(
        question=req.question,
        answer=result.response.answer,
        refused=result.response.refused,
        refusal_reason=result.response.refusal_reason,
        confidence=result.response.confidence,
        citations=[c.model_dump() for c in result.response.citations],
        retrieved_chunks=[asdict(c) for c in result.retrieved_chunks],
        retrieval_score=result.best_vector_similarity,
        groundedness_check={
            "retrieval_confident": result.retrieval_confident,
            "llm_sufficient_context": result.llm_sufficient_context,
            "raw_llm_confidence": result.raw_llm_confidence,
            "tool_calls": result.tool_calls,
            "used_fallback_key": result.used_fallback_key,
        },
        model_name=settings.groq_model,
        latency_ms=latency_ms,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        estimated_cost_usd=result.estimated_cost_usd,
    )
    db.add(history_row)
    db.commit()
    db.refresh(history_row)

    return result.response.model_copy(update={"id": history_row.id, "review_status": history_row.review_status})
