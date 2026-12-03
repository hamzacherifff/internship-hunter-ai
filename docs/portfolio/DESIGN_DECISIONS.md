# Design decisions

Each decision: the options, what was chosen, why, and what would change it.

## Lexical engine by default, embeddings optional

- **Options**: BM25 / TF-IDF; sentence embeddings; fusion; cross-encoder reranking.
- **Chosen**: BM25 + TF-IDF relevance inside an explainable engine; embeddings as an
  optional ONNX layer fused by RRF.
- **Why**: on the private evaluation no method beat BM25 significantly on NDCG@10; the
  cross-encoder made the top worse and cost about 10 s per query on CPU; embeddings need
  about 0.5 to 1.2 GB of memory, more than a free instance has. Lexical scores can be
  explained term by term.
- **Would change if**: human-labelled data showed a significant gain for embeddings, or
  postings in many languages made vocabulary mismatch the main error.

## Explainable additive score instead of a learnt model

- **Chosen**: a weighted mean of four components in [0, 1], with a cap when a hard
  eligibility issue is found.
- **Why**: one user has a few dozen judgments at most; a learnt ranker would overfit and
  could not say why. The ablation showed each component's contribution, and the cap
  encodes a rule users expect (good skills do not fix a wrong start date).
- **Would change if**: there were many users with interaction data (learning to rank).

## Eligibility checks are rules with quoted evidence

- **Why**: "Final-year students only" or "start in January 2026" is either written or
  not. A rule can quote the sentence; a model's guess cannot be checked by the user.
  Unknown is a first-class verdict: the absence of a statement is never treated as a
  pass.

## Per-request ranking, no precomputed scores

- **Why**: profiles and feedback change at any time; with at most 3000 candidates and
  cached text analysis a request takes well under a second. Precomputation would cost
  users × postings after every ingestion.

## Official job-board APIs only

- **Why**: Greenhouse, Lever, Ashby, Workable and SmartRecruiters publish job boards for
  exactly this purpose; no scraping of pages, no login, no CAPTCHA, terms respected.
  Discovery only checks candidate slugs against these APIs.
- **Cost**: companies using other systems (Workday, in-house sites) are not covered.

## PostgreSQL + pgvector, SQLite for development

- **Why**: one database for relational data and vectors; SQLite makes the tests run in
  seconds with nothing installed. The whole suite also runs on PostgreSQL in CI, which
  caught a real bug (see ENGINEERING_CHALLENGES.md #1).

## Synchronous API, asynchronous ingestion

- **Why**: ingestion waits on hundreds of HTTP responses (async helps); the API does short
  database work and CPU-bound ranking (async would not help and would block the loop on
  CPU work). FastAPI runs sync routes in a thread pool.

## Cookie sessions behind a same-origin proxy

- **Why**: HttpOnly cookies cannot be read by injected scripts, unlike tokens in
  `localStorage`; the Next.js proxy keeps the cookie first-party (no CORS, no third-party
  cookies). CSRF is handled with a per-session header token.

## No analytics, no third-party scripts

- **Why**: users store career plans and CV text. The product works without tracking; the
  CSP forbids any third-party origin.

## Evaluation on machine proxy labels, stated as such

- **Why**: human labels take time; machine labels allow a reproducible public benchmark
  today. Every result says which labels it uses, and the title used to make the label is
  hidden from the methods. Human labels remain the missing piece (see
  `docs/EVALUATION.md`).
