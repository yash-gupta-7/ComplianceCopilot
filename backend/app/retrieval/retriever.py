"""Hybrid retrieval: pgvector cosine search + BM25 keyword search, fused with
Reciprocal Rank Fusion (RRF).

Why hybrid: this corpus is full of exact identifiers -- doc codes
("NFS-POL-011"), clause numbers ("clause 1.2"), entity names -- that keyword
search nails and embeddings alone sometimes miss, especially with the
tfidf fallback backend. RRF is used instead of a weighted score blend
because vector cosine-similarity and BM25 scores live on different, awkward
scales; RRF only needs each method's *ranking*, not comparable scores,
which makes the fusion robust regardless of which embedding backend is
active.

One gap discovered while testing: a question that names a doc code directly
("what does NFS-POL-008 say about...") doesn't reliably surface that
document's OWN clauses, because a policy almost never cites its own code
inside its body text -- only OTHER documents that reference it do (e.g.
POL-001's disposal clause cites NFS-POL-008 by name, so it outranks
POL-008's own content on a naive search). _doc_code_boost handles this: if
the query names a doc code, the target document's own best-matching chunks
are pulled in and given a strong RRF bonus.
"""
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.ingestion.embedder import embed_query
from app.models import Chunk, Document
from app.retrieval import bm25_index

RRF_K = 60  # standard constant from the RRF literature; not sensitive to tuning
DOC_CODE_RE = re.compile(r"\bNFS-[A-Z]+-\d+(?:-A)?\b", re.IGNORECASE)
DOC_CODE_BOOST = 1.0  # dwarfs any normal RRF score (~0.03), so a named doc's own chunks float to the top


@dataclass
class RetrievedChunk:
    chunk_id: int
    document_id: int
    doc_code: str
    title: str
    entity: str
    doc_type: str
    status: str
    clause_no: str | None
    heading: str | None
    text: str
    rrf_score: float
    vector_similarity: float | None  # None if this chunk wasn't in the vector top-k
    vector_rank: int | None
    bm25_score: float | None  # None if this chunk wasn't in the BM25 top-k
    bm25_rank: int | None


def _vector_search(db: Session, query_vec: list[float], top_k: int) -> list[tuple[int, float]]:
    """Returns [(chunk_id, cosine_similarity), ...] best first."""
    rows = db.execute(
        select(Chunk.id, Chunk.embedding.cosine_distance(query_vec).label("dist"))
        .order_by(Chunk.embedding.cosine_distance(query_vec))
        .limit(top_k)
    ).all()
    return [(r.id, 1.0 - r.dist) for r in rows]


def _doc_code_boost_ids(db: Session, query: str, query_vec: list[float], per_doc_top_k: int = 3) -> set[int]:
    """If the query names one or more doc codes, return the chunk ids of
    that document's own best-matching (by vector similarity) clauses."""
    codes = {m.group(0).upper() for m in DOC_CODE_RE.finditer(query)}
    if not codes:
        return set()
    boosted: set[int] = set()
    for code in codes:
        rows = db.execute(
            select(Chunk.id)
            .where(Chunk.doc_code == code)
            .order_by(Chunk.embedding.cosine_distance(query_vec))
            .limit(per_doc_top_k)
        ).all()
        boosted.update(r.id for r in rows)
    return boosted


def retrieve(db: Session, query: str, top_k_final: int | None = None) -> list[RetrievedChunk]:
    top_k_final = top_k_final or settings.top_k_final

    query_vec = embed_query(query)
    vector_hits = _vector_search(db, query_vec, settings.top_k_vector)
    bm25_hits = bm25_index.search(db, query, settings.top_k_bm25)
    boosted_ids = _doc_code_boost_ids(db, query, query_vec)

    vector_rank = {cid: i + 1 for i, (cid, _) in enumerate(vector_hits)}
    vector_sim = dict(vector_hits)
    bm25_rank = {cid: i + 1 for i, (cid, _) in enumerate(bm25_hits)}
    bm25_score = dict(bm25_hits)

    all_ids = set(vector_rank) | set(bm25_rank) | boosted_ids
    if not all_ids:
        return []

    rrf_scores: dict[int, float] = {}
    for cid in all_ids:
        score = 0.0
        if cid in vector_rank:
            score += 1.0 / (RRF_K + vector_rank[cid])
        if cid in bm25_rank:
            score += 1.0 / (RRF_K + bm25_rank[cid])
        if cid in boosted_ids:
            score += DOC_CODE_BOOST
        rrf_scores[cid] = score

    ranked_ids = sorted(all_ids, key=lambda cid: rrf_scores[cid], reverse=True)[:top_k_final]

    # Fetch full chunk + document info for the winners, in one query.
    rows = (
        db.execute(
            select(
                Chunk.id,
                Chunk.document_id,
                Chunk.doc_code,
                Chunk.entity,
                Chunk.doc_type,
                Chunk.status,
                Chunk.clause_no,
                Chunk.heading,
                Chunk.text,
                Document.title,
            )
            .join(Document, Document.id == Chunk.document_id)
            .where(Chunk.id.in_(ranked_ids))
        )
        .all()
    )
    rows_by_id = {r.id: r for r in rows}

    results = []
    for cid in ranked_ids:
        r = rows_by_id[cid]
        results.append(
            RetrievedChunk(
                chunk_id=r.id,
                document_id=r.document_id,
                doc_code=r.doc_code,
                title=r.title,
                entity=r.entity,
                doc_type=r.doc_type,
                status=r.status,
                clause_no=r.clause_no,
                heading=r.heading,
                text=r.text,
                rrf_score=rrf_scores[cid],
                vector_similarity=vector_sim.get(cid),
                vector_rank=vector_rank.get(cid),
                bm25_score=bm25_score.get(cid),
                bm25_rank=bm25_rank.get(cid),
            )
        )
    return results
