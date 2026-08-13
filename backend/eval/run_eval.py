"""Runnable evaluation script (task 8's core deliverable): runs every
question in eval/questions.py through the real pipeline (retrieval +
generation, exactly what /query does) and scores three things:

  1. retrieval hit rate   -- did retrieval surface the expected document(s)?
                              (independent of Groq -- always measurable)
  2. refusal correctness  -- did the app refuse exactly when it should?
  3. citation accuracy    -- for answered questions, are the citations on
                              the correct document(s), avoiding the known
                              traps (superseded/guidance/wrong-entity)?

Generation availability is tracked and reported separately from correctness:
if Groq can't be reached (GenerationUnavailableError), that question's
refusal/citation checks are marked unavailable rather than silently scored
as a failure or a pass -- an outage is not the same thing as a wrong answer.

Usage:
    cd backend && source .venv/bin/activate && set -a && source ../.env && set +a
    python -m eval.run_eval               # human-readable report to stdout
    python -m eval.run_eval --json out.json  # also write machine-readable results
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal  # noqa: E402
from app.generation.generator import GenerationUnavailableError, generate_answer  # noqa: E402
from app.retrieval import retriever  # noqa: E402
from eval.questions import QUESTIONS  # noqa: E402


def _retrieval_hit(question: dict, retrieved_codes: set[str]) -> bool:
    if question["expect_refusal"]:
        return True  # not scored -- no expected doc for an unanswerable question
    expected = set(question["expected_docs"])
    if question["doc_match"] == "all":
        return expected.issubset(retrieved_codes)
    return bool(expected & retrieved_codes)


def _citation_correct(question: dict, cited_codes: set[str]) -> bool:
    if cited_codes & set(question["forbidden_docs"]):
        return False
    expected = set(question["expected_docs"])
    if not expected:
        return True
    if question["doc_match"] == "all":
        return expected.issubset(cited_codes)
    return bool(expected & cited_codes)


def run() -> list[dict]:
    db = SessionLocal()
    results = []
    try:
        for q in QUESTIONS:
            # Retrieval is checked independently of generation -- it needs no
            # Groq call, so it's always a real, live measurement in any
            # environment, including this build sandbox.
            retrieved = retriever.retrieve(db, q["question"])
            retrieved_codes = {c.doc_code for c in retrieved}
            retrieval_hit = _retrieval_hit(q, retrieved_codes)

            row = {
                "id": q["id"],
                "question": q["question"],
                "expect_refusal": q["expect_refusal"],
                "retrieval_hit": retrieval_hit,
                "retrieved_doc_codes": sorted(retrieved_codes),
                "generation_available": None,
                "refused": None,
                "refusal_correct": None,
                "answer": None,
                "confidence": None,
                "citation_doc_codes": [],
                "citation_correct": None,
            }

            try:
                result = generate_answer(db, q["question"])
            except GenerationUnavailableError as e:
                row["generation_available"] = False
                row["generation_error"] = str(e)
                results.append(row)
                continue

            row["generation_available"] = True
            resp = result.response
            row["refused"] = resp.refused
            row["refusal_correct"] = resp.refused == q["expect_refusal"]
            row["answer"] = resp.answer
            row["confidence"] = resp.confidence
            cited_codes = {c.doc_code for c in resp.citations}
            row["citation_doc_codes"] = sorted(cited_codes)
            if not resp.refused:
                row["citation_correct"] = _citation_correct(q, cited_codes)
            results.append(row)
    finally:
        db.close()
    return results


def summarize(results: list[dict]) -> dict:
    n = len(results)
    retrieval_hits = sum(1 for r in results if r["retrieval_hit"])
    available = [r for r in results if r["generation_available"]]
    unavailable_n = n - len(available)
    refusal_scored = [r for r in available if r["refusal_correct"] is not None]
    refusal_correct_n = sum(1 for r in refusal_scored if r["refusal_correct"])
    citation_scored = [r for r in available if r["citation_correct"] is not None]
    citation_correct_n = sum(1 for r in citation_scored if r["citation_correct"])
    return {
        "total_questions": n,
        "retrieval_hit_rate": retrieval_hits / n if n else None,
        "generation_unavailable_count": unavailable_n,
        "refusal_correctness": (refusal_correct_n / len(refusal_scored)) if refusal_scored else None,
        "citation_accuracy": (citation_correct_n / len(citation_scored)) if citation_scored else None,
    }


def print_report(results: list[dict], summary: dict) -> None:
    print(f"\n{'=' * 100}\nCompliance Copilot -- Evaluation Report\n{'=' * 100}")
    for r in results:
        print(f"\n[{r['id']}] {r['question']}")
        if not r["generation_available"]:
            print(f"  GENERATION UNAVAILABLE -- {r.get('generation_error', 'unknown error')}")
            print(f"  retrieval_hit={r['retrieval_hit']}  retrieved={r['retrieved_doc_codes']}")
            continue
        ok = "OK" if r["refusal_correct"] else "FAIL"
        print(f"  refusal: expected={r['expect_refusal']} actual={r['refused']}  [{ok}]")
        print(f"  retrieval_hit={r['retrieval_hit']}  retrieved={r['retrieved_doc_codes']}")
        if not r["refused"]:
            cite_ok = "OK" if r["citation_correct"] else "FAIL"
            print(f"  citations={r['citation_doc_codes']}  [{cite_ok}]  confidence={r['confidence']}")
            print(f"  answer: {r['answer']}")

    print(f"\n{'=' * 100}\nSummary\n{'=' * 100}")
    print(f"  total questions:              {summary['total_questions']}")
    print(f"  retrieval hit rate:           {_pct(summary['retrieval_hit_rate'])}")
    print(f"  generation unavailable:       {summary['generation_unavailable_count']} question(s)")
    print(f"  refusal correctness:         {_pct(summary['refusal_correctness'])}")
    print(f"  citation accuracy:            {_pct(summary['citation_accuracy'])}")
    if summary["generation_unavailable_count"]:
        print(
            "\n  NOTE: refusal correctness / citation accuracy are computed only over questions "
            "where generation was available -- an outage is excluded, not counted as a failure."
        )


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.0f}%"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", help="also write full results + summary to this JSON file")
    args = parser.parse_args()

    results = run()
    summary = summarize(results)
    print_report(results, summary)

    if args.json:
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "summary": summary,
            "results": results,
        }
        Path(args.json).write_text(json.dumps(payload, indent=2))
        print(f"\nWrote {args.json}")
