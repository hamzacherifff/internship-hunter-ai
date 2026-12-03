# Job-board sources

| File | What it is |
|---|---|
| `candidates.yaml` | Companies worth checking (209: AI, data, software, fintech, quant; US, CA, FR, GB, CH, NL, DE, SG, SA, AE). Hand-written input. Being listed here proves nothing. |
| `registry.yaml` | **Generated** by `hunter-ai discover`. Boards that answered on their vendor's public API with at least one open job on the `checked` date, and raised no identity doubt. |
| `registry.review.yaml` | **Generated**. Boards that answered but may belong to another company with the same name. Not imported by default. |
| `example.yaml` | Eight boards, for a quick local try. |

## Use

```bash
cd backend
uv run hunter-ai import-sources ../sources/registry.yaml   # or example.yaml
uv run hunter-ai ingest                                    # incremental; --all to force
```

## Regenerate the registry

```bash
uv run hunter-ai discover ../sources/candidates.yaml ../sources/registry.yaml
```

For each candidate, the command tries the slugs given in the file and the ones derived
from the name (`hudsonrivertrading`, `hudson-river-trading`, `hudson_river_trading`) on
the public listing endpoints of Greenhouse, Lever, Ashby, Workable and SmartRecruiters:
about 15 to 25 requests per company, with the same politeness as ingestion (per-host
concurrency limit and request spacing, 404 never retried).

### Identity checks

An answering board is not proof that it belongs to the intended company: slugs are first
come, first served. A board goes to `registry.review.yaml` when:

- the company name returned by the vendor (Greenhouse, SmartRecruiters) does not contain
  the expected name;
- its jobs have known locations and none is in the candidate's home country;
- it is under 10% of the size of another board found for the same name (often a test or
  abandoned account).

Real cases from the 2026-12-03 run: Greenhouse `ramp` is a one-job board called "RAMP"
(the fintech is on Ashby with 173 jobs); SmartRecruiters `palantir` lists jobs in GB and
SG only; Ashby `sweep` is a US sales team, not the French company. The checks also flag
genuine boards (a US-headquartered company hiring mostly abroad): the review file is for a
human to decide, and an entry moved to `registry.yaml` by hand is imported like the others.

## Result of the 2026-12-03 run

- 122 boards for 121 of 209 candidates; 15 boards to review.
- Boards by country: US 33, FR 25, GB 21, DE 16, SG 7, NL 6, CA 5, CH 5, SA 2, AE 2.
- By vendor: Ashby 52, Greenhouse 51, Lever 13, SmartRecruiters 6.
- 13,254 open jobs listed, of which 430 had internship-like titles that day.
- Gaps: 88 candidates have no board in `registry.yaml`. Most answered on none of these
  five vendors (they probably publish through another ATS or their own site); a few only
  through a flagged board. Saudi Arabia and the UAE are thinly covered (2 boards each):
  most candidates there answered on none of these five vendors.

## Terms

Only documented public endpoints that the vendors provide so that companies can publish
their openings (job-board / posting APIs) are used; no login, no scraping of career pages,
no CAPTCHA, no LinkedIn. The text of postings is stored to rank them and is shown with a
link to the original posting. A company can ask for its board to be removed by opening an
issue.
