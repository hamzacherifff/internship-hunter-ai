# Project status

Last updated: 2026-12-08. Every "verified" line was run on the date it gives (2026-12-04
unless stated); anything not run
is listed as such. Machine: Windows 11, 12 logical CPUs, Docker Desktop 29.7 (WSL2).

## Summary

| Area | State |
|---|---|
| Backend API, ingestion, matching engine | working, tested |
| Web app | working, checked in a browser and by the end-to-end script |
| PostgreSQL + pgvector | verified (migrations from empty, whole suite, Compose stack) |
| Public benchmark | run on 6,445 public postings, results in docs/EVALUATION.md |
| Human-labelled evaluation | **not started**: needs annotations by a person |
| Public GitHub repository | published: https://github.com/hamzacherifff/internship-hunter-ai |
| Hosted deployment | live on free tiers: https://internship-hunter-ai-one.vercel.app (Vercel) → Render API (Frankfurt) → Neon PostgreSQL 16 (Frankfurt) |

## Verified

**Tests and static checks** (local, and GitHub Actions CI on `main`: backend, frontend
and secrets jobs all pass; the scheduled ingestion workflow passes as a no-op without a
database):
- backend: ruff lint and format, mypy `--strict` on `src`, `tests`, `scripts`: clean;
- backend tests: 90 passed and 2 skipped (PostgreSQL-only) on SQLite; 92 passed on
  PostgreSQL 16 + pgvector (the suite refuses a database whose name lacks "test");
- frontend: ESLint and `tsc --noEmit` clean; production build succeeds (Docker image).

**Docker and database**
- both images build; `docker compose up -d --build` starts PostgreSQL + pgvector, the
  API and the web app; migrations apply from an empty database;
- production image run with `HUNTER_ENV=production`, `PORT=10000` and a plain
  `postgres://` URL: starts, migrates, reports healthy, hides `/api/docs`; 86 MiB of
  memory after start (web app: 38 MiB).

**End to end** (`backend/scripts/smoke_e2e.py` through the web proxy, real database):
14 of 14 steps pass: sign-up, sign-in, CSRF enforcement, profile, résumé upload,
recommendations with explanations, feedback, application tracking and analytics,
isolation between two users, market pages, export, account deletion.

**Ingestion**
- registry: 122 job boards for 121 companies in 10 countries (US 33, FR 25, GB 21, DE 16,
  SG 7, NL 6, CA 5, CH 5, SA 2, AE 2), each confirmed against the vendor's API;
- one full run: 122 sources, 0 failures, 181 requests, 38 s, 448 internships stored;
- second run: incremental and idempotent (0 new postings, 1 expired).

**Performance**: recommendations on 448 postings went from 7.3 s to 0.4 s (warm) after
caching the user-independent text analysis; old and new code gave identical results on
300 postings × 216 profiles.

**Security** (details in [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md)):
- gitleaks: no secret in the 21 commits of history nor in the tracked files (rescanned
  2026-12-04 after the author e-mail rewrite); trufflehog: none found;
- history and tracked files searched for personal e-mail addresses, phone numbers and
  local paths: none; screenshots show only the demo account and carry no EXIF;
- pip-audit and npm audit: no known vulnerability at the time of the audit;
- adversarial tests: PDF decompression bomb refused in 0.1 s, forged `X-Forwarded-For`
  ignored, cross-user access returns 404, `javascript:` URLs never stored.

**Hosted deployment** (2026-12-04): first scheduled-ingestion run from GitHub Actions
into Neon: 122 sources, 0 failures, 447 internships stored; the end-to-end script
passed 14 of 14 steps against https://internship-hunter-ai-one.vercel.app.

**Accounts and e-mail** (2026-12-08, local Docker stack with the Mailpit inbox): sign-up
sends a confirmation e-mail, its link confirms the address once; "forgot password" sends
a reset link that sets a new password, signs out other devices and signs this browser
in. Covered by 8 API tests (single use, expiry, replacement, rate limits, same answer for
unknown addresses, SMTP failure). Not yet active on the hosted instance: it needs an SMTP
provider and a domain.

**Speed** (hosted instance, 2026-12-08): first request after sleep 38 s; sign-up 1.6 s and
first recommendations 2.7 s on a warm API, before the Argon2 change.

**Product**: onboarding checklist on the first screen, feedback via GitHub issue forms,
`hunter-ai stats` for aggregate usage figures (no personal data).

## Evaluation

See [docs/EVALUATION.md](docs/EVALUATION.md).

## Known limitations

- Evaluation uses machine labels only (private silver labels, public proxy labels).
- The sign-up rate limit is site-wide behind the bundled proxy; rate limits are in memory.
- E-mail confirmation and password reset need an SMTP provider (not configured on the
  hosted instance yet); no multi-factor authentication.
- CSP allows inline scripts (Next.js bootstrap).
- Companies whose job boards are not on the five supported vendors are not covered;
  Workable answered HTTP 429 to this machine after repeated discovery runs.
- Semantic layer needs more memory than a free 512 MB instance.

## Waiting for the owner

1. Review the open Dependabot pull requests (the agent was not allowed to merge them).
2. Annotate postings for the human-labelled evaluation (see docs/EVALUATION.md).
