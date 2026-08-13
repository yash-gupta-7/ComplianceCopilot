-- Placeholder: real schema lands in task 2 (documents, chunks, query_history, review_flags).
-- Kept here (rather than only in an app-side migration) so a fresh `docker compose up`
-- gets a ready-to-ingest-into database with no extra manual step.
CREATE EXTENSION IF NOT EXISTS vector;
