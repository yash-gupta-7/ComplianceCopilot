# Compliance Copilot

A small internal tool where someone can ask a plain-English question about a set of
policy/regulatory documents and get back an answer grounded in those documents, with
sources shown. Built as a take-home exercise (see `docs/ASSIGNMENT.md`... *(placeholder
— full write-up lands once the app is built; see build status below)*.

## Status

This repo is being built incrementally. Current checkpoint: **repo scaffold** (task 1
of 10) — docker-compose wiring for Postgres (pgvector), FastAPI backend, and Next.js
frontend, with a health-check round trip proving the three services talk to each other.
No retrieval, generation, or real UI yet.

## Quickstart (current scaffold)

```bash
cp .env.example .env      # edit GROQ_API_KEY once you have one; defaults are fine for local Postgres
docker compose up --build
```

- Frontend: http://localhost:3000 (shows "backend connection: connected" once the API is up)
- Backend health check: http://localhost:8000/health
- Postgres: localhost:5432 (pgvector extension enabled on startup via `backend/db/init.sql`)

## Repo layout

```
backend/     FastAPI app (retrieval, generation, ingestion, API)
frontend/    Next.js app (single-shot Q&A screen)
data/        Source policy documents used for ingestion
eval/        Evaluation question set + scoring script
```

## What's coming next

See the task list for the full build order: DB schema -> ingestion pipeline -> hybrid
retrieval -> structured-output generation + refusal logic -> API endpoints -> frontend
Q&A screen -> evaluation script -> write-up -> deploy.

The full "what we built, tradeoffs, and production plan" write-up replaces this section
once the app is functionally complete.
