"""GET /history -- recent past queries, for the frontend's optional history
view and for eyeballing behavior during manual testing. Not the eval script
(task 8 reads/writes its own results); this is just a transparency window
into what query_history has recorded.
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import QueryHistory
from app.schemas import HistoryItem, HistoryResponse

router = APIRouter()


@router.get("/history", response_model=HistoryResponse)
def history(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)) -> HistoryResponse:
    rows = (
        db.execute(select(QueryHistory).order_by(QueryHistory.created_at.desc()).limit(limit))
        .scalars()
        .all()
    )
    items = [
        HistoryItem(
            id=r.id,
            question=r.question,
            answer=r.answer,
            citations=r.citations,
            confidence=r.confidence if r.confidence is not None else 0.0,
            refused=r.refused,
            refusal_reason=r.refusal_reason,
            created_at=r.created_at,
        )
        for r in rows
    ]
    return HistoryResponse(items=items)
