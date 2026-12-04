# Internship Hunter AI v0.1.0

First public version: an open-source internship search platform that collects postings
from companies' official job-board APIs and ranks them for each student with an
explainable engine.

## Highlights

- 122 verified job boards (Greenhouse, Lever, Ashby, Workable, SmartRecruiters) for 121
  companies in 10 countries; polite, incremental ingestion with deduplication and expiry.
- Every score explained: component breakdown, matched and missing skills, and the
  posting's own sentence when an eligibility rule is not met.
- Accounts, résumé parsing (the file is never stored), application tracking, data export
  and deletion. No tracking, no third-party scripts.
- Evaluation with stated methods and limits: bootstrap intervals, paired tests, and a
  public benchmark anyone can reproduce (`hunter-ai bench-fetch`, `bench-run`).
- Runs locally with Docker Compose, or on free tiers (Neon, Render, Vercel, GitHub
  Actions): see docs/DEPLOYMENT.md.

## Known limitations

Machine labels only so far (no human-labelled evaluation yet); sign-up rate limit is
site-wide behind the bundled proxy; no e-mail verification, password reset or MFA. Full
list in PROJECT_STATUS.md and docs/SECURITY_MODEL.md.

Full changelog: CHANGELOG.md.
