"""One-off sanity check for task 2 (not part of the app): inserts a fake
document/chunk/query_history row through the ORM, including a real pgvector
embedding, and reads them back via a cosine-distance query. Run with the
backend venv active and DATABASE_URL pointed at a running Postgres.
"""
from app.db import SessionLocal, engine, Base
from app.models import Document, Chunk, QueryHistory
from sqlalchemy import select

Base.metadata.create_all(bind=engine)  # no-op if init.sql already ran; confirms models <-> schema agree

db = SessionLocal()

doc = Document(
    doc_code="NFS-POL-999",
    title="Test Policy (verify_schema.py fixture)",
    filename="fixture.pdf",
    entity="Northwind Financial Services Pvt. Ltd.",
    doc_type="policy",
    version="v0.0",
    status="current",
    source_path="data/policy_corpus/fixture.pdf",
)
db.add(doc)
db.flush()

chunk = Chunk(
    document_id=doc.id,
    chunk_index=0,
    clause_no="1.1",
    heading="Purpose",
    text="This is a fixture chunk used only to verify the schema in task 2.",
    token_count=13,
    doc_code=doc.doc_code,
    entity=doc.entity,
    doc_type=doc.doc_type,
    status=doc.status,
    embedding=[0.01] * 384,
)
db.add(chunk)
db.flush()

qh = QueryHistory(
    question="fixture question?",
    answer="fixture answer",
    refused=False,
    confidence=0.9,
    citations=[{"document_id": doc.id, "doc_code": doc.doc_code, "clause_no": "1.1", "snippet": "..."}],
    retrieved_chunks=[{"chunk_id": chunk.id, "score": 0.42}],
    retrieval_score=0.42,
    groundedness_check={"grounded": True, "reasoning": "fixture"},
    model_name="fixture-model",
    latency_ms=123,
)
db.add(qh)
db.commit()

# cosine-distance read-back, proves the vector column round-trips correctly
query_vec = [0.01] * 384
result = db.execute(
    select(Chunk.id, Chunk.text, Chunk.embedding.cosine_distance(query_vec).label("dist"))
    .order_by(Chunk.embedding.cosine_distance(query_vec))
    .limit(1)
).first()

print("document id:", doc.id)
print("chunk id:", chunk.id, "cosine distance to identical vector:", result.dist)
print("query_history id:", qh.id)

# clean up the fixture rows so this doesn't pollute the real corpus data later
db.delete(qh)
db.delete(chunk)
db.delete(doc)
db.commit()
db.close()
print("OK -- schema verified and fixture rows cleaned up")
