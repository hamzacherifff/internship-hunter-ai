# Technical architecture (one page)

The full description is [docs/ARCHITECTURE.md](../ARCHITECTURE.md); this page is the
version to present in five minutes.

```
 Job-board APIs ──► ingestion (async, polite) ──► PostgreSQL + pgvector
 (Greenhouse, Lever,     normalise, dedup,          jobs, companies, sources,
  Ashby, Workable,       expire, health             users, profiles, feedback,
  SmartRecruiters)                                   applications
                                                          ▲
 Browser ──► Next.js (same origin, /api proxy) ──► FastAPI ┘
                                                     │
                                                     └─► matching engine, per request:
                                                         relevance (BM25 + TF-IDF,
                                                         optional embeddings via RRF)
                                                         + skills + domain + eligibility
                                                         → score, breakdown, quotes
```

| Layer | Technology | Key files |
|---|---|---|
| Web | Next.js 16, React, Tailwind, strict CSP | `frontend/next.config.ts`, `frontend/src/app/` |
| API | FastAPI, Pydantic, cookie sessions + CSRF header | `backend/src/hunter_ai/api/` |
| Engine | pure Python, from-scratch BM25 / TF-IDF / RRF / Rocchio | `backend/src/hunter_ai/matching/` |
| Evaluation | bootstrap and paired bootstrap, public benchmark | `backend/src/hunter_ai/evaluation/` |
| Ingestion | httpx async, per-host limits, retries | `backend/src/hunter_ai/ingestion/` |
| Data | SQLAlchemy 2, Alembic, PostgreSQL 16 + pgvector (SQLite in development) | `backend/src/hunter_ai/db/` |
| Delivery | Docker, Compose, GitHub Actions (CI, scheduled ingestion), Render, Vercel, Neon | `docker-compose.yml`, `.github/workflows/`, `render.yaml` |

Numbers worth knowing (all measured, see the linked documents):

- registry of 122 job boards for 121 companies in 10 countries; one full ingestion on
  2026-12-03: 0 failures, 448 internships, 181 requests, 38 s;
- recommendation latency on 448 postings: 7.3 s before the caching refactor, 0.4 s after;
- API memory after start: 86 MiB (production image);
- tests: 90 pass on SQLite (2 PostgreSQL-only tests skipped), 92 on PostgreSQL + pgvector.
