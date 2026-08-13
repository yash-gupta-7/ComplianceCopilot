"""Manual check (not part of the app) for the task-4 hybrid retriever.
Prints vector-only, BM25-only, and fused RRF results side by side so the
value of fusion is visible, plus an unanswerable question to see what
"nothing relevant" looks like score-wise (feeds the refusal threshold in
task 5).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal  # noqa: E402
from app.retrieval.retriever import retrieve  # noqa: E402

QUESTIONS = [
    "How quickly must a suspected data breach be reported to the DPO?",
    "What is the retention period for financial transaction records?",
    "Is multi-factor authentication mandatory for remote access?",
    "What does NFS-POL-008 say about destroying physical media?",
    "What is the company's policy on office parking allocation?",  # unanswerable
]

db = SessionLocal()
for q in QUESTIONS:
    results = retrieve(db, q)  # uses settings.top_k_final
    print(f"\n=== {q} ===")
    if not results:
        print("  (no results)")
        continue
    for r in results:
        vs = f"{r.vector_similarity:.3f}" if r.vector_similarity is not None else "  -  "
        bs = f"{r.bm25_score:.2f}" if r.bm25_score is not None else "  -  "
        print(
            f"  rrf={r.rrf_score:.4f}  vec={vs}(#{r.vector_rank or '-'})  "
            f"bm25={bs}(#{r.bm25_rank or '-'})  {r.doc_code} {r.clause_no or '-':>6} "
            f"[{r.status}] ({r.entity[:18]})  {r.text[:80]}"
        )
db.close()
