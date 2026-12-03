# Contributing

Thanks for helping. Issues and pull requests are welcome, in English.

## Set up

Requirements: Python 3.12+ with [uv](https://docs.astral.sh/uv/), Node.js 24, and
optionally Docker (for PostgreSQL).

```bash
cd backend && uv sync          # add --extra semantic for the embedding layer
cd ../frontend && npm ci
```

## Before opening a pull request

```bash
cd backend
uv run ruff check . && uv run ruff format --check .
uv run mypy src tests scripts          # strict mode
uv run pytest                          # SQLite
docker compose up -d db                # then the same suite on PostgreSQL + pgvector,
docker compose exec db createdb -U hunter hunter_test   # in a separate database (dropped!)
HUNTER_TEST_DATABASE_URL=postgresql+psycopg://hunter:hunter-dev-only@127.0.0.1:5432/hunter_test uv run pytest
cd ../frontend && npm run lint && npm run build
```

The tests drop every table of that database; they refuse to run unless its name contains
"test". CI runs all of this, plus a secret scan and dependency audits. On Windows, use
`127.0.0.1`, not `localhost`, in the database URL (it can resolve to IPv6 first).

## Rules of the project

- **Every bug fix comes with a regression test** that fails without the fix.
- **No claim without a measurement.** Documentation states what was measured, how, and
  when. A number that cannot be reproduced does not go in.
- **Ranking changes are benchmarked** (`hunter-ai bench-run`, see
  [docs/EVALUATION.md](docs/EVALUATION.md)) and report the paired comparison with the
  current engine. Tune only on the `tune` split.
- **Sources**: only public job-board APIs offered by the vendors. No scraping of career
  pages, no login-protected data, no CAPTCHA bypass, no LinkedIn.
- **Privacy**: no personal data in fixtures, logs or issues. Test accounts use
  `example.com`.
- Database changes come with an Alembic migration (`alembic revision --autogenerate`),
  and `alembic check` must report no drift (tested on PostgreSQL).

## Adding a job board vendor

1. A parser in `backend/src/hunter_ai/ingestion/sources.py` returning `RawJob`s, plus its
   URL template in `LIST_URLS`.
2. Tests with a payload of the vendor's documented shape (`tests/test_ingestion.py`).
3. Add the vendor to `PROBE_KINDS` in `ingestion/discover.py` if boards can be found by
   slug.

## Adding companies

Add them to `sources/candidates.yaml` and run `hunter-ai discover`. Do not add boards to
`registry.yaml` by hand unless you have checked that they belong to the company.
