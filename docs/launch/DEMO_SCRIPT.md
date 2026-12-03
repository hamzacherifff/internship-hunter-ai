# Demo script (5 minutes)

For a live demo, an interview or a recorded video. Prepare beforehand: the stack running
(`docker compose up -d`), the registry ingested, a demo account with a filled profile
(use a fictitious persona, never a real person's résumé), one application already
tracked. Use a private browser window.

## 0:00 – The problem (30 s)

"Internship postings are spread over hundreds of company career sites. Generic job
boards rank by keywords and never tell you why a posting is or is not for you, or that
the posting says 'final-year students only' in its fourth paragraph."

## 0:30 – Recommendations (90 s)

1. Open **Recommendations**. Point at one score and open **Why this score?**
   - the four components and their bars;
   - matched, learning and missing skills;
   - an eligibility issue with the posting's own sentence quoted.
2. Show a posting capped at 40 because of a hard issue: "good skills cannot compensate
   for a start date that does not fit".
3. Click **Not relevant** on one, **Relevant** on another, reload: "feedback adds terms
   to the query (Rocchio); removing the feedback removes them".

## 2:00 – Profile and résumé (45 s)

Open **Profile**, upload a demo résumé PDF: skills and languages are *suggested*, never
applied silently. "The file is not stored, only the extracted text, which you can
delete."

## 2:45 – Tracking (30 s)

**Track** a posting, open **Applications**, change the status, show **Analytics**
(response rate, median days to answer). "Computed from your own status history."

## 3:15 – Under the hood (75 s)

- `sources/registry.yaml`: 122 official job-board APIs in 10 countries, checked by
  `hunter-ai discover`; polite fetching (per-host limits, `Retry-After`).
- `docs/EVALUATION.md`: "BM25 was hard to beat; embeddings did not win significantly on
  my data, so they are optional. Every number has a confidence interval, and the labels
  are machine labels: human labels are the next step."
- `docs/portfolio/ENGINEERING_CHALLENGES.md`: pick one story (ties in RRF, or the PDF
  decompression bomb).

## 4:30 – Close (30 s)

"Open source, Apache-2.0, runs for free. Nothing is ever sent or applied to on your
behalf." Show the repository page.

## Questions to expect

See [INTERVIEW_PREPARATION.md](../../INTERVIEW_PREPARATION.md), topics 1, 2, 7 and 13.
