# Internship Hunter AI

Open-source internship search platform: postings are collected from companies' official
job-board APIs, ranked against each user's profile by an explainable engine, and tracked
through the application process.

Every score comes with its breakdown, the skills you have and lack, and, when a posting
conflicts with your constraints (dates, duration, degree, languages, visa), the exact
sentence that says so.

> Status: live at https://internship-hunter-ai-one.vercel.app (free tiers: Vercel, Render,
> Neon; the API sleeps after 15 min idle, so the first request can take about a minute). See [PROJECT_STATUS.md](PROJECT_STATUS.md) for what is tested
> and what is not.

![Recommendations with the score explanation open](docs/screenshots/recommendations.jpg)

## Features

| Area | What it does |
|---|---|
| Ingestion | Greenhouse, Lever, Ashby, Workable and SmartRecruiters public job-board APIs. Async, polite (per-host concurrency limit, retries with backoff, `Retry-After` honoured), internship-title filter, cross-source deduplication, expiry of closed postings, per-source health. |
| Matching | BM25 + TF-IDF hybrid relevance, skill taxonomy with aliases (R, C, Go, Tableau… without false positives), title-domain fit, deterministic eligibility checks with quoted evidence, confidence level, Rocchio feedback. Optional sentence embeddings (ONNX Runtime) fused by RRF. |
| Explanations | Score 0-100, per-component bars, matched / learning / missing skills, eligibility issues with the posting's own sentence, what the posting does not say. |
| Resume | PDF or text upload; text extracted, sections and skills detected and *suggested*. The file itself is never stored. |
| Tracking | Applications with a dated status history; analytics (response rate, positive rate, median time to answer, weekly volume) computed from it. |
| Accounts | E-mail + password (Argon2id), hashed session tokens in HttpOnly cookies, CSRF header, rate-limited sign-in, data export and account deletion. |
| Web app | Next.js + Tailwind, light and dark themes, keyboard and screen-reader friendly, responsive. |

Nothing is ever sent or applied to on the user's behalf.

## Quick start

### With Docker

```bash
docker compose up -d --build           # PostgreSQL + pgvector, API on :8000, web on :3000
docker compose exec api hunter-ai import-sources /app/sources/example.yaml
docker compose exec api hunter-ai ingest
```

`sources/` is mounted read-only in the API container. `example.yaml` lists 8 boards;
`registry.yaml` lists 122 boards in 10 countries (see [sources/README.md](sources/README.md)).

### Without Docker (SQLite)

Requirements: Python 3.12+ with [uv](https://docs.astral.sh/uv/), Node.js 24.

```bash
cd backend
uv sync
uv run hunter-ai migrate
uv run hunter-ai import-sources ../sources/example.yaml
uv run hunter-ai ingest                 # fetches the boards once (~10 s)
uv run hunter-ai serve                  # http://127.0.0.1:8000/api/docs

cd ../frontend
npm ci
npm run build && npm start              # http://localhost:3000
```

Create an account, fill in the profile (the first screen lists what is missing), and the
recommendations page ranks the ingested internships. Run `hunter-ai ingest` on a schedule
to keep postings fresh: it only fetches the sources that are due. Free hosting:
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

| Profile | Sources |
|---|---|
| ![Profile page](docs/screenshots/profile.jpg) | ![Source health](docs/screenshots/sources.jpg) |

## Architecture

```
            job-board APIs (Greenhouse, Lever, Ashby, Workable, SmartRecruiters)
                                  │  httpx, async, per-host limits, retries
                                  ▼
  hunter-ai ingest ──► normalise ──► dedup (canonical key) ──► PostgreSQL + pgvector
                                                                    │
  Next.js (static shell, client data) ──/api──► FastAPI ──► matching engine (per request)
                                                    │          BM25 + TF-IDF, skills,
                                                    │          eligibility, feedback,
                                                    │          optional embeddings (RRF)
                                                    └──► profiles, resumes, feedback,
                                                         applications, analytics
```

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · security:
[docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md) · API:
[docs/API.md](docs/API.md) · deployment: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## How the ranking was chosen

Several methods were benchmarked on 570 real postings from one person's search, labelled
by a production pipeline (machine labels), with bootstrap confidence intervals, paired
tests and ablations: TF-IDF, BM25, hybrids, four sentence-embedding set-ups (PyTorch and
ONNX), fusion, and a cross-encoder.

- No method beat BM25 significantly on NDCG@10; the full lexical engine had the best AUC
  (0.717, 95% CI 0.67 to 0.76).
- Embeddings brought no significant gain on these labels; the cross-encoder made the top
  of the ranking worse and cost about 10 s per query on CPU.
- ONNX Runtime gave the same metrics as PyTorch (AUC 0.677 both) with half the memory.

A public benchmark on 6,445 postings anyone can fetch (machine labels from job titles,
titles hidden from the methods, five synthetic personas) points the same way: the full
engine had the best NDCG@10 (0.865 vs BM25 0.816, not significant per persona), and
embeddings alone or fused with BM25 did not improve consistently.

So the default engine is lexical, and embeddings are an optional ONNX layer. The data
behind these numbers is private and is not in this repository; the method, its limits
and the full tables are in [docs/EVALUATION.md](docs/EVALUATION.md), with a public,
reproducible benchmark on postings anyone can fetch. A human-labelled evaluation is the
next step; it needs annotations by people.

## Repository layout

```
backend/    FastAPI app, ingestion, matching engine, evaluation statistics, tests
frontend/   Next.js web app
sources/    job-board registry (122 boards), example list, discovery candidates
docs/       architecture, security model, evaluation, deployment, portfolio
```

## Development

```bash
cd backend
uv run ruff check . && uv run ruff format --check .
uv run mypy src tests scripts           # strict
uv run pytest                           # SQLite
docker compose exec db createdb -U hunter hunter_test   # dedicated: the tests drop tables
HUNTER_TEST_DATABASE_URL=postgresql+psycopg://hunter:hunter-dev-only@127.0.0.1:5432/hunter_test \
  uv run pytest                         # the whole suite on PostgreSQL + pgvector
cd ../frontend && npm run lint && npm run build
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Learning the codebase:
[LEARNING_GUIDE.md](LEARNING_GUIDE.md) and
[INTERVIEW_PREPARATION.md](INTERVIEW_PREPARATION.md). Case study and design notes:
[docs/portfolio/](docs/portfolio/).

## Licence

[Apache-2.0](LICENSE).
