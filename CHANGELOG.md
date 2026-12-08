# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- E-mail confirmation and password reset through any SMTP provider (off when SMTP is not
  configured); local Mailpit inbox in Docker Compose to see the messages.
- Redesigned sign-up and sign-in: two-column layout, password show/hide and strength
  hint, plain-language errors, "Forgot password?", and a message explaining the wait
  when the free API is starting.
- `/api/ping` (no database) and `/api/config`; pages seen before sign-in wake the API
  on load; optional `keep-warm` workflow (daytime pings, within Render's free hours).
- Logo, menu icons, account avatar, confirmation banner with resend, welcome message
  after sign-up, figures strip on the landing page.

### Changed
- Argon2id parameters set to OWASP's recommendation (19 MiB, 2 passes): sign-up and
  sign-in no longer spend about a second hashing on a free CPU.

## [0.1.0] - 2026-12-03

First public version.

### Added
- Ingestion from the public job-board APIs of Greenhouse, Lever, Ashby, Workable and
  SmartRecruiters: async client with per-host concurrency limit and request spacing,
  retries with backoff and `Retry-After`, cross-source deduplication, expiry with an
  empty-listing guard, per-source health, incremental runs with failure backoff,
  structured JSON logs.
- `hunter-ai discover` and a registry of 122 boards for 121 companies in 10 countries,
  each checked against the vendor's API, with identity checks and a review list.
- Explainable matching engine: BM25 + TF-IDF relevance, skill taxonomy, title domain,
  eligibility checks with quoted evidence (dates, duration, languages, country and work
  authorisation, final year, degree level), confidence level, Rocchio feedback; optional
  ONNX sentence embeddings fused by RRF.
- Résumé upload (PDF, text) with suggested skills, sections and languages; the file is
  never stored.
- Application tracking with dated status history and analytics.
- Accounts with Argon2id, hashed session tokens, CSRF protection, rate limits, data
  export and account deletion.
- Web app (Next.js, Tailwind): recommendations with explanations, job detail, profile,
  applications, analytics, companies, sources, settings; light and dark themes.
- Public benchmark (`hunter-ai bench-fetch`, `bench-run`) on public postings with machine
  proxy labels and synthetic personas.
- Docker images, Docker Compose stack (PostgreSQL + pgvector), CI (lint, strict typing,
  tests on SQLite and PostgreSQL, builds, dependency audits, secret scan).
- Free-tier deployment: Render blueprint, scheduled ingestion workflow, `PORT` support,
  plain `postgres://` URLs accepted; guide in `docs/DEPLOYMENT.md`.

### Changed
- Recommendations 18 times faster on 448 postings (7.3 s to 0.4 s, measured locally):
  the user-independent text analysis of postings is cached and warmed at start-up.

### Fixed (found while validating this release)
- RRF gave tied scores different ranks depending on database row order.
- A crafted PDF could take about a minute and 640 MiB to parse; strict limits now refuse
  it in 0.1 s.
- Behind the web proxy every visitor shares one address, so the sign-up limit (5 per
  hour per address) was in effect 5 per hour for the whole site. Now configurable
  (`HUNTER_SIGNUPS_PER_HOUR`, default 30) and documented; forwarded headers are trusted
  only from configured proxies.
- Posting links from vendors are kept only if they are http(s).
- Companies imported without industries were stored with a JSON null and broke the
  companies page.
- PhD-only postings were not flagged for master's students.
- Benchmark: results depended on the order of the corpus file (ties); inside bootstrap
  draws ties were broken differently than on the full set, so an interval could exclude
  its own point estimate; AUC counted tied pairs as fully right or wrong instead of one
  half.
- A posting text containing U+2028 broke the benchmark corpus reader.
- The contributor guide pointed the PostgreSQL tests at the application database, which
  the tests empty; they now refuse any database whose name does not contain "test".
- The résumé upload button showed the browser's language and was truncated.
