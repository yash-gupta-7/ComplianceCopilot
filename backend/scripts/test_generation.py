"""Manual check (not part of the app) for task-5 generation + refusal logic --
makes REAL calls to the Groq API. Runs a handful of questions -- including
the corpus's deliberate traps and one genuinely unanswerable question --
through generate_answer() and prints the full structured response plus the
internal retrieval/LLM signals that fed the refusal decision.

Requires GROQ_API_KEY to be set and outbound network access to
api.groq.com. This build sandbox's proxy blocks api.groq.com (confirmed via
curl -- a 403 from the proxy itself), so this script could not be run here;
scripts/test_generation_mocked.py exercises the same code path with the
Groq call mocked out instead. Run this one in a normal environment (e.g.
your own machine, or after deploying to Render) to verify the live model
behavior before final submission.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal  # noqa: E402
from app.generation.generator import generate_answer  # noqa: E402

QUESTIONS = [
    "How quickly must a suspected data breach be reported to the DPO?",
    "How quickly must a suspected data breach be reported for Northwind Payments (Singapore)?",
    "Is multi-factor authentication mandatory for remote access?",
    "What is the retention period for financial transaction records?",
    "What does NFS-POL-008 say about destroying physical media?",
    "What was the breach notification window under the old, superseded data protection policy?",
    "What is the company's policy on office parking allocation?",  # unanswerable
]

db = SessionLocal()
for q in QUESTIONS:
    result = generate_answer(db, q)
    r = result.response
    print(f"\n{'=' * 100}\nQ: {q}")
    print(
        f"  retrieval_confident={result.retrieval_confident}  "
        f"llm_sufficient_context={result.llm_sufficient_context}  "
        f"raw_llm_confidence={result.raw_llm_confidence}"
    )
    print(f"  refused={r.refused}  confidence={r.confidence}")
    if r.refused:
        print(f"  refusal_reason: {r.refusal_reason}")
    else:
        print(f"  answer: {r.answer}")
        print(f"  citations ({len(r.citations)}):")
        for c in r.citations:
            print(f"    - {c.doc_code} {c.clause_no} [{c.status}] ({c.entity[:25]}): {c.snippet[:100]}")
db.close()
