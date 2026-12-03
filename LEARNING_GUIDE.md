# Learning guide

How to understand this codebase from zero, in an order where each step only needs the
previous ones. Count about two weeks part-time. Interview drills for each topic are in
[INTERVIEW_PREPARATION.md](INTERVIEW_PREPARATION.md).

## 0. Run it (day 1)

```bash
cd backend
uv sync
uv run hunter-ai migrate
uv run hunter-ai import-sources ../sources/example.yaml
uv run hunter-ai ingest
uv run hunter-ai serve              # http://127.0.0.1:8000/api/docs
```

In another terminal: `cd frontend && npm ci && npm run dev`, open http://localhost:3000,
create an account, fill in the profile, look at the recommendations. Then run the tests:
`cd backend && uv run python -m pytest -q`.

Keep the interactive API docs open (`/api/docs`): every step below can be tried there.

## 1. The map (day 1)

```
backend/src/hunter_ai/
  cli.py                 command line: migrate, import-sources, discover, ingest, embed,
                         bench-fetch, bench-run, serve
  core/settings.py       every setting (HUNTER_* environment variables)
  core/security.py       passwords, session tokens, CSRF
  db/models.py           tables; db/migrations/ the Alembic schema
  ingestion/             fetch postings: http.py (polite client), sources.py (one parser
                         per vendor), normalize.py (cleaning, identity), run.py (upsert,
                         expiry, health), discover.py (find job boards)
  matching/              the ranking engine: text.py (tokens), retrieval.py (BM25,
                         TF-IDF, RRF), skills.py, constraints.py (eligibility),
                         recommend.py (score and explanation), feedback.py (Rocchio),
                         semantic.py (optional embeddings)
  resume/parse.py        résumé text extraction with safety limits
  services.py            glue between database rows and the engine
  api/                   FastAPI app, routes, schemas, auth dependencies
  evaluation/            metrics, bootstrap, public benchmark
frontend/src/            Next.js pages (app/), API client (lib/api.ts)
```

Read [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) once now, again at the end.

## 2. Text and lexical retrieval (days 2-3)

1. `matching/text.py`: `fold` and `tokenize`. Try them in a Python shell on a real
   posting. Why are "c++" and "node.js" kept whole?
2. `matching/retrieval.py`: read the docstring formulas first, then the code.
   `TfidfIndex` then `BM25Index`. The inverted index (`postings`) is the key idea: only
   documents sharing a term with the query are visited.
3. `tests/test_matching.py`: the expected values were computed by hand. Recompute one.

Drill: INTERVIEW_PREPARATION topics 2 and 3.

## 3. The recommendation engine (days 3-5)

1. `matching/skills.py`: the taxonomy and aliases, and how "R" or "Go" avoid false
   positives.
2. `matching/constraints.py`: each check returns a verdict (`ok`, `issue`, `unknown`) and
   the sentence it is based on. Text analysis (cached) is separate from the verdict (which
   depends on the user): understand why (topic 16).
3. `matching/recommend.py`: components, weights, the cap when a hard issue is found,
   confidence, explanation lines. Then `services.recommendations` for the database side.
4. `matching/feedback.py`: Rocchio query expansion from likes and dislikes.

Exercise: write a profile, pick one recommended posting, and predict its breakdown before
looking at the API answer.

## 4. Evaluation (days 6-7)

1. `evaluation/stats.py`: metrics, bootstrap, paired bootstrap. Read the module docstring.
2. `evaluation/public_bench.py`: labels from titles, title masking, personas, split.
3. [docs/EVALUATION.md](docs/EVALUATION.md): what each number means and what it does not
   show. Then `docs/benchmarks/PUBLIC_RESULTS.md`.
4. Re-run it: `uv run hunter-ai bench-fetch` (network) then
   `uv run hunter-ai bench-run --split tune`.

Drill: topics 5 to 8.

## 5. Ingestion (days 8-9)

1. `ingestion/http.py`: semaphore per host, request spacing, retries, `Retry-After`.
2. `ingestion/sources.py`: one function per vendor, all returning `RawJob`.
3. `ingestion/normalize.py` then `ingestion/run.py`: identity, deduplication, upsert,
   expiry, health, incremental runs (`is_due`).
4. `tests/test_ingestion.py`: how the network is faked (`httpx.MockTransport`).

Drill: topics 9 and 12.

## 6. Database (day 10)

1. `db/models.py`: tables, relations, indexes, `ON DELETE` rules.
2. `db/migrations/versions/0001_initial_schema.py`: the same, as SQL operations.
3. With Docker running: `docker compose exec db psql -U hunter hunter`, then `\d jobs`.

Drill: topics 10 and 11.

## 7. API and security (days 11-12)

1. `api/app.py` (middleware, headers, start-up), `api/deps.py` (session, CSRF, rate
   limits), `api/routes.py`, `api/schemas.py`.
2. [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md) and [docs/API.md](docs/API.md).
3. `tests/test_api.py` and `backend/scripts/smoke_e2e.py`.
4. `resume/parse.py` and `tests/test_resume_safety.py`: why the limits exist.

Drill: topics 13 and 14.

## 8. Frontend and deployment (days 13-14)

1. `frontend/next.config.ts` (proxy, security headers), `frontend/src/lib/api.ts` (CSRF
   token handling), one page under `frontend/src/app/app/`.
2. `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`,
   [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md), `.github/workflows/`.

Drill: topics 1, 15 and 16.

## Habits worth keeping from this codebase

- Every number in the documentation was measured, and says when and on what.
- A bug found gets a regression test that fails without the fix (see `CHANGELOG.md`).
- External content (postings, résumés) is data: never executed, never trusted, bounded.
- When a result looks too good, look for leakage before celebrating.
