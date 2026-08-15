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
        "description": (
            "Compute a concrete deadline date/time from a reference date and an offset "
            "(e.g. 'discovered 2026-03-01T09:00, must report within 4 hours'). Use this "
            "whenever answering the question requires an actual calendar date/time, "
            "instead of doing the date arithmetic yourself -- LLMs are unreliable at it."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "reference_date": {
                    "type": "string",
                    "description": "ISO 8601 date or datetime, e.g. '2026-03-01' or '2026-03-01T09:00:00'",
                },
                "amount": {"type": "number", "description": "Size of the offset, e.g. 4"},
                "unit": {
                    "type": "string",
                    "enum": ["hours", "days", "weeks"],
                    "description": "Unit the offset is expressed in, exactly as stated in the policy excerpt",
                },
            },
            "required": ["reference_date", "amount", "unit"],
        },
    },
}

SUBMIT_ANSWER_TOOL = {
    "type": "function",
    "function": {
        "name": "submit_answer",
        "description": "Submit the final structured answer to the compliance question.",
        "parameters": {
            "type": "object",
            "properties": {
                "sufficient_context": {
                    "type": "boolean",
                    "description": "true only if the provided excerpts let you answer the question concretely",
                },
                "answer": {
                    "type": ["string", "null"],
                    "description": "The answer text, or null if sufficient_context is false",
                },
                "citations": {
                    "type": "array",
                    "items": CITATION_SCHEMA,
                    "description": "Excerpts relied on; empty if sufficient_context is false",
                },
                "confidence": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 1,
                },
            },
            "required": ["sufficient_context", "answer", "citations", "confidence"],
        },
    },
}
