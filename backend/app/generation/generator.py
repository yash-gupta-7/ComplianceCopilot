"""Generation step: retrieve -> call Groq (structured tool-calling) -> combined
refusal gate -> QueryResponse.

Refusal is a combined check (per the confirmed architecture decision), not
either signal alone:
  1. Retrieval signal: is there at least one chunk with a decent vector
     similarity, OR did the query explicitly name a doc code that got
     boosted (a strong, deliberate signal the right document was found even
     if its raw cosine similarity is unremarkable)?
  2. LLM signal: does the model itself, having read the actual excerpts,
     believe they answer the question (`sufficient_context`)?
Both must hold for an answer to be returned. This is stricter than either
check alone -- a topically-similar-but-not-actually-relevant retrieval
shouldn't get an answer just because the model hallucinates confidence, and
a real answer shouldn't get refused just because embedding similarity on
the tfidf fallback backend happens to score low for unusual phrasing.
"""
import json
from dataclasses import dataclass, field
from functools import lru_cache

import groq
from groq import Groq
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.config import settings
from app.generation.prompt import SYSTEM_PROMPT, build_user_message
from app.generation.tool_schema import SUBMIT_ANSWER_TOOL
from app.retrieval import retriever
from app.retrieval.retriever import DOC_CODE_BOOST, RetrievedChunk
from app.schemas import Citation, QueryResponse


class GenerationUnavailableError(Exception):
    """Raised when the Groq API itself couldn't be reached/completed a
    request (network error, timeout, rate limit, 5xx, auth failure, ...).

    Deliberately distinct from a "refusal": a refusal means the model (or
    retrieval) looked at the question and the corpus and concluded it
    can't be answered -- a real, grounded judgment. This means we never
    got to ask. Silently reporting an outage as "no relevant policy
    content was found" would be actively misleading in a compliance tool
    -- callers (the API layer, the eval script) should surface this as a
    service problem, not a refusal.
    """


class _RawAnswer(BaseModel):
    sufficient_context: bool
    answer: str | None = None
    citations: list[Citation] = []
    confidence: float


@dataclass
class GenerationResult:
    """Everything worth persisting/inspecting for one query, not just the
    public API response -- used by the /query endpoint to fill in
    query_history's retrieved_chunks/retrieval_score/groundedness_check
    columns."""

    response: QueryResponse
    retrieved_chunks: list[RetrievedChunk] = field(default_factory=list)
    retrieval_confident: bool = False
    llm_sufficient_context: bool | None = None  # None if the LLM was never called
    raw_llm_confidence: float | None = None
    best_vector_similarity: float | None = None  # the raw score behind retrieval_confident


@lru_cache(maxsize=1)
def _get_client() -> Groq:
    return Groq(api_key=settings.groq_api_key)


def _best_vector_similarity(chunks: list[RetrievedChunk]) -> float | None:
    sims = [c.vector_similarity for c in chunks if c.vector_similarity is not None]
    return max(sims) if sims else None


def _retrieval_confident(chunks: list[RetrievedChunk], best_sim: float | None) -> bool:
    if not chunks:
        return False
    if any(c.rrf_score >= DOC_CODE_BOOST for c in chunks):
        return True  # explicit doc-code match -- trust it regardless of raw similarity
    return (best_sim or 0.0) >= settings.min_retrieval_score


def _call_llm(question: str, chunks: list[RetrievedChunk]) -> _RawAnswer:
    client = _get_client()
    try:
        completion = client.chat.completions.create(
            model=settings.groq_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_message(question, chunks)},
            ],
            tools=[SUBMIT_ANSWER_TOOL],
            tool_choice={"type": "function", "function": {"name": "submit_answer"}},
            temperature=0.1,
        )
    except groq.APIError as e:
        # Covers APIConnectionError, APITimeoutError, RateLimitError,
        # InternalServerError, AuthenticationError, etc. -- anything that
        # means we couldn't complete the round trip to Groq at all.
        raise GenerationUnavailableError(f"Groq API call failed: {e}") from e
    tool_calls = completion.choices[0].message.tool_calls
    if not tool_calls:
        # Model ignored tool_choice (shouldn't happen, but don't crash the request).
        return _RawAnswer(sufficient_context=False, answer=None, citations=[], confidence=0.0)
    args_raw = tool_calls[0].function.arguments
    try:
        args = json.loads(args_raw)
        return _RawAnswer.model_validate(args)
    except (json.JSONDecodeError, ValidationError) as e:
        # Model returned malformed structured output -- treat as a refusal
        # rather than crashing the request or fabricating a fallback answer.
        return _RawAnswer(
            sufficient_context=False, answer=None, citations=[], confidence=0.0,
        )


def generate_answer(db: Session, question: str, top_k_final: int | None = None) -> GenerationResult:
    chunks = retriever.retrieve(db, question, top_k_final=top_k_final)

    if not chunks:
        return GenerationResult(
            response=QueryResponse(
                answer=None, citations=[], confidence=0.0,
                refused=True, refusal_reason="No relevant policy content was found for this question.",
            ),
            retrieved_chunks=[],
            retrieval_confident=False,
            llm_sufficient_context=None,
            raw_llm_confidence=None,
            best_vector_similarity=None,
        )

    best_sim = _best_vector_similarity(chunks)
    retrieval_ok = _retrieval_confident(chunks, best_sim)
    raw = _call_llm(question, chunks)
    refused = (not retrieval_ok) or (not raw.sufficient_context)

    if refused:
        if not retrieval_ok and not raw.sufficient_context:
            reason = "Neither the retrieval step nor the model found enough relevant, on-topic content in the policy corpus to answer this confidently."
        elif not retrieval_ok:
            reason = "No sufficiently relevant policy content was found for this question."
        else:
            reason = "The model reviewed the retrieved excerpts and determined they don't actually answer this question."
        response = QueryResponse(answer=None, citations=[], confidence=0.0, refused=True, refusal_reason=reason)
    else:
        response = QueryResponse(
            answer=raw.answer, citations=raw.citations, confidence=raw.confidence,
            refused=False, refusal_reason=None,
        )

    return GenerationResult(
        response=response,
        retrieved_chunks=chunks,
        retrieval_confident=retrieval_ok,
        llm_sufficient_context=raw.sufficient_context,
        raw_llm_confidence=raw.confidence,
        best_vector_similarity=best_sim,
    )
