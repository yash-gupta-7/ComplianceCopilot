# Compliance Copilot

A small internal tool where someone can ask a plain-English question about a set of
policy documents and get back an answer grounded in those documents — sources shown,
and a clean refusal when the documents don't actually cover it.

Built for SARC AI Technologies' "AI Product Engineer" take-home. The corpus is the
26-document Northwind policy pack provided with the assignment (more than the "4-6
documents" mentioned in the brief — kept all of them since it's what was sent, and the
larger set turned out to have more interesting edge cases to design around).

**Try it live: https://compliance-copilot-bice.vercel.app** — no setup needed. (First
request after a quiet period can take 30-60s, see "Live deployment" below.)

## Getting started (local dev)

```bash
cp .env.example .env
# edit .env: set GROQ_API_KEY to a real key (https://console.groq.com/keys, free tier)
docker compose up --build
```

Once the containers are healthy, run ingestion once (parses the PDFs, chunks them,
embeds them, and writes to Postgres — idempotent, safe to re-run):

```bash
docker compose exec backend python scripts/ingest.py
```

Then open **http://localhost:3000**.

- Frontend: http://localhost:3000
- Backend: http://localhost:8000 (`/health`, `/query`, `/history`)
- Postgres + pgvector: localhost:5432

**Note on `docker compose`**: the compose file and both Dockerfiles were written
carefully but could not be build-tested end to end in the sandbox this was built in (no
Docker daemon available there — see "Built in a network-restricted sandbox" below). They
follow the same setup verified working natively (same base images, same
requirements.txt/package.json), so they should work, but please flag it immediately if
`docker compose up` doesn't come up clean — that's exactly the kind of thing I'd want to
know before this gets scored.

If Docker isn't available at all, the native path is: a local Postgres 16 with the
`pgvector` extension, `pip install -r backend/requirements.txt` in a venv and
`uvicorn app.main:app --reload`, and `npm install && npm run dev` in `frontend/`. This is
exactly how the whole app was actually developed and tested throughout this build.

## Live deployment

All four optional extras from the brief are built: deploy it (backend → Render,
Postgres/pgvector → Supabase, frontend → Vercel), function calling, a review flow, and
logging — see "What I built" below for the latter three.

- **App**: https://compliance-copilot-bice.vercel.app
- **API**: https://compliancecopilot-kua2.onrender.com (`/health`, `/query`, `/history`)

Deployed exactly per **[`DEPLOY.md`](./DEPLOY.md)**, with two fixes made along the way
that are worth knowing if you redeploy this yourself:

- Render's native Python builder defaults to the newest Python (3.14) unless pinned;
  `pydantic-core` has no prebuilt wheel for it and fails to compile in Render's read-only
  build filesystem. Fixed with `backend/runtime.txt` (`3.11.9`, matching the Dockerfile).
- The default `EMBEDDING_BACKEND=sentence-transformers` loads `torch` +
  `BAAI/bge-small-en-v1.5` into the API process on first query — comfortably fits in a
  normal environment, but reliably OOMs Render's free-tier 512MB web service and hangs
  the request indefinitely. Running on **`EMBEDDING_BACKEND=tfidf`** in production
  instead (see "Built in a network-restricted sandbox" below for what that backend is) —
  free-tier-safe, no model download, ~2s warm query latency. Upgrading to a paid Render
  instance and switching back to `sentence-transformers` would be the first thing to do
  with a real budget (better retrieval quality; see "Production plan" below).

Free-tier Render also spins the service down after ~15 min idle, so the first request
after a quiet period takes 30-60s to wake up — expected, not a bug.

## Tech stack

| Layer | Choice | Why |
|---|---|---|
| Frontend | Next.js (App Router), React, TypeScript | Single-shot Q&A screen, deployed on Vercel with zero config. |
| Backend API | FastAPI (Python) | `POST /query`, `GET /history`, async-friendly, native Pydantic schemas for the LLM tool-call contract. |
| Database | Postgres + `pgvector` extension, hosted on Supabase | Relational metadata (documents, entities, status) and vector search in one engine — no separate vector DB needed at this corpus size (~1,000 chunks). |
| Embeddings | `sentence-transformers` (`BAAI/bge-small-en-v1.5`, 384-dim) in normal environments; `tfidf` (scikit-learn TF-IDF + truncated SVD) fallback where network/RAM is constrained | See "Live deployment" and "Built in a network-restricted sandbox" for why both exist and when each is used. |
| Keyword retrieval | `rank-bm25` | Fused with vector search via Reciprocal Rank Fusion — catches exact doc codes/clause numbers embeddings sometimes miss. |
| LLM | Groq-hosted `llama-3.3-70b-versatile` | Free tier, fast, native tool-calling forced to a structured `submit_answer` schema. |
| PDF parsing | `pypdf` | Clause-aware chunking off a consistent header/status line convention in the corpus. |
| Hosting | Vercel (frontend), Render (backend), Supabase (Postgres) | All three deploy straight from the GitHub repo; free tiers used throughout. |
| Local dev | Docker Compose | Postgres + backend + frontend, one command up. |

## High-level design

```
┌─────────────┐        HTTPS         ┌──────────────────┐
│   Browser    │ ───────────────────▶│  Next.js frontend │
│ (end user)   │◀─────────────────── │     (Vercel)      │
└─────────────┘                      └────────┬──────────┘
                                               │ POST /query
                                               │ GET  /history
                                               ▼
                                     ┌───────────────────┐
                                     │   FastAPI backend   │
                                     │      (Render)       │
                                     │                      │
                                     │  1. embed_query()    │
                                     │  2. hybrid retrieve  │
                                     │  3. build prompt     │
                                     │  4. call Groq LLM    │
                                     │  5. refusal gate     │
                                     │  6. persist + return │
                                     └────┬─────────┬───────┘
                                          │         │
                             SQL + vector │         │ tool-call
                                   search │         │ (submit_answer)
                                          ▼         ▼
                              ┌────────────────┐  ┌───────────────┐
                              │ Postgres +      │  │  Groq API      │
                              │ pgvector         │  │  llama-3.3-70b │
                              │ (Supabase)       │  │  -versatile    │
                              │                  │  └───────────────┘
                              │ documents        │
                              │ chunks (BM25 +   │
                              │   vector index)  │
                              │ query_history     │
                              └────────────────┘
```

**Request flow for `POST /query`:**

1. **Embed the question** — same backend/model used at ingestion time (must match for cosine similarity to be meaningful).
2. **Hybrid retrieval** — pgvector cosine search + in-process BM25 over `chunks`, fused by Reciprocal Rank Fusion (RRF) into one ranked list. If the question names a document code directly, that document's own top chunks are force-included (policies rarely cite their own code in body text).
3. **Prompt assembly** — retrieved chunks (with doc metadata: entity, status, doc code, clause number) go into the system + user prompt.
4. **Generation** — Groq's `llama-3.3-70b-versatile`, tool-calling forced to a `submit_answer` JSON schema (`sufficient_context`, `answer`, `citations[]`, `confidence`). No free-text parsing.
5. **Refusal gate** — answers only if *both* the retrieval-confidence score and the model's own `sufficient_context` judgment agree there's enough grounding; either signal alone can be fooled (see "Key tradeoffs").
6. **Persistence** — every query (answered or refused) is written to `query_history` with the full retrieved context, scores, and the model's groundedness reasoning — not just the final answer — so any result is replayable/debuggable later.
7. **Response** — answer + citations + confidence, or a clean refusal reason, returned to the frontend.

**Ingestion pipeline** (`scripts/ingest.py`, run once against the target database):

```
PDFs (data/policy_corpus/)
  → parse_pdf(): extract entity/doc_code/version/status from a header line
  → clause-based chunking (regex on \d+\.\d+ / lettered sections, long
    clauses re-split with overlap)
  → embed_texts() (sentence-transformers or tfidf, batched)
  → upsert into documents + chunks (idempotent: wipes and re-inserts by doc_code)
```

## What I built

- **Ingestion**: PDF → per-document metadata (entity, doc code, version, status,
  document type) extracted from a consistent machine-readable header line and status
  line the corpus uses, then clause-based chunking (`1.1`, `4.3`, lettered sections like
  `E.1`/`C.1`/`R.1`, long clauses re-split with overlap). 26 docs → 1,035 chunks.
- **Hybrid retrieval**: pgvector cosine search + BM25 keyword search, fused with
  Reciprocal Rank Fusion. Plus a targeted fix: when a question names a document code
  directly, that document's own top-matching chunks get force-included, because a policy
  almost never cites its own code in its body text (only other documents that reference
  it do).
- **Generation**: Groq (`llama-3.3-70b-versatile`), native tool-calling forced to a
  `submit_answer` schema — `{ sufficient_context, answer, citations[], confidence }`.
  The system prompt reasons generically about document metadata (prefer a named entity's
  own document, look for an explicit governing/precedence clause when documents
  disagree) rather than being hard-coded to this corpus's specific trap answers.
- **Refusal**: a combined gate — needs both a retrieval-confidence signal *and* the
  model's own judgment that the retrieved excerpts actually answer the question. Either
  one alone can be fooled; both together is stricter. A Groq outage is handled as a
  distinct case (503, "temporarily unavailable") rather than being reported as a
  refusal — an outage isn't a grounded "the docs don't say."
- **API + storage**: FastAPI (`POST /query`, `GET /history`), Postgres schema for
  `documents` / `chunks` (with pgvector embeddings) / `query_history`. Every query
  persists the full retrieved context and both refusal signals, not just the final
  answer — useful for debugging and for the eval script.
- **Frontend**: Next.js single-shot Q&A screen — question box, example-question chips,
  and three states (answered with confidence + citations, refused with a reason,
  service-unavailable).
- **Function calling**: a `compute_deadline` tool the model can call mid-turn to do real
  date arithmetic (reference date + offset → concrete deadline) instead of computing it
  itself — LLMs are unreliable at date math. `_call_llm` runs a bounded (max 3 round)
  tool loop: the model may call `compute_deadline` once, then must call `submit_answer`;
  every call is logged to `query_history.groundedness_check.tool_calls`. Used only for
  questions that supply a concrete reference date (e.g. "if a breach was discovered on
  2026-03-01 at 09:00, what's the deadline?") — the model is instructed to skip it for
  plain "how quickly must X happen" questions that only need the offset itself.
- **Review flow**: every answered query can be marked **Approved** or **Rejected** —
  `PATCH /history/{id}/review`, persisted to `query_history.review_status`, surfaced as
  buttons under the finding that swap to a "Reviewed · Approved/Rejected" mark once set.
- **Logging**: every query already persisted `latency_ms` and the model name; now also
  `prompt_tokens` / `completion_tokens` (summed across all Groq calls for that query,
  including any tool round) and a rough `estimated_cost_usd` from a configurable
  per-1k-token rate (`app/config.py`) — not pulled from a billing API, just Groq's
  published price for the model in use. Visible per-query via `GET /history`.
- **Evaluation**: 9 questions in `backend/eval/questions.py`, each built around a
  specific, confirmed trap in the corpus rather than generic RAG smoke tests (see
  below), scored by `backend/eval/run_eval.py` on retrieval hit rate, refusal
  correctness, and citation accuracy (including catching a *wrong* citation, e.g. a
  superseded document, not just a missing one).

### What I left out, and why

- **Alembic migrations**: `db/init.sql` is the source of truth for a fresh database,
  hand-kept in sync with the SQLAlchemy models. Fine for a project this size; would not
  scale past a handful of schema changes.
- **ANN index on the embedding column**: exact cosine KNN is fast enough at ~1,000
  chunks. Would need an IVFFlat/HNSW index well before this corpus grows 10x.
- **Auth, rate limiting, multi-turn conversation**: out of scope per the brief ("real
  auth" explicitly not expected); the UI is intentionally single-shot Q&A, not chat.

## Key tradeoffs

**Chunking**: clause-based rather than fixed-size windows. The corpus has a strict,
consistent numbering scheme (`\d+\.\d+`, plus lettered exception/compliance sections),
so a clause boundary is a real semantic boundary here — a fixed-size chunker would
regularly split a requirement from the sentence explaining its exception. Long clauses
still get re-split with overlap so no single chunk blows the context budget.

**Retrieval**: hybrid vector + BM25, fused with RRF rather than a weighted score blend.
Cosine similarity and BM25 scores live on incomparable scales; RRF only needs each
method's *ranking*, which makes the fusion robust regardless of which embedding backend
is behind it. BM25 pulls its weight here specifically for exact identifiers — doc codes,
clause numbers — that embeddings alone sometimes miss.

**Model**: Groq's hosted `llama-3.3-70b-versatile` — free tier, native tool-calling/JSON
schema support, and fast enough that a query round-trip doesn't feel slow. A smaller
model was considered, but this corpus's disagreement/precedence-clause questions need
enough reasoning capability to actually follow a governing clause rather than just
pattern-matching the nearest number.

**Structured output**: Groq's native tool-calling forced via `tool_choice`, not
prompt-engineered JSON-in-a-string-parsed-with-regex. The model has to fill a real JSON
schema to respond at all, and malformed output (should be rare, but LLMs are LLMs) is
caught and treated as a refusal rather than crashing the request or fabricating a
fallback answer.

**The "not in the docs" case**: this is a compliance tool, so a false "yes, mandatory" is
worse than an unnecessary refusal. Refusal is deliberately a combined, stricter check
(see "What I built" above) rather than trusting either the retrieval score or the
model's self-report alone — each one individually can be fooled (see "Known
limitations" for a concrete example of the retrieval score being fooled, and how the
combined check still caught it).

## Evaluation

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
set -a && source ../.env && set +a   # loads GROQ_API_KEY, DATABASE_URL, etc.
python -m eval.run_eval --json eval_results.json
```

(Or, against the docker-compose stack: `docker compose exec backend python -m eval.run_eval`.)

Nine questions, each targeting one specific, verified trap in the corpus: the
group-vs-superseded breach-notification window, an entity-specific (Singapore
subsidiary) variant of the same question, a guidance document's known-bad paraphrase of
a mandatory control, a genuine disagreement between two current policies (one states a
minimum, the other is a schedule that explicitly governs and is longer), a
document-named-directly question, the mirror case (explicitly asking about *historical*
policy, where using the superseded document is the *correct* answer), a subsidiary's own
policy overriding a group policy on the same topic, and two refusal cases — one
straightforward, one adversarial (a question that scores a deceptively high retrieval
similarity purely by accident, specifically testing whether the model's own judgment
catches it when the retrieval score doesn't).

It scores three things: **retrieval hit rate** (did the right document get retrieved at
all — measurable without calling the LLM), **refusal correctness** (did it refuse
exactly when it should), and **citation accuracy** (for answered questions, did it cite
the *correct* document, not just cite *something* — this is where the superseded/wrong-
entity/wrong-guidance-doc traps actually get caught).

`eval/results_sandbox_partial.json` in the repo is what this sandbox could verify: a
live, real 100% retrieval hit rate across all 9 questions. Generation itself couldn't be
tested here — see below — so refusal correctness and citation accuracy are unverified
pending a real run.

## Repo layout

```
backend/
  app/
    ingestion/     PDF parsing, clause chunking, embedding backends
    retrieval/     BM25 index, hybrid retriever (RRF fusion)
    generation/    prompt, tool schema, generate_answer() + refusal gate
    routers/       POST /query, GET /history
    models.py, schemas.py, config.py, db.py, main.py
  eval/            9-question eval set + run_eval.py scoring script
  scripts/         one-off ingestion/verification scripts, incl. *_mocked.py
                    tests that exercise the real pipeline with only the
                    Groq call mocked (see "Built in a network-restricted
                    sandbox" below)
  db/init.sql      schema (source of truth for a fresh database)
frontend/
  src/app/page.tsx the single-shot Q&A screen
data/policy_corpus/  the 26 source PDFs + a README describing the corpus
```

## Production plan / what I'd change

- **Verify with the real embedding backend.** Everything here was developed and tested
  against a local TF-IDF+SVD fallback (see below) — the very first thing to do with a
  networked environment is re-run ingestion with `sentence-transformers` and re-run the
  eval, since that's the actual intended default.
- ~~**Verify live Groq behavior.**~~ Done — the deployed app has been making real Groq
  calls since going live (see "Live deployment" above); the generation/refusal/tool-
  calling code paths described below have all now run against the real API, not just the
  sandbox's mocked tests.
- **Real migrations** (Alembic) once the schema is expected to change more than
  rarely.
- **An ANN index** on `chunks.embedding` once the corpus is meaningfully larger than
  ~1,000 chunks.
- **Monitoring quality over time**: track the eval's three metrics (retrieval hit rate,
  refusal correctness, citation accuracy) as a small regression suite that runs on every
  change to prompts/retrieval/chunking, plus sampling a percentage of real production
  queries into the review flow that's already built — confidence scores and the stored
  `groundedness_check` signals (including the `compute_deadline` tool-call trace) are
  cheap, retroactive flags for what to sample.
- **A real "disagreement" UX**: right now the model is instructed to look for a
  governing clause and pick a side; for high-stakes compliance questions, surfacing
  *both* numbers with their sources and letting the human decide might be the safer
  default rather than the model picking.

## Built in a network-restricted sandbox — please read this

This was built entirely inside a cloud sandbox whose network proxy allowlists package
registries (pypi, npm) but blocks several things a normal environment wouldn't:
`huggingface.co`, `api.groq.com`, and `fonts.googleapis.com`, all confirmed via direct
`curl` (403 from the proxy itself), plus no Docker daemon available for build-testing
`docker-compose.yml`. None of this reflects the actual chosen architecture — it's
sandbox-specific, and everything below has a concrete, testable fix:

1. **Embeddings**: the default backend (`EMBEDDING_BACKEND=sentence-transformers` in
   `.env.example`) needs `huggingface.co` to download `BAAI/bge-small-en-v1.5`. Since
   that's blocked here, a second backend (`EMBEDDING_BACKEND=tfidf`, TF-IDF + truncated
   SVD via scikit-learn, zero network calls, `backend/app/ingestion/tfidf_embedder.py`)
   was built and used for all local development and testing. It's a real, working
   fallback — not a mock — but weaker semantically. **Needs**: re-run
   `scripts/ingest.py` with the real backend in a networked environment and re-verify
   retrieval quality.
2. **Generation**: `api.groq.com` is unreachable, so no code in this repo has ever made
   a real call to the model. Every generation-dependent test mocks only the Groq API
   response while running everything else (retrieval, the database, the API layer, the
   frontend) for real: `backend/scripts/test_generation_mocked.py`,
   `backend/scripts/test_api_mocked.py`, `backend/scripts/test_eval_harness_mocked.py`.
   `backend/scripts/test_generation.py` and `backend/eval/run_eval.py` are the real,
   unmocked versions, written and ready to run, genuinely untested here. **Needs**: run
   both once against the real API (works out of the box anywhere with normal network
   access — including, notably, once this is deployed to Render).
3. **Docker**: `docker-compose.yml` and both Dockerfiles were written to mirror the
   natively-verified setup (same Python/Node versions, same dependency files) but never
   build-tested with a real Docker daemon. **Needs**: `docker compose up --build` from a
   clean checkout, exactly per the brief's own instruction to test before sending.
4. **Fonts**: `next/font/google` (Geist) failed the Next.js build since
   `fonts.googleapis.com` was unreachable — fixed by switching to a system font stack,
   which is arguably the better call for a small internal tool anyway, not just a
   workaround.

Two real findings worth calling out, both found honestly during testing rather than
hidden: the `min_retrieval_score` threshold (tuned to 0.55) is measurably imperfect with
the tfidf fallback — a completely unrelated question can score a deceptively high
similarity because of a shared boilerplate sentence in the corpus, and this is exactly
why refusal is a *combined* check rather than trusting that score alone (see
`backend/app/config.py`'s comment for the specific numbers). And a question asking about
a superseded policy's old figures currently gets incorrectly blocked by that same
threshold regardless of what the model would say, because the phrasing happens to
retrieve the superseded document's revision-history section rather than its actual
clause. Both are documented in code/eval comments, not swept under the rug, and both are
exactly the kind of thing worth re-checking once the real embedding backend is in play.

## AI tool usage

Built with Claude (Anthropic's Cowork/Claude Code), working step by step with review
after each stage rather than one big unsupervised pass — every task (schema, ingestion,
retrieval, generation, API, frontend, eval) was implemented, tested, and checkpointed
individually before moving to the next. Claude wrote essentially all of the code in this
repo. My role was the product/architecture decisions (stack, chunking strategy, model
choice, refusal design, what to cut) made through an upfront Q&A before any code was
written, plus reviewing each checkpoint before authorizing the next one.

Where it helped: turning "hybrid retrieval with RRF" into working, tested code quickly;
systematically working through the corpus's specific traps (entity variance, superseded
docs, the guidance-doc paraphrase) once they were identified, rather than missing edge
cases; and — this surprised me — proactively working around real infrastructure
problems (the Hugging Face/Groq/Docker network restrictions above) with genuine
fallbacks and honest documentation instead of quietly faking success.

Where it needed steering: the retrieval-score threshold for refusals needed real
before/after numbers to get right, not just a plausible-sounding default; and partway
through I had to point out that the code was only living in the cloud build environment
and I couldn't actually see it in my own project folder, which prompted setting up a
proper sync step for every checkpoint after that.
