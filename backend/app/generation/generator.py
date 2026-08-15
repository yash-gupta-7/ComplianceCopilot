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
from datetime import datetime, timedelta
from functools import lru_cache

import groq
from groq import Groq
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.config import settings
from app.generation.prompt import SYSTEM_PROMPT, build_user_message
from app.generation.tool_schema import COMPUTE_DEADLINE_TOOL, SUBMIT_ANSWER_TOOL
from app.retrieval import retriever
from app.retrieval.retriever import DOC_CODE_BOOST, RetrievedChunk
from app.schemas import Citation, QueryResponse

# Hard cap on tool-call round trips per question: 1 optional compute_deadline
# call, then submit_answer is force-chosen. Prevents a runaway loop if the
# model keeps calling tools instead of finishing.
MAX_TOOL_ROUNDS = 3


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
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    tool_calls: list[dict] = field(default_factory=list)  # [{name, args, result}], for logging/transparency
    used_fallback_key: bool = False  # true if the primary Groq key failed and the fallback answered instead


@lru_cache(maxsize=1)
def _get_client() -> Groq:
    return Groq(api_key=settings.groq_api_key)


@lru_cache(maxsize=1)
def _get_fallback_client() -> Groq | None:
    return Groq(api_key=settings.groq_api_key_2) if settings.groq_api_key_2 else None


def _create_completion(**kwargs):
    """Try the primary Groq key; on any API error (rate limit, outage, ...)
    fall back to a second key/account if one is configured, rather than
    failing the whole query. Returns (completion, "primary" | "fallback")."""
    try:
        return _get_client().chat.completions.create(**kwargs), "primary"
    except groq.APIError as primary_error:
        fallback = _get_fallback_client()
        if fallback is None:
            raise GenerationUnavailableError(f"Groq API call failed: {primary_error}") from primary_error
        try:
            return fallback.chat.completions.create(**kwargs), "fallback"
        except groq.APIError as fallback_error:
            raise GenerationUnavailableError(
                f"Both Groq API keys failed -- primary: {primary_error}; fallback: {fallback_error}"
            ) from fallback_error


def _best_vector_similarity(chunks: list[RetrievedChunk]) -> float | None:
    sims = [c.vector_similarity for c in chunks if c.vector_similarity is not None]
    return max(sims) if sims else None


def _retrieval_confident(chunks: list[RetrievedChunk], best_sim: float | None) -> bool:
    if not chunks:
        return False
    if any(c.rrf_score >= DOC_CODE_BOOST for c in chunks):
        return True  # explicit doc-code match -- trust it regardless of raw similarity
    return (best_sim or 0.0) >= settings.min_retrieval_score


def _compute_deadline(reference_date: str, amount: float, unit: str) -> dict:
    """Executes the model's compute_deadline tool call locally -- real date
    arithmetic, not something the model has to (unreliably) do itself."""
    try:
        ref = datetime.fromisoformat(reference_date)
    except ValueError:
        return {"error": f"Could not parse reference_date '{reference_date}' as ISO 8601"}
    delta = {"hours": timedelta(hours=amount), "days": timedelta(days=amount), "weeks": timedelta(weeks=amount)}.get(unit)
    if delta is None:
        return {"error": f"Unsupported unit '{unit}'"}
    return {"deadline": (ref + delta).isoformat()}


@dataclass
class _LLMCallResult:
    raw_answer: _RawAnswer
    prompt_tokens: int
    completion_tokens: int
    tool_calls: list[dict]
    used_fallback_key: bool = False


def _call_llm(question: str, chunks: list[RetrievedChunk]) -> _LLMCallResult:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": build_user_message(question, chunks)},
    ]
    prompt_tokens = 0
    completion_tokens = 0
    tool_call_log: list[dict] = []
    used_fallback_key = False

    for round_idx in range(MAX_TOOL_ROUNDS):
        force_submit = round_idx == MAX_TOOL_ROUNDS - 1
        completion, client_label = _create_completion(
            model=settings.groq_model,
            messages=messages,
            tools=[COMPUTE_DEADLINE_TOOL, SUBMIT_ANSWER_TOOL],
            tool_choice=(
                {"type": "function", "function": {"name": "submit_answer"}}
                if force_submit
                else "auto"
            ),
            temperature=0.1,
        )
        used_fallback_key = used_fallback_key or client_label == "fallback"

        if completion.usage:
            prompt_tokens += completion.usage.prompt_tokens
            completion_tokens += completion.usage.completion_tokens

        message = completion.choices[0].message
        calls = message.tool_calls
        if not calls:
            # Model ignored tool_choice (shouldn't happen, but don't crash the request).
            return _LLMCallResult(
                raw_answer=_RawAnswer(sufficient_context=False, answer=None, citations=[], confidence=0.0),
                prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, tool_calls=tool_call_log,
                used_fallback_key=used_fallback_key,
            )

        call = calls[0]
        if call.function.name == "submit_answer":
            try:
                args = json.loads(call.function.arguments)
                raw_answer = _RawAnswer.model_validate(args)
            except (json.JSONDecodeError, ValidationError):
                # Model returned malformed structured output -- treat as a refusal
                # rather than crashing the request or fabricating a fallback answer.
                raw_answer = _RawAnswer(sufficient_context=False, answer=None, citations=[], confidence=0.0)
            return _LLMCallResult(
                raw_answer=raw_answer, prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens, tool_calls=tool_call_log,
                used_fallback_key=used_fallback_key,
            )

        # compute_deadline: execute locally and feed the result back for the next round.
        try:
            tool_args = json.loads(call.function.arguments)
        except json.JSONDecodeError:
            tool_args = {}
        result = _compute_deadline(**tool_args) if set(tool_args) >= {"reference_date", "amount", "unit"} else {
            "error": "Missing required arguments"
        }
        tool_call_log.append({"name": call.function.name, "args": tool_args, "result": result})
        messages.append(
            {"role": "assistant", "content": message.content, "tool_calls": [call.model_dump()]}
        )
        messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})

    # Unreachable in practice (last round always forces submit_answer), but keeps mypy/callers honest.
    return _LLMCallResult(
        raw_answer=_RawAnswer(sufficient_context=False, answer=None, citations=[], confidence=0.0),
        prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, tool_calls=tool_call_log,
        used_fallback_key=used_fallback_key,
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
    llm_result = _call_llm(question, chunks)
    raw = llm_result.raw_answer
    cost = (
        llm_result.prompt_tokens / 1000 * settings.groq_input_cost_per_1k_tokens
        + llm_result.completion_tokens / 1000 * settings.groq_output_cost_per_1k_tokens
    )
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
        prompt_tokens=llm_result.prompt_tokens,
        completion_tokens=llm_result.completion_tokens,
        estimated_cost_usd=cost,
        tool_calls=llm_result.tool_calls,
        used_fallback_key=llm_result.used_fallback_key,
    )
