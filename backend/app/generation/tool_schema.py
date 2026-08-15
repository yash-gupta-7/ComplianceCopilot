"""JSON schema for the Groq tool-calling / structured-output contract.

Hand-written rather than derived from the Pydantic models in app/schemas.py:
the tool schema needs a couple of fields (sufficient_context) that are an
implementation detail of the generation step, not part of the public API
response shape, and hand-writing it avoids fighting Pydantic's $defs/$ref
output (which some tool-calling backends handle inconsistently) for a schema
this small.
"""

CITATION_SCHEMA = {
    "type": "object",
    "properties": {
        "document_id": {"type": "integer"},
        "doc_code": {"type": "string"},
        "title": {"type": "string"},
        "entity": {"type": "string"},
        "status": {"type": "string"},
        "clause_no": {"type": ["string", "null"]},
        "snippet": {"type": "string"},
    },
    "required": ["document_id", "doc_code", "title", "entity", "status", "clause_no", "snippet"],
}

COMPUTE_DEADLINE_TOOL = {
    "type": "function",
    "function": {
        "name": "compute_deadline",
        "description": "Compute a concrete deadline from a reference date and an offset. See system prompt for when to use this.",
        "parameters": {
            "type": "object",
            "properties": {
                "reference_date": {"type": "string", "description": "ISO 8601 date/datetime"},
                "amount": {"type": "number"},
                "unit": {"type": "string", "enum": ["hours", "days", "weeks"]},
            },
            "required": ["reference_date", "amount", "unit"],
        },
    },
}

# Field-level rules (sufficient_context/answer/citations/confidence) are covered
# in full in SYSTEM_PROMPT -- not duplicated here, this just defines shape.
SUBMIT_ANSWER_TOOL = {
    "type": "function",
    "function": {
        "name": "submit_answer",
        "description": "Submit the final structured answer. See system prompt for field rules.",
        "parameters": {
            "type": "object",
            "properties": {
                "sufficient_context": {"type": "boolean"},
                "answer": {"type": ["string", "null"]},
                "citations": {"type": "array", "items": CITATION_SCHEMA},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            },
            "required": ["sufficient_context", "answer", "citations", "confidence"],
        },
    },
}
