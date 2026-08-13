"""Quick manual sanity check (not part of the app): embeds a couple of test
questions with the currently-configured backend and prints the top vector
matches, to eyeball whether ranking looks sensible before building the real
retrieval module in task 4.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.ingestion.embedder import embed_query  # noqa: E402
from app.models import Chunk  # noqa: E402

QUESTIONS = [
    "How quickly must a suspected data breach be reported to the DPO?",
    "What is the retention period for financial transaction records?",
    "Is multi-factor authentication mandatory for remote access?",
]

db = SessionLocal()
for q in QUESTIONS:
    vec = embed_query(q)
    rows = db.execute(
        select(Chunk.doc_code, Chunk.clause_no, Chunk.entity, Chunk.text, Chunk.embedding.cosine_distance(vec).label("dist"))
        .order_by(Chunk.embedding.cosine_distance(vec))
        .limit(5)
    ).all()
    print(f"\n=== {q} ===")
    for r in rows:
        print(f"  [{1 - r.dist:.3f}] {r.doc_code} {r.clause_no or '-':>6}  ({r.entity[:20]})  {r.text[:100]}")
db.close()
