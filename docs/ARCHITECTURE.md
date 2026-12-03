# Architecture

Internship Hunter AI has three parts: an **ingestion** command that collects postings from
public job-board APIs, an **API** (FastAPI) that stores users' data and ranks postings
per request, and a **web app** (Next.js) that talks only to the API.

```mermaid
flowchart LR
  subgraph Vendors["Public job-board APIs"]
    GH[Greenhouse] --- LV[Lever] --- AS[Ashby] --- WK[Workable] --- SR[SmartRecruiters]
  end
  CLI["hunter-ai ingest<br/>(cron / scheduled job)"] -->|httpx, async,<br/>per-host limits| Vendors
  CLI -->|normalise, dedup,<br/>expire| DB[(PostgreSQL<br/>+ pgvector)]
  Browser -->|HTTPS| Web["Next.js<br/>(static shell)"]
  Web -->|/api/* proxy| API[FastAPI]
  API --> DB
  API --> Engine["Matching engine<br/>(pure Python, per request)"]
```

## Repository layout

| Path | Role |
|---|---|
| `backend/src/hunter_ai/core` | settings (`HUNTER_*` environment variables), password and token hashing |
| `backend/src/hunter_ai/db` | SQLAlchemy models, engine, Alembic migrations |
| `backend/src/hunter_ai/ingestion` | HTTP client, vendor parsers, normalisation, dedup, expiry, discovery |
| `backend/src/hunter_ai/matching` | tokeniser, BM25 / TF-IDF, skill taxonomy, eligibility checks, scoring, feedback, embeddings |
| `backend/src/hunter_ai/resume` | PDF / text résumé parsing |
| `backend/src/hunter_ai/evaluation` | ranking metrics, bootstrap statistics, public benchmark |
| `backend/src/hunter_ai/api` | routes, request / response schemas, authentication dependencies |
| `backend/src/hunter_ai/services.py` | glue between the database and the engine (recommendations, analytics) |
| `backend/src/hunter_ai/cli.py` | `hunter-ai` command (migrate, import-sources, discover, ingest, embed, bench, serve) |
| `frontend/src/app` | pages (marketing, auth, app) |
| `frontend/src/lib/api.ts` | typed API client (cookies + CSRF header) |
| `sources/` | candidate companies, verified registry of boards, small example list |
| `benchmarks/` | personas and manifest of the public benchmark |

## Data model

```mermaid
erDiagram
  USER ||--o{ SESSION : has
  USER ||--o| PROFILE : has
  USER ||--o{ RESUME : uploads
  USER ||--o{ FEEDBACK : gives
  USER ||--o{ APPLICATION : tracks
  APPLICATION ||--o{ APPLICATION_EVENT : "status history"
  COMPANY ||--o{ SOURCE : "job boards"
  COMPANY ||--o{ JOB : posts
  JOB ||--o{ JOB_SOURCE : "seen at"
  SOURCE ||--o{ JOB_SOURCE : lists
  JOB ||--o{ FEEDBACK : receives
```

- **Shared data** (no owner): companies, sources, jobs, job_sources. Written only by the
  ingestion command.
- **Personal data** (owned by one user, `ON DELETE CASCADE`): sessions, profile, résumés
  (extracted text only, never the file), feedback, applications and their events. Every
  query on these tables filters on the authenticated user's id; there is no endpoint that
  takes a user id as a parameter.
- `jobs.embedding` is `vector(384)` on PostgreSQL (pgvector) and JSON on SQLite, through
  one SQLAlchemy type (`db/models.py: Embedding`), so the same code runs in tests and in
  production.
- Every timestamp is timezone-aware UTC (`UtcDateTime` refuses naive datetimes).

## Ingestion

```
sources (enabled, due) ──► fetch (async, per-host semaphore + min interval, retries)
                              │ payload ─► vendor parser ─► RawJob
                              ▼
         title filter (internship-like) ─► normalise (HTML → text, country, remote, dates)
                              ▼
   canonical key = sha256(company key | normalised title | normalised location)
                              ▼
   upsert: new job / same job seen on another board (merge) / changed content (update)
                              ▼
   expiry: a job not listed by a source that answered successfully is expired,
           unless the listing is suspiciously empty (guard) — see below
```

- **Politeness**: at most `HUNTER_INGEST_PER_HOST` requests in flight per host, at most
  one request start every `HUNTER_INGEST_MIN_INTERVAL_S` per host, generic User-Agent
  naming the project, `Retry-After` honoured (capped), 429 / 5xx / network errors retried
  with exponential backoff and jitter, other 4xx never retried.
- **Incremental runs**: `hunter-ai ingest` fetches only sources that are *due*
  (`ingestion/run.py: is_due`): never fetched, data older than
  `HUNTER_INGEST_STALE_HOURS`, or failing and past their backoff (1 h, 2 h, 4 h… capped
  at 24 h). `--all` ignores this.
- **Expiry guard**: a board that suddenly lists nothing while it had at least
  `EMPTY_GUARD` = 5 jobs is not trusted (vendor incident, slug change): expiry waits for a
  second empty listing in a row.
- **Health**: each source keeps its last run, last success, status, error, consecutive
  failures, number of jobs and duration; `GET /api/sources` exposes it, the web app shows
  it on the Sources page.
- **Structured logs**: `hunter-ai ingest --json` prints one JSON object per source and
  one for the run (counts of found / new / merged / updated / expired, requests, seconds).
- **Discovery** (`hunter-ai discover`): tries candidate slugs on each vendor's public
  listing endpoint and keeps a board only if it answers with at least one job; boards
  whose identity is doubtful (vendor-reported name, no job in the home country, a much
  larger board elsewhere for the same name) go to a review file instead. See
  [sources/README.md](../sources/README.md).

## Matching engine

Everything runs per request, in memory, over the active jobs (at most `MAX_CANDIDATES` =
3,000, most recent first): no precomputed per-user index. That keeps the model simple
(a profile change is effective immediately) and is fast enough at this scale (measured
in [EVALUATION.md](EVALUATION.md)).

```
score = 100 × Σ wᵢ · componentᵢ / Σ wᵢ      over the components that are known
          relevance 0.35 · skills 0.30 · domain 0.15 · eligibility 0.20
if a hard eligibility check fails: score = min(score, 40)
```

| Component | Definition |
|---|---|
| relevance | 0.5 · minmax(BM25) + 0.5 · minmax(TF-IDF cosine) between the profile text and the posting; optionally RRF with embedding cosine |
| skills | (matched + 0.5 · learning) / 3, capped at 1, over the skills the posting cites (taxonomy with aliases) |
| domain | 1 if the title names a preferred domain, 0 if an avoided one, unknown otherwise |
| eligibility | share of known checks that pass: dates, duration, languages, country / work authorisation, final year, degree level |

- **BM25**: `idf(t) · tf·(k1+1) / (tf + k1·(1 − b + b·|d|/avgdl))`, k1 = 1.5, b = 0.75,
  `idf = ln(1 + (N − df + 0.5)/(df + 0.5))`.
- **TF-IDF**: sublinear tf (`1 + ln tf`), smoothed idf (`ln((1+N)/(1+df)) + 1`), L2
  normalisation, cosine.
- **RRF**: `Σ 1/(60 + rank)`; equal scores share a rank (a tie in one list leaves the
  decision to the other list).
- **Unknown ≠ bad**: a component the posting gives no information on is left out of the
  weighted mean instead of counting as 0, and the confidence level drops.
- **Eligibility checks** return `ok / issue / unknown`, a detail, and the posting's own
  sentence as evidence; the web app shows that sentence.
- **Feedback**: "relevant / not relevant / hide" are stored per user; hidden jobs are
  removed; liked and disliked postings feed a Rocchio-style term selection (terms frequent
  in liked postings and rare in disliked ones) appended to the query.
- **Embeddings (optional)**: `HUNTER_EMBEDDING_BACKEND=fastembed`, model
  `paraphrase-multilingual-MiniLM-L12-v2` (ONNX). `hunter-ai embed` stores one vector per
  job; the semantic layer is used only when every candidate job has a vector, so jobs
  without one are never silently ranked last.

## API and web app

- REST under `/api`, JSON in and out, validated by pydantic (bad input → 422). Reference:
  [API.md](API.md); interactive docs at `/api/docs` outside production.
- The web app is a Next.js build whose pages are static shells; data is fetched client-side
  from `/api/*`, which the Next.js server proxies to the API. The browser therefore sees
  one origin: cookies are first-party and `SameSite=Lax`, and the API needs no CORS in
  production.
- Authentication and the threat model: [SECURITY_MODEL.md](SECURITY_MODEL.md).

## Deployment shape

Two processes and a database: `api` (uvicorn, runs migrations at start), `web` (Next.js
standalone server), PostgreSQL 16 with pgvector; plus a scheduled `hunter-ai ingest`.
`docker-compose.yml` runs all of it locally; hosting options in
[DEPLOYMENT.md](DEPLOYMENT.md).
