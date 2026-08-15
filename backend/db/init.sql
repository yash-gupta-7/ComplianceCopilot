-- Compliance Copilot schema.
-- Applied automatically on a fresh `docker compose up` via docker-entrypoint-initdb.d.
-- For an existing Supabase/Render Postgres, run this file manually once (see README).

CREATE EXTENSION IF NOT EXISTS vector;

-- One row per source PDF. entity/doc_type/status are what let the app handle the
-- corpus's deliberate traps (multiple legal entities, one superseded doc, one
-- paraphrased summary doc) instead of pretending the corpus is clean.
CREATE TABLE IF NOT EXISTS documents (
    id            SERIAL PRIMARY KEY,
    doc_code      TEXT NOT NULL UNIQUE,     -- e.g. 'NFS-POL-001', 'NFS-POL-001-A', 'NFS-SUB-003'
    title         TEXT NOT NULL,
    filename      TEXT NOT NULL,
    entity        TEXT NOT NULL,            -- 'Northwind Financial Services Pvt. Ltd.' | 'Northwind Capital Markets Ltd' | 'Northwind Payments (Singapore) Pte Ltd'
    doc_type      TEXT NOT NULL,
    version       TEXT,                     -- e.g. 'v2.1'
    status        TEXT NOT NULL DEFAULT 'current',
    source_path   TEXT NOT NULL,            -- path under data/policy_corpus in this repo
    ingested_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_documents_doc_type CHECK (doc_type IN ('policy','standard','procedure','guide','schedule','regulatory_calendar')),
    CONSTRAINT ck_documents_status CHECK (status IN ('current','superseded'))
);

-- One row per clause-level chunk. entity/doc_type/status/doc_code are denormalized
-- from documents so retrieval and the LLM prompt can filter/display them without a
-- join, and so they travel with the chunk into query_history's JSON snapshot.
CREATE TABLE IF NOT EXISTS chunks (
    id               SERIAL PRIMARY KEY,
    document_id      INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index      INTEGER NOT NULL,      -- order within the document
    clause_no        TEXT,                  -- e.g. '4.3'; NULL for front-matter/header chunks
    heading          TEXT,                  -- clause heading, if the doc has one
    text             TEXT NOT NULL,
    token_count      INTEGER,
    doc_code         TEXT NOT NULL,
    entity           TEXT NOT NULL,
    doc_type         TEXT NOT NULL,
    status           TEXT NOT NULL,
    embedding        vector(384),           -- BAAI/bge-small-en-v1.5 dimension
    embedding_model  TEXT NOT NULL DEFAULT 'BAAI/bge-small-en-v1.5',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_chunks_document_id ON chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_chunks_doc_code ON chunks(doc_code);
CREATE INDEX IF NOT EXISTS idx_chunks_status ON chunks(status);
-- No ANN index (ivfflat/HNSW) on embedding: at ~85 pages / a few hundred chunks,
-- exact cosine KNN (`ORDER BY embedding <=> query LIMIT k`) is fast and has no
-- recall tradeoff. Add ivfflat/HNSW if the corpus grows to the point exact search
-- becomes the bottleneck (see README "running this in production").

-- One row per question asked through the app. Stores the full retrieved context
-- (not just the final citations) so a query can be debugged or replayed later --
-- e.g. to tell whether a bad answer was a retrieval miss or a generation miss.
CREATE TABLE IF NOT EXISTS query_history (
    id                   SERIAL PRIMARY KEY,
    question             TEXT NOT NULL,
    answer               TEXT,                       -- NULL when refused
    refused              BOOLEAN NOT NULL DEFAULT false,
    refusal_reason       TEXT,
    confidence           REAL,                        -- 0..1, from the model's structured output
    citations            JSONB NOT NULL DEFAULT '[]',  -- [{document_id, doc_code, clause_no, snippet}, ...]
    retrieved_chunks     JSONB NOT NULL DEFAULT '[]',  -- full retrieval result incl. scores, for debugging/eval
    retrieval_score      REAL,                         -- top aggregate score used by the refusal gate
    groundedness_check   JSONB,                        -- the model's own groundedness judgment/reasoning
    model_name           TEXT,
    latency_ms           INTEGER,
    flagged_for_review   BOOLEAN NOT NULL DEFAULT false, -- reserved column; no review workflow built in this pass
    review_status        TEXT,                          -- NULL (unreviewed) | 'approved' | 'rejected'
    prompt_tokens        INTEGER,                        -- summed across all Groq calls for this query (incl. tool rounds)
    completion_tokens    INTEGER,
    estimated_cost_usd   DOUBLE PRECISION,                -- rough estimate from configurable per-1k-token rates, not billing-accurate
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_query_history_review_status CHECK (review_status IN ('approved','rejected'))
);

CREATE INDEX IF NOT EXISTS idx_query_history_created_at ON query_history(created_at DESC);

-- Idempotent upgrade path for a database created before these columns existed
-- (CREATE TABLE IF NOT EXISTS above is a no-op against an existing table).
ALTER TABLE query_history ADD COLUMN IF NOT EXISTS review_status TEXT;
ALTER TABLE query_history ADD COLUMN IF NOT EXISTS prompt_tokens INTEGER;
ALTER TABLE query_history ADD COLUMN IF NOT EXISTS completion_tokens INTEGER;
ALTER TABLE query_history ADD COLUMN IF NOT EXISTS estimated_cost_usd DOUBLE PRECISION;
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'ck_query_history_review_status'
    ) THEN
        ALTER TABLE query_history
            ADD CONSTRAINT ck_query_history_review_status CHECK (review_status IN ('approved','rejected'));
    END IF;
END $$;
