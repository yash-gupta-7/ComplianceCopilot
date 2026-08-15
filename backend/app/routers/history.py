"""GET /history -- recent past queries, for the frontend's optional history
view and for eyeballing behavior during manual testing. Not the eval script
(task 8 reads/writes its own results); this is just a transparency window
into what query_history has recorded.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import QueryHistory
from app.schemas import HistoryItem, HistoryResponse, ReviewRequest

router = APIRouter()


def _to_item(r: QueryHistory) -> HistoryItem:
    return HistoryItem(
        id=r.id,
        question=r.question,
        answer=r.answer,
        citations=r.citations,
        confidence=r.confidence if r.confidence is not None else 0.0,
        refused=r.refused,
        refusal_reason=r.refusal_reason,
        review_status=r.review_status,
        model_name=r.model_name,
        latency_ms=r.latency_ms,
        prompt_tokens=r.prompt_tokens,
        completion_tokens=r.completion_tokens,
        estimated_cost_usd=r.estimated_cost_usd,
        created_at=r.created_at,
    )


@router.get("/history", response_model=HistoryResponse)
def history(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)) -> HistoryResponse:
    rows = (
        db.execute(select(QueryHistory).order_by(QueryHistory.created_at.desc()).limit(limit))
        .scalars()
        .all()
    )
    return HistoryResponse(items=[_to_item(r) for r in rows])


@router.patch("/history/{item_id}/review", response_model=HistoryItem)
def review(item_id: int, req: ReviewRequest, db: Session = Depends(get_db)) -> HistoryItem:
    row = db.get(QueryHistory, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="No query with that id")
    row.review_status = req.status
    db.commit()
    db.refresh(row)
    return _to_item(row)
