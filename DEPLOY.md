# Deploying Compliance Copilot

Backend → **Render**, Postgres/pgvector → **Supabase**, frontend → **Vercel**. All three
have generous free tiers and deploy straight from a GitHub repo, so the whole thing is
git-push-to-deploy once set up.

This was written but not executed from the build sandbox: that environment has no route
to github.com/render.com/vercel.com/supabase.com and can't hold real account credentials
(see the README's "Built in a network-restricted sandbox" section). Everything below is
exact and copy-pasteable — should be ~15-20 minutes end to end.

## 0. Push the repo to GitHub

No remote is configured yet. From the repo root:

```bash
# create a new, empty repo on GitHub first (github.com/new -- don't initialize it
# with a README/license, this repo already has one), then:
git remote add origin https://github.com/<your-username>/compliance-copilot.git
git branch -M main
git push -u origin main
```

## 1. Database — Supabase

1. [supabase.com](https://supabase.com) → **New project**. Pick any region (closer to
   Render's region cuts latency a little, not essential). Set a real database password
   and save it somewhere — you'll need it in step 2.
2. Once the project is up: **SQL Editor** → paste the full contents of
   [`backend/db/init.sql`](./backend/db/init.sql) → **Run**. This creates the `vector`
   extension and the three tables (`documents`, `chunks`, `query_history`). It's
   idempotent (`CREATE TABLE IF NOT EXISTS` / `CREATE EXTENSION IF NOT EXISTS`), safe to
   re-run.
3. **Project Settings → Database → Connection string** → copy the **Session pooler**
   string (port `5432`, not the port-`6543` transaction pooler — the app uses SQLAlchemy
   with plain `psycopg`, which the transaction pooler's connection reuse doesn't play
   well with). It looks like:
   ```
   postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres
   ```
   Fill in the real password from step 1. This is your `DATABASE_URL` for step 2.

## 2. Backend — Render

1. [render.com](https://render.com) → **New → Web Service** → connect the GitHub repo
   from step 0.
2. Settings:
   - **Root directory**: `backend`
   - **Runtime**: Python 3
   - **Build command**: `pip install -r requirements.txt`
   - **Start command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Instance type**: free is fine to start (cold starts ~30-60s after idle; bump to a
     paid instance if that matters for how this gets evaluated)
3. **Environment** tab → add:
   ```
   DATABASE_URL=<the Supabase session-pooler string from step 1.3>
   GROQ_API_KEY=<your real Groq key>
   GROQ_MODEL=llama-3.3-70b-versatile
   EMBEDDING_BACKEND=sentence-transformers
   FRONTEND_ORIGIN=http://localhost:3000
   ```
   (`FRONTEND_ORIGIN` is a placeholder for now — you'll update it to the real Vercel URL
   in step 4. Render has a normal network, so `sentence-transformers` will actually
   download `BAAI/bge-small-en-v1.5` from Hugging Face this time — that path was never
   exercised in the build sandbox, so it's worth watching the first deploy's logs for it
   succeeding.)
4. **Create Web Service**. Wait for the first deploy to go live, then confirm
   `https://<your-service>.onrender.com/health` returns `{"status":"ok"}`.
5. **Run ingestion once** against the production database. Easiest path: Render's
   **Shell** tab on the service (top right) →
   ```bash
   python scripts/ingest.py
   ```
   This parses the 26 PDFs in `data/policy_corpus/`, chunks them, embeds them with the
   real `sentence-transformers` backend, and writes everything to Supabase. Takes a
   couple minutes (model download + embedding ~1,035 chunks). Re-running is safe
   (idempotent, matched by `doc_code`).

   If the Shell tab isn't available on your plan, run it locally instead with
   `DATABASE_URL` pointed at Supabase and `EMBEDDING_BACKEND=sentence-transformers`:
   ```bash
   cd backend && python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   export DATABASE_URL="<supabase session-pooler string>"
   export EMBEDDING_BACKEND=sentence-transformers
   PYTHONPATH=. python scripts/ingest.py
   ```

## 3. Frontend — Vercel

1. [vercel.com](https://vercel.com) → **Add New → Project** → import the same GitHub
   repo.
2. **Root directory**: `frontend`. Framework preset (Next.js) is auto-detected; leave
   build/output settings as default.
3. **Environment Variables** → add:
   ```
   NEXT_PUBLIC_API_URL=https://<your-service>.onrender.com
   ```
   (the Render URL from step 2.4, no trailing slash).
4. **Deploy**. Once it's live, note the URL (`https://<project>.vercel.app`).

## 4. Close the loop: lock down CORS

Go back to Render (step 2) → **Environment** → update:
```
FRONTEND_ORIGIN=https://<project>.vercel.app
```
Save — Render redeploys automatically. Without this, the backend's CORS middleware only
allows `http://localhost:3000` and the deployed frontend's requests will be blocked by
the browser.

## 5. Verify end to end

- Open the Vercel URL, ask one of the example questions (e.g. *"Is multi-factor
  authentication mandatory for remote access?"*) — should come back with an answer,
  citations, and a confidence badge.
- Ask something out of scope (e.g. *"What is the company's policy on office parking
  allocation?"*) — should come back as a clean refusal, not an error.
- `GET https://<your-service>.onrender.com/history?limit=5` should show both queries.
- Optionally, run the real evaluation against production now that Groq is reachable:
  ```bash
  cd backend && source .venv/bin/activate  # or wherever it's installed
  export DATABASE_URL="<supabase string>"
  export GROQ_API_KEY="<your key>"
  python -m eval.run_eval --json eval_results_live.json
  ```
  This is the first time the eval can run against live Groq + real embeddings — worth
  comparing against `backend/eval/results_sandbox_partial.json` (the sandbox-only,
  retrieval-only partial run) and updating the README's evaluation numbers if they
  differ meaningfully.

## 6. Update the README

Replace the "Live deployment" section's placeholder with the real Vercel URL.
