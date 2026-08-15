"""Integration check (not part of the app) for task-6 FastAPI endpoints.
Hits the real app through FastAPI's TestClient -- real routing, real Pydantic
validation, real Postgres reads/writes via query_history -- with only the
Groq call mocked out (same reason as task 5: this sandbox can't reach
api.groq.com). Exercises /health, /query (answered case and refused case),
and /history.
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.generation import generator  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def _fake_completion(args: dict):
    tool_call = SimpleNamespace(function=SimpleNamespace(name="submit_answer", arguments=json.dumps(args)))
    message = SimpleNamespace(tool_calls=[tool_call])
    usage = SimpleNamespace(prompt_tokens=0, completion_tokens=0)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


class FakeClient:
    """Configurable per-call response via a module-level queue."""
    _next_response = None

    class chat:
        class completions:
            @staticmethod
            def create(**kwargs):
                return FakeClient._next_response


print("=== /health ===")
r = client.get("/health")
assert r.status_code == 200 and r.json() == {"status": "ok"}, r.text
print("  ok:", r.json())

print("\n=== POST /query (answerable) ===")
FakeClient._next_response = _fake_completion({
    "sufficient_context": True,
    "answer": "Yes, MFA is mandatory for remote access.",
    "citations": [{
        "document_id": 1, "doc_code": "NFS-POL-002", "title": "Information Security Policy",
        "entity": "Northwind Financial Services Pvt. Ltd.", "status": "current",
        "clause_no": "3.3", "snippet": "Multi-factor authentication is mandatory for all remote access.",
    }],
    "confidence": 0.95,
})
with patch.object(generator, "_get_client", return_value=FakeClient()):
    r = client.post("/query", json={"question": "Is multi-factor authentication mandatory for remote access?"})
assert r.status_code == 200, r.text
body = r.json()
print(f"  status={r.status_code}  refused={body['refused']}  confidence={body['confidence']}")
print(f"  answer: {body['answer']}")
assert body["refused"] is False
assert len(body["citations"]) == 1

print("\n=== POST /query (unanswerable -> refused) ===")
with patch.object(generator, "_get_client", return_value=FakeClient()):
    r = client.post("/query", json={"question": "What is the company's policy on office parking allocation?"})
assert r.status_code == 200, r.text
body = r.json()
print(f"  status={r.status_code}  refused={body['refused']}  reason={body['refusal_reason']}")
assert body["refused"] is True
assert body["answer"] is None

print("\n=== POST /query validation (empty question -> 422) ===")
r = client.post("/query", json={"question": ""})
print(f"  status={r.status_code}")
assert r.status_code == 422

print("\n=== GET /history ===")
r = client.get("/history?limit=5")
assert r.status_code == 200, r.text
items = r.json()["items"]
print(f"  status={r.status_code}  {len(items)} items, most recent: {items[0]['question'][:60]!r}")
assert len(items) >= 1
assert items[0]["question"] == "What is the company's policy on office parking allocation?"

print("\nAll assertions passed.")
