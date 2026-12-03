# Case study: Internship Hunter AI

## Context

The project started as a private tool its author built for their own internship search
(data science and AI, spring 2027 start). It collected postings, scored them with an LLM
and prepared applications for manual review. That tool worked, but it was single-user,
depended on paid model calls, and nobody, its author included, knew how good its
ranking really was.

Internship Hunter AI is the open-source rewrite: multi-user, free to run, no LLM in the
ranking path, and evaluated with stated methods.

## Goals and constraints

- Rank internships for any student, and **explain** every score.
- Use only official job-board APIs; respect their terms and rate limits.
- Never act on the user's behalf (no applications sent, no messages).
- Free infrastructure only.
- Scientific honesty: no number without its method, no fabricated labels or metrics.

## What was built

- **Ingestion** from Greenhouse, Lever, Ashby, Workable and SmartRecruiters, with a
  registry of 122 verified boards in 10 countries, incremental runs, per-host politeness,
  deduplication across boards and expiry ([ARCHITECTURE.md](../ARCHITECTURE.md)).
- **Engine**: BM25 and TF-IDF implemented from scratch, a skill taxonomy, eligibility
  rules that quote the posting's sentence, Rocchio feedback, optional ONNX embeddings
  fused by RRF.
- **Product**: accounts, profile with résumé parsing, explained recommendations,
  application tracking and analytics, data export and deletion.
- **Evaluation** tooling: metrics, bootstrap intervals, paired tests, a public
  benchmark anyone can reproduce ([EVALUATION.md](../EVALUATION.md)).

## Key decisions

1. **Lexical first.** On the private labels, no method beat BM25 significantly on
   NDCG@10; the cross-encoder was worse and slow; embeddings cost 0.5 to 1.2 GB of
   memory. The engine stays lexical, embeddings are optional. See
   [DESIGN_DECISIONS.md](DESIGN_DECISIONS.md).
2. **Rules for eligibility.** A start date or a "final-year only" clause is written or
   not; a rule can quote it, the user can check it.
3. **Separate the evidence.** Private silver labels, public proxy labels and (future)
   human labels are reported separately, each with its limits.

## Results (measured)

- Public benchmark, 6,445 postings, 5 personas: full engine NDCG@10 0.865 vs BM25 0.816
  (macro-average); no per-persona difference significant at 95%; the full engine's AUC
  is lower than BM25's for four of five personas.
- Recommendation latency on 448 postings: 7.3 s → 0.4 s.
- One registry ingestion: 122 sources, 0 failures, 448 internships, 38 s.
- Tests: 92 on PostgreSQL + pgvector; end-to-end script 14 of 14 steps.

## What went wrong, and what it taught

Two tie-handling bugs (one in rank fusion, one in the bootstrap), a decompression-bomb
PDF, and a first security fix that made things worse. Each is described with its fix in
[ENGINEERING_CHALLENGES.md](ENGINEERING_CHALLENGES.md). The common lesson: results that
look impossible, or fixes that were not tested against the attack, are where the bugs are.

## What is next

- Human-labelled evaluation (200 postings) to measure relevance instead of agreement.
- A public deployment on free tiers ([DEPLOYMENT.md](../DEPLOYMENT.md)).
- Vector search inside PostgreSQL (pgvector index) if the candidate set grows.
