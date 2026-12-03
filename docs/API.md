# API reference

REST API under `/api`, JSON in and out. The complete machine-readable schema is served at
`/api/openapi.json` and the interactive documentation at `/api/docs` (both disabled when
`HUNTER_ENV=production`). This page is the human summary; it was written from that
schema on 2026-12-03.

## Conventions

- **Authentication**: a session cookie (`hunter_session`, HttpOnly) set by sign-up or
  sign-in. All endpoints except `healthz`, `auth/signup` and `auth/login` require it
  (401 otherwise).
- **CSRF**: every `POST`, `PUT`, `PATCH` and `DELETE` made with a session must send the
  header `X-CSRF-Token` with the `csrf_token` returned by sign-up, sign-in or `auth/me`
  (403 otherwise).
- **Errors**: `{"detail": "..."}`, or for validation errors (422) the list of invalid
  fields. A resource that belongs to another user answers 404, like a missing one.
- **Times** are ISO-8601 in UTC; dates are `YYYY-MM-DD`; countries are ISO-3166 alpha-2.

## Endpoints

| Method and path | Body → response | Notes |
|---|---|---|
| `GET /healthz` | → `{status, active_jobs}` | checks the database |
| `POST /auth/signup` | `{email, password, display_name?}` → 201 `{user, csrf_token}` | password 10 to 256 characters; rate-limited; 409 if the e-mail exists; 403 if sign-ups are closed (`HUNTER_ALLOW_SIGNUP=false`) |
| `POST /auth/login` | `{email, password}` → `{user, csrf_token}` | 401 on bad credentials (same answer for an unknown e-mail); 429 after 10 attempts in 15 min |
| `POST /auth/logout` | → 204 | deletes the session |
| `GET /auth/me` | → `{user, csrf_token}` | |
| `GET /account/export` | → `{user, profile, resumes, feedback, applications}` | everything stored about the user |
| `DELETE /account` | → 204 | deletes the user and all personal data |
| `GET /profile` | → profile | created empty on first access |
| `PUT /profile` | profile → profile | see fields below |
| `POST /resumes` | multipart `file` (PDF, .txt, .md; ≤ 5 MB) → 201 résumé | returns detected skills, languages, sections and warnings as *suggestions*; 413 if too large, 422 if unreadable |
| `GET /resumes` | → résumé[] | |
| `DELETE /resumes/{id}` | → 204 | |
| `GET /jobs?q=&country=&include_expired=&limit=&offset=` | → `{total, items: job[]}` | `q` searches title and company; `limit` ≤ 200 |
| `GET /jobs/{id}` | → job with `description`, `sources` | |
| `GET /recommendations?limit=&country=` | → recommendation[] | ranked for the signed-in user, see below |
| `PUT /jobs/{id}/feedback` | `{label: like \| dislike \| hide}` → 204 | `hide` removes the job from recommendations |
| `DELETE /jobs/{id}/feedback` | → 204 | |
| `GET /applications` | → application[] | |
| `POST /applications` | `{job_id?, company?, title?, url?, status?, notes?}` → 201 application | from a job (fields copied) or entered by hand |
| `PATCH /applications/{id}` | `{status?, notes?, event_note?}` → application | a status change appends a dated event |
| `DELETE /applications/{id}` | → 204 | |
| `GET /analytics` | → `{total, by_status, sent, response_rate, positive_rate, median_days_to_response, applications_per_week}` | rates are `null` when nothing was sent |
| `GET /companies?q=&startups_only=&limit=` | → company[] with `open_internships` | |
| `GET /sources` | → source[] | health of every job board |

### Profile fields

| Field | Type | Meaning |
|---|---|---|
| `summary` | text ≤ 4,000 | free text: studies, projects, what you look for |
| `skills`, `learning_skills` | string[] | canonicalised against the skill taxonomy |
| `preferred_domains`, `avoided_domains` | string[] | matched against posting titles |
| `earliest_start`, `latest_start` | date | acceptable start window |
| `duration_min`, `duration_max` | months 1 to 24 | |
| `languages` | string[] | languages you can work in |
| `target_countries`, `authorized_countries` | ISO-2[] | where you want to work; where you need no sponsorship |
| `blocked_companies` | string[] | never recommended |
| `final_year` | bool | for postings reserved to final-year students |
| `degree_level` | `bachelor` \| `master` \| `phd` \| null | for postings restricted to a degree |

### Recommendation

```json
{
  "job": {"id": "…", "title": "Data Science Intern", "company_name": "…", "location": "Paris",
          "country": "FR", "remote": false, "url": "https://…", "posted_at": "2026-11-20",
          "first_seen": "…", "expired_at": null},
  "score": 78,
  "confidence": "high",
  "breakdown": {"relevance": 0.81, "skills": 1.0, "domain": 1.0, "eligibility": 0.75},
  "matched_skills": ["Python", "SQL"],
  "learning_skills": ["Spark"],
  "missing_skills": ["Scala"],
  "checks": [{"name": "start_date", "verdict": "issue", "detail": "…",
              "evidence": "Start date: January 2026", "hard": true}],
  "explanation": ["…"],
  "feedback": null
}
```

`breakdown` values are in [0, 1] or `null` when the posting gives no information on that
component (then it does not count in the score). The formula is in
[ARCHITECTURE.md](ARCHITECTURE.md#matching-engine).
