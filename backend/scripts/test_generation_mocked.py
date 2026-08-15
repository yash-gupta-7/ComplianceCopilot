"""Unit-style check for task-5 generation + refusal logic, with the Groq
call mocked out.

Why mocked: this sandbox's network proxy allowlists pypi.org/HF-style hosts
for package installs but not api.groq.com (confirmed via curl -- a 403 from
the proxy itself, same class of restriction as the huggingface.co block
documented for task 3). There is no way to reach the real Groq API from
this sandbox. Retrieval is NOT mocked -- it runs against the real local
Postgres + tfidf-embedded corpus, so these tests exercise the actual
retrieval -> refusal-gate wiring end to end; only the outbound LLM call
itself is faked. Live Groq behavior (does the model actually follow the
system prompt, does its structured output validate, is its judgment
sensible) still needs verification in a networked environment before
submission -- this script proves the harness around the LLM call is
correct, not that the LLM's own output will be.
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal  # noqa: E402
from app.generation import generator  # noqa: E402


def _fake_completion(args: dict):
    """Build an object shaped like a Groq ChatCompletion with one submit_answer tool call."""
    tool_call = SimpleNamespace(function=SimpleNamespace(name="submit_answer", arguments=json.dumps(args)))
    message = SimpleNamespace(tool_calls=[tool_call])
    choice = SimpleNamespace(message=message)
    usage = SimpleNamespace(prompt_tokens=0, completion_tokens=0)
    return SimpleNamespace(choices=[choice], usage=usage)


def run_case(name, db, question, mock_response_builder, expect_llm_called=True):
    print(f"\n{'=' * 100}\n{name}\nQ: {question}")
    call_count = {"n": 0}

    class FakeCompletions:
        def create(self, **kwargs):
            call_count["n"] += 1
            return mock_response_builder(kwargs)

    class FakeChat:
        completions = FakeCompletions()

    class FakeClient:
        chat = FakeChat()

    with patch.object(generator, "_get_client", return_value=FakeClient()):
        result = generator.generate_answer(db, question)

    r = result.response
    print(
        f"  llm_called={call_count['n'] > 0} (expected {expect_llm_called})  "
        f"retrieval_confident={result.retrieval_confident}  llm_sufficient_context={result.llm_sufficient_context}"
    )
    print(f"  refused={r.refused}  confidence={r.confidence}")
    if r.refused:
        print(f"  refusal_reason: {r.refusal_reason}")
    else:
        print(f"  answer: {r.answer}")
        print(f"  citations: {[(c.doc_code, c.clause_no) for c in r.citations]}")
    if expect_llm_called is not None:
        assert (call_count["n"] > 0) == expect_llm_called, "LLM-called expectation mismatch!"
    return result


db = SessionLocal()

# A. Good retrieval, LLM confidently answers -> should NOT be refused.
def build_good(kwargs):
    return _fake_completion({
        "sufficient_context": True,
        "answer": "Yes, MFA is mandatory for remote access per the Information Security Policy.",
        "citations": [{
            "document_id": 1, "doc_code": "NFS-POL-002", "title": "Information Security Policy",
            "entity": "Northwind Financial Services Pvt. Ltd.", "status": "current",
            "clause_no": "3.3", "snippet": "Multi-factor authentication is mandatory for all remote access.",
        }],
        "confidence": 0.95,
    })

r_a = run_case(
    "A: good retrieval + confident LLM -> answered",
    db, "Is multi-factor authentication mandatory for remote access?", build_good,
)
assert r_a.response.refused is False

# B. Good retrieval, but LLM itself reports insufficient context -> refused.
def build_llm_refuses(kwargs):
    return _fake_completion({"sufficient_context": False, "answer": None, "citations": [], "confidence": 0.0})

r_b = run_case(
    "B: good retrieval + LLM says insufficient -> refused (LLM signal)",
    db, "Is multi-factor authentication mandatory for remote access?", build_llm_refuses,
)
assert r_b.response.refused is True

# C. Unanswerable question -- combined check should catch an overconfident LLM
# even if it hallucinates a confident-sounding answer, because retrieval itself
# won't be confident.
def build_llm_hallucinates(kwargs):
    return _fake_completion({
        "sufficient_context": True,
        "answer": "Office parking is allocated on a first-come, first-served basis.",
        "citations": [{
            "document_id": 1, "doc_code": "NFS-POL-004", "title": "Acceptable Use Policy",
            "entity": "Northwind Financial Services Pvt. Ltd.", "status": "current",
            "clause_no": "2.1", "snippet": "office parking",
        }],
        "confidence": 0.8,
    })

r_c = run_case(
    "C: unanswerable question + LLM hallucinates confidently -> refused (retrieval signal catches it)",
    db, "What is the company's policy on office parking allocation?", build_llm_hallucinates,
    expect_llm_called=None,  # checked manually below -- depends on whether any chunks come back at all
)
assert r_c.response.refused is True, "combined refusal gate should have caught the hallucinated answer"

# D. Malformed tool-call arguments -> must not crash, must be treated as a refusal.
def build_malformed(kwargs):
    tool_call = SimpleNamespace(function=SimpleNamespace(name="submit_answer", arguments="{not valid json"))
    message = SimpleNamespace(tool_calls=[tool_call])
    usage = SimpleNamespace(prompt_tokens=0, completion_tokens=0)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)

r_d = run_case(
    "D: malformed tool-call JSON -> graceful refusal, no crash",
    db, "Is multi-factor authentication mandatory for remote access?", build_malformed,
)
assert r_d.response.refused is True

# E. Doc-code-named question -> doc-code boost should make retrieval_confident
# True even though we don't control the raw vector similarity here.
r_e = run_case(
    "E: doc-code-named question -> boost makes retrieval confident",
    db, "What does NFS-POL-008 say about destroying physical media?", build_good,
)
assert r_e.retrieval_confident is True

print(f"\n{'=' * 100}\nAll assertions passed.")
db.close()
