"""In-memory BM25 keyword index over all chunks.

Why a Python-side BM25 instead of Postgres full-text search: this corpus is
small (~1000 chunks), the whole index is a few MB in memory, and rank-bm25
gives us direct control over tokenization -- specifically, keeping doc codes
like "nfs-pol-001" and clause-adjacent numbers as single tokens, which is
exactly the kind of exact-identifier matching semantic embeddings alone can
miss (see the retrieval architecture decision: hybrid vector + BM25).

Built once per process and cached. Call refresh() after re-ingesting.
"""
import re
from dataclasses import dataclass

from rank_bm25 import BM25Okapi
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Chunk

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*")


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


@dataclass
class Bm25Corpus:
    chunk_ids: list[int]
    bm25: BM25Okapi


_cache: Bm25Corpus | None = None


def _build(db: Session) -> Bm25Corpus:
    rows = db.execute(select(Chunk.id, Chunk.text).order_by(Chunk.id)).all()
    chunk_ids = [r.id for r in rows]
    tokenized = [tokenize(r.text) for r in rows]
    return Bm25Corpus(chunk_ids=chunk_ids, bm25=BM25Okapi(tokenized))


def get_bm25_corpus(db: Session) -> Bm25Corpus:
    global _cache
    if _cache is None:
        _cache = _build(db)
    return _cache


def refresh(db: Session) -> None:
    """Force a rebuild (call after re-ingesting documents)."""
    global _cache
    _cache = _build(db)


def search(db: Session, query: str, top_k: int) -> list[tuple[int, float]]:
    """Returns [(chunk_id, bm25_score), ...] for the top_k highest-scoring
    chunks, best first. Scores are BM25 raw scores -- comparable within this
    one query's results, not across different queries."""
    corpus = get_bm25_corpus(db)
    if not corpus.chunk_ids:
        return []
    scores = corpus.bm25.get_scores(tokenize(query))
    ranked = sorted(zip(corpus.chunk_ids, scores), key=lambda p: p[1], reverse=True)
    return [(cid, score) for cid, score in ranked[:top_k] if score > 0]
