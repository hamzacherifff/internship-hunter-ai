# Interview preparation

A curriculum built on this codebase. For each topic: what to be able to explain, where it
lives in the code, exercises, and hard questions an interviewer may ask.

**Rules for the exercises marked "without AI"**: no assistant, no autocomplete beyond
the editor's own; documentation and the course notes are allowed. Write the code, run the
tests, and only then compare with the repository. The goal is to be able to do it on a
whiteboard or in a live-coding interview.

Paths are relative to `backend/src/hunter_ai/` unless stated otherwise. Run tests with
`cd backend && uv run python -m pytest tests/<file> -q`.

Suggested order: 1, 2, 3, 4, 5, 6, 7, 8 (the ranking and evaluation core), then 9 to 16.

---

## 1. Architecture walkthrough

**Explain in 3 minutes, then in 30 seconds.**
- Two processes and a database: the ingestion command (`cli.py ingest`, async HTTP) fills
  shared tables; the API (`api/`) serves per-user data and computes recommendations on
  request; the Next.js app (`frontend/`) proxies `/api/*` so the session cookie is
  first-party.
- Ranking happens per request, in memory, over at most `MAX_CANDIDATES = 3000` active
  postings (`services.py`). No precomputed per-user scores: the profile can change at any
  time, and 3000 postings score in well under a second once text analysis is cached.
- Data flow of one recommendation: `routes.get_recommendations` → `services.recommendations`
  (filter hidden / blocked, Rocchio terms) → `matching.recommend.recommend` (relevance,
  skills, domain, eligibility, cap) → JSON with explanations.

**Source files**: `docs/ARCHITECTURE.md`, `api/app.py`, `api/routes.py`, `services.py`,
`matching/recommend.py`, `ingestion/run.py`, `frontend/next.config.ts`.

**Exercises**
1. Draw the architecture from memory (boxes, arrows, which process writes which table).
   Compare with `docs/ARCHITECTURE.md`.
2. Trace a request: put a breakpoint (or `print`) in `services.recommendations`, call
   `GET /api/recommendations` from the web app, and write down every function called.
3. *Without AI*: add an endpoint `GET /api/jobs/{id}/similar` returning the 5 active postings
   with the highest BM25 score against the given posting's text. Include a test in
   `tests/test_api.py` (another user's feedback must not matter; an unknown id gives 404).

**Hard questions**
- Why not precompute scores for every user after each ingestion? When would you switch?
  (Cost is users × postings per ingestion; worth it when requests are far more frequent
  than profile or corpus changes, or when the per-request cost exceeds the latency budget.)
- What breaks first at 100× the users? At 100× the postings? (Per-request scoring is
  O(postings); the in-memory rate limiter is per process; sync DB sessions per thread.)
- Why is the API synchronous while ingestion is asynchronous? (See topic 9.)

---

## 2. BM25: mathematical derivation

**Explain**: the formula in `matching/retrieval.py`,

  score(q, d) = Σ_{t ∈ q} idf(t) · tf·(k1 + 1) / (tf + k1·(1 − b + b·|d|/avgdl)),
  idf(t) = ln(1 + (N − df + 0.5)/(df + 0.5)),

and where each part comes from.

1. **Probability ranking principle**: rank by P(relevant | d, q). Under the *binary
   independence model* (terms independent given relevance, presence/absence only), the
   log-odds decomposes into a sum over query terms present in d of the
   Robertson–Spärck Jones weight
   w = log[ p(1 − u) / (u(1 − p)) ], p = P(t ∈ d | relevant), u = P(t ∈ d | not relevant).
2. **No relevance information**: estimate u ≈ df/N (most documents are not relevant) and
   take p = 0.5 (no idea). Then w ≈ log((N − df)/df). With the +0.5 corrections (a
   smoothed estimate from the 2×2 contingency table with R = r = 0):
   log((N − df + 0.5)/(df + 0.5)). This is negative when df > N/2; adding 1 inside the
   log (Lucene's variant, used here) keeps it positive.
3. **Term frequency**: the 2-Poisson "eliteness" model says the evidence from tf grows and
   saturates. BM25 approximates it with tf/(tf + k1): 0 at tf = 0, → 1 as tf → ∞, and k1
   sets how fast. Multiplying by (k1 + 1) makes the factor equal 1 at tf = 1 for a
   document of average length (convenient scale, does not change the ranking).
4. **Length normalisation**: a long document has more occurrences by chance. Replace k1 by
   K = k1·(1 − b + b·|d|/avgdl): b = 0 ignores length, b = 1 normalises fully.

**Source files**: `matching/retrieval.py` (`BM25Index`), `tests/test_matching.py`.

**Exercises**
1. By hand: corpus of three documents `["python sql", "python python python", "excel"]`,
   query `["python"]`, k1 = 1.5, b = 0.75. Compute every score. Check with
   `BM25Index(docs).scores(["python"])`.
2. *Without AI*: reimplement `BM25Index` (constructor and `scores`) in a fresh file from the
   formula alone, with an inverted index. Make `tests/test_matching.py` pass against it.
3. Show numerically that for k1 → 0 BM25 becomes "idf of the matched terms" (binary), and
   for k1 → ∞ the tf factor becomes linear in tf.
4. Plot (matplotlib or a table) the tf factor for k1 ∈ {0.5, 1.2, 2} and tf from 0 to 10.

**Hard questions**
- Why is the query deduplicated in `scores` (`set(query)`)? What would the alternative,
  query term frequency, do for a profile that repeats "python" five times?
- When can classic BM25's idf be negative, and why does that hurt? What does "+1" change?
- Why does BM25 usually beat raw TF-IDF cosine on short queries?
- How would you tune k1 and b without overfitting (separate tuning split; see topic 8)?

---

## 3. TF-IDF

**Explain**: w(t, d) = (1 + ln tf)·idf(t), idf(t) = ln((1 + N)/(1 + df)) + 1, vectors
L2-normalised, score = cosine. Sublinear tf (a word ten times is not ten times more
important); smoothed idf (no division by zero, no zero weight for a term in every
document); normalisation removes document length.

**Source files**: `matching/retrieval.py` (`TfidfIndex`), `matching/feedback.py` (uses
TF-IDF vectors for Rocchio), `matching/text.py` (tokenisation).

**Exercises**
1. *Without AI*: implement `TfidfIndex` from scratch, including the inverted index; compare
   scores with the repository's to 1e-9.
2. Explain why the query vector ignores terms absent from the corpus (`query_vector`).
   Write a test proving it changes nothing to the ranking.
3. Change the tokeniser to add stemming (strip a trailing "s", "ing"). Measure the effect
   on the public benchmark (`hunter-ai bench-run --split tune`), never on `test`.

**Hard questions**
- TF-IDF cosine vs BM25: which one normalises length, and how differently?
- Why does `hybrid` min-max rescale both score lists before mixing them? What happens to
  the fusion when one list has a single huge outlier?
- What are the failure modes of a bag-of-words model on "no Python required"?

---

## 4. Embeddings and cosine similarity

**Explain**: a sentence encoder maps text to a vector (384 dimensions here); cosine
similarity = a·b / (‖a‖‖b‖), a dot product once vectors are L2-normalised
(`semantic.normalize`). Postings longer than the model's window are split into chunks and
the posting's score is the max over chunks (`semantic_scores`). Embeddings are optional,
fused with lexical relevance by RRF (`services.hybrid_relevance`).

**Facts from this project**: on the private silver labels, embeddings did not beat BM25
significantly; ONNX Runtime gave the same ranking as PyTorch with about half the memory
(see `docs/EVALUATION.md`). Vectors are stored in PostgreSQL (`pgvector`) but similarity
is computed in Python over the candidate set: no approximate index is used (topic 11).

**Source files**: `matching/semantic.py`, `services.py` (`hybrid_relevance`),
`evaluation/public_bench.py` (`PooledVectors`: max / mean / first chunk pooling).

**Exercises**
1. Prove that for unit vectors, ranking by cosine, by dot product and by Euclidean
   distance give the same order (‖a − b‖² = 2 − 2·a·b).
2. *Without AI*: write `chunks` and max-pooled `semantic_scores` from scratch with a fake
   embedder (bag-of-letters vectors) and test them.
3. Run the pooling study on the tune split: `uv sync --extra semantic`, then
   `hunter-ai bench-run --split tune --embedding-model <model>`. Explain why max pooling
   favours long postings and mean pooling dilutes them.

**Hard questions**
- Why can't you compare cosine scores across two different models?
- Why fuse by rank (RRF) instead of adding a cosine to a BM25 score?
- What does the "query:" / "passage:" prefix of E5 models do, and what goes wrong if you
  forget it?
- How would you detect that an embedding model is worse for French postings than English?

---

## 5. Ranking metrics

**Explain**: P@k, R@k, MRR, NDCG@k with graded gains (DCG = Σ (2^g − 1)/log2(i + 1)), ROC
AUC as the probability that a random relevant item is ranked above a random irrelevant one
(Mann–Whitney U), and how ties count (one half). Which metric answers which question:
"is the first screen good?" (P@10, NDCG@10) vs "is the whole order good?" (AUC).

**Source files**: `evaluation/stats.py`, `tests/test_evaluation.py`.

**Exercises**
1. By hand: gains in ranked order `[2, 0, 1, 2, 0]`. Compute P@3, R@3, MRR, NDCG@3, AUC.
   Check with the functions.
2. *Without AI*: implement `auc` in O(n log n) from scores and labels, with ties counted as
   one half. Test it against a brute-force O(n²) pair count on random data.
3. Construct two rankings where NDCG@10 prefers A and AUC prefers B. Explain which one a
   job-search user cares about.

**Hard questions**
- Why is NDCG normalised by the ideal DCG, and what happens when there is no relevant item?
- R@20 on the public benchmark is tiny (about 0.01 to 0.07). Is the engine bad? (No:
  hundreds of relevant postings per persona, only 20 slots; the maximum possible R@20 is
  20 / number relevant.)
- How do tied scores bias a metric if ties are broken by input order? (This project had
  that bug twice: see `CHANGELOG.md`.)

---

## 6. Statistical confidence intervals

**Explain**: a point estimate from ~500 judged postings is noisy. A 95% interval is a
procedure that covers the true value in 95% of repeated samples. Here the unit of
resampling is the posting (persona fixed), so the interval answers "how much would this
change with another sample of postings of the same kind", not "with other users".

**Source files**: `evaluation/stats.py` (`bootstrap`, `paired_bootstrap`, `evaluate`),
`docs/EVALUATION.md`.

**Exercises**
1. Compute a normal-approximation interval for a proportion (P@10 = 0.7 with n = 10) and
   compare with the bootstrap interval. Why is the normal one wrong here?
2. *Without AI*: write a function returning a 95% Wilson interval for a proportion and test
   it against known values.
3. In `docs/EVALUATION.md`, find a comparison whose interval includes zero and write two
   sentences a non-statistician would understand.

**Hard questions**
- "The difference is not significant" vs "there is no difference": what is the difference?
- Why compute intervals per persona instead of pooling all personas' postings?
- With 5 personas and 5 metrics and 4 methods, how many comparisons are you making, and
  what does that do to the chance of one "significant" result by luck?

---

## 7. Bootstrap methodology

**Explain**: draw n postings with replacement from the n judged ones, recompute the metric,
repeat 1000 times, take the 2.5th and 97.5th percentiles (percentile bootstrap). The
*paired* bootstrap uses the same draw for both methods and looks at the difference, which
cancels the shared difficulty of the sample. The reported "P(not better)" is the share of
draws where A − B ≤ 0.

**A real bug to study**: in each draw, tied scores used to be ordered by their random
position in the draw. On the full set the same ties were ordered by original index, so
the interval and the point estimate measured slightly different things. In an earlier run,
skill overlap (integer scores, many ties) got a P@10 of 1.000 with an interval
[0.40, 0.90], which cannot be right. Fixed by
breaking ties by original index in every draw (`stats.ranked`, `keys`), with regression
tests (`test_bootstrap_breaks_ties_like_the_full_set`).

**Exercises**
1. *Without AI*: implement the percentile bootstrap and the paired bootstrap from scratch
   for NDCG@10. Same seed → same draws for both methods.
2. Reproduce the tie bug: revert `keys` in `stats.ranked` (`git stash` the fix in a branch),
   run the regression test, watch it fail, explain why in your own words.
3. Compare 200, 1000 and 5000 resamples on one persona: how much do the bounds move?

**Hard questions**
- When does the percentile bootstrap fail? (Small n, metrics at a boundary such as 1.0,
  heavy ties, statistics that are not smooth like the max.)
- Why is the "p-value" here one-sided, and is it a p-value in the frequentist sense?
- Postings from the same company are correlated. What does that do to the interval, and
  how would a cluster bootstrap fix it?

---

## 8. Data leakage

**Explain**: any information from the evaluation data that reaches the method or its
tuning inflates results. Guards in the public benchmark (`evaluation/public_bench.py`):
- labels come from the title (job family by regex) and **the title is masked** before
  ranking (`mask_title`), otherwise the method would read the label;
- a fixed **tune / test split** by `sha256(id) % 5`: parameters are chosen on `tune`, the
  reported numbers come from `test`;
- **synthetic personas** written before looking at results; private data never enters the
  public repository;
- the private silver labels were produced by the private pipeline, which shares
  vocabulary with the engine: that is a known optimism bias, stated in `docs/EVALUATION.md`.

**Exercises**
1. Remove `mask_title` and re-run on the tune split. How much do the metrics jump? Explain
   why this number would be a lie.
2. *Without AI*: write `split_of(job_id)` so that the split is stable across runs and
   machines, about 20% test, and independent of the order of the corpus. Test those three
   properties.
3. List every way the private evaluation could leak (labels from a related model, tuning
   on the same postings, the same person writing the profile and judging).

**Hard questions**
- Why hash the id instead of `random.random() < 0.2`?
- You tuned k1 on the test split by mistake. What can you still claim?
- Machine proxy labels agree with the method's own features. Why is a high score on them
  weak evidence, and what is the fix? (Human labels, on postings sampled independently.)

---

## 9. Asynchronous programming

**Explain**: ingestion is I/O-bound (hundreds of HTTP requests, mostly waiting), so one
thread with `asyncio` runs them concurrently: `asyncio.gather` over sources
(`ingestion/run.py`), an `asyncio.Semaphore` per host to cap concurrency, and a per-host
start-time reservation (`Fetcher._reserve`) to space requests. Retries with exponential
backoff and `Retry-After` (`ingestion/http.py`). The API is sync: SQLAlchemy sync sessions,
FastAPI runs `def` routes in a thread pool, so a slow request does not block the event
loop. CPU-bound work (PDF parsing, ranking) stays out of `async def`.

**Exercises**
1. Explain what happens if `upload_resume` were `async def` and called the PDF parser
   directly. Then measure it: two concurrent uploads, timing with and without.
2. *Without AI*: write a `Fetcher` with a per-host semaphore, retries on 429/5xx with
   exponential backoff, and `Retry-After` support. Test it with a fake transport
   (`httpx.MockTransport`) and a fake `sleep` that records delays (see `tests/test_ingestion.py`).
3. Why does `_reserve` book a start slot instead of sleeping after each request? Write the
   test that proves two requests to the same host start at least `min_interval_s` apart.

**Hard questions**
- `asyncio.gather` with 120 sources: what limits real concurrency here?
- Difference between concurrency and parallelism; where does the GIL matter in this code?
- What happens to the other sources when one raises an unexpected exception inside
  `gather`? How does `one()` prevent that?

---

## 10. Database indexing

**Explain**: indexes in `db/models.py` and why each exists: `users.email` unique (sign-in
lookup), `jobs.canonical_key` unique (deduplication), `job_sources.external_id` unique
(upsert), `sources (kind, slug)` unique, `ix_jobs_active (expired_at, last_seen)` for the
"active jobs, most recent first" query, foreign-key indexes on `user_id` for per-user reads.

**Exercises**
1. In PostgreSQL (`docker compose exec db psql -U hunter`), run
   `EXPLAIN ANALYZE` on the recommendation candidate query
   (`SELECT … FROM jobs WHERE expired_at IS NULL ORDER BY last_seen DESC LIMIT 3000`).
   Drop `ix_jobs_active` in a scratch database, re-run, compare.
2. `ingestion/run.upsert` runs one `SELECT` per posting (N+1 pattern). *Without AI*:
   rewrite it to load all existing `external_id`s of a source in one query, keep the tests
   green, and measure the speed-up on the registry ingestion.
3. Write the Alembic migration for a new index you justify (for example on
   `applications (user_id, updated_at)`), and test upgrade and downgrade.

**Hard questions**
- Why is the column order `(expired_at, last_seen)` and not the reverse?
- When does PostgreSQL ignore an index? (Low selectivity, small tables, functions on the
  column, type mismatch.)
- A unique index vs a unique constraint: any difference in PostgreSQL?
- Why does SQLite need `PRAGMA foreign_keys=ON` (`db/session.py`)?

---

## 11. PostgreSQL and pgvector

**Explain**: `jobs.embedding` is a `vector(384)` column on PostgreSQL and JSON on SQLite
(`db/models.py`, a custom type). pgvector provides the type, distance operators
(`<=>` cosine distance, `<->` L2, `<#>` negative inner product) and approximate indexes
(HNSW, IVFFlat). **This project does not use pgvector for search yet**: it loads the
candidate vectors and computes dot products in Python, which is fine for ≤ 3000 postings.

**Exercises**
1. In psql, after `hunter-ai embed`, run
   `SELECT id, 1 - (embedding <=> '[…]') FROM jobs ORDER BY embedding <=> '[…]' LIMIT 10`
   with a query vector printed from Python. Check that the order matches `semantic.dot`.
2. *Without AI*: move semantic candidate scoring into SQL (`ORDER BY embedding <=> :q`),
   keeping a Python fallback for SQLite. Add a PostgreSQL-only test (see how
   `tests/conftest.py` selects the database).
3. Create an HNSW index (`CREATE INDEX … USING hnsw (embedding vector_cosine_ops)`), and
   measure recall@10 of the approximate search against exact search on the same queries.

**Hard questions**
- HNSW vs IVFFlat: build time, memory, recall, and when the index is not used.
- Why must the query and stored vectors come from the same model and normalisation?
- What happens to stored vectors when a posting's text changes? (`content_hash` resets
  `embedding` in `upsert`.)

---

## 12. Deduplication algorithms

**Explain**: the same internship appears on several boards. Identity =
`canonical_key = sha256(company_key | normalised title | normalised location)`
(`ingestion/normalize.py`). `company_key` strips accents, case, punctuation and legal
suffixes ("Acme Technologies Inc." → "acme"). Each source link keeps its own
`external_id`; the first source with a description stays primary.
`content_hash` detects text changes. Expiry: a posting missing from a successful,
listing is expired (`expire_missing`); a single empty listing is treated as a vendor outage, and
only a second empty listing in a row expires the source's postings.

**Exercises**
1. Find three pairs of postings in your database that are the same job but have different
   keys (for example "Paris" vs "Paris, France"). Propose a fix and its false-positive risk.
2. *Without AI*: implement near-duplicate detection with word shingles and Jaccard
   similarity, then with MinHash (k hash functions), and compare speed and agreement on
   the corpus in `.bench/corpus.jsonl`.
3. *Without AI*: write the empty-listing guard and its two tests: one empty listing
   expires nothing, a second one in a row expires everything from that source.

**Hard questions**
- Exact keys vs fuzzy matching: what is the cost of a false merge vs a missed merge for a
  user?
- How does MinHash estimate Jaccard similarity, and what is LSH banding for?
- Why hash the key (64 hex characters) instead of storing the concatenated string?

---

## 13. Authentication and security

**Explain**: Argon2id password hashes (memory-hard), session tokens of 32 random bytes in
an HttpOnly, SameSite=Lax, Secure cookie, only the SHA-256 stored; CSRF token in a header
compared in constant time; same response for unknown e-mail and wrong password (dummy
hash); rate limits; per-user filtering of every query (no IDOR); upload limits against
decompression bombs; strict CSP. Read `docs/SECURITY_MODEL.md` including its known
limitations.

**Source files**: `core/security.py`, `api/deps.py`, `api/routes.py`,
`resume/parse.py` (`PDF_LIMITS`), `tests/test_api.py`, `tests/test_resume_safety.py`.

**Exercises**
1. *Without AI*: implement session creation and verification (`new_token`, `token_hash`,
   lookup, expiry) and the CSRF check, and make `tests/test_api.py` pass.
2. Write an attack script against your local stack that tries to read another user's
   application by id. It must get 404. Then remove the `user_id` filter in
   `_own_application` and watch the test fail.
3. Explain the `X-Forwarded-For` problem in `docs/SECURITY_MODEL.md` and reproduce the
   spoof on a local uvicorn started with `--forwarded-allow-ips '*'`.

**Hard questions**
- Why store a hash of the session token but not of the CSRF token?
- Why is `SameSite=Lax` not enough on its own?
- Why does sign-in take the same time for unknown e-mails, and why does sign-up still
  reveal them (409)? Would you change that?
- Bcrypt vs Argon2id; what does "memory-hard" buy?

---

## 14. API design

**Explain**: resource-oriented REST under `/api`, JSON in and out, Pydantic schemas for
validation (`api/schemas.py`), status codes (201 create, 204 no content, 401 vs 403 vs
404, 409 conflict, 413, 422, 429), the same 404 for "not yours" and "missing", idempotent
`PUT` for profile and feedback, `PATCH` for partial application updates with an event log.
See `docs/API.md`.

**Exercises**
1. *Without AI*: add pagination with a stable cursor to `GET /applications`
   (`?after=<id>&limit=`) and justify cursor vs offset.
2. Add an `ETag` to `GET /profile` and `If-Match` on `PUT /profile` to prevent lost updates
   between two tabs. Test the 412 case.
3. Write the OpenAPI-based contract check: generate the schema from `app.openapi()` and
   compare it to a committed snapshot in a test.

**Hard questions**
- Why is feedback a `PUT /jobs/{id}/feedback` and not a `POST /feedback`?
- 401 vs 403: which one for a missing CSRF token, and why?
- How do you version this API without breaking the web app?

---

## 15. Cloud deployment

**Explain**: `docs/DEPLOYMENT.md`. Neon (PostgreSQL + pgvector, scale to zero), Render
(container from `backend/Dockerfile`, `PORT`, health check, sleeps when idle), Vercel
(Next.js, `API_URL` at build time), GitHub Actions cron for ingestion with a secret.
Production guards in `core/settings.py` (`check_production`). Costs $0 within free limits.

**Exercises**
1. Deploy it yourself following `docs/DEPLOYMENT.md`; write down every step that differed.
2. *Without AI*: write a multi-stage Dockerfile for the API that runs as a non-root user,
   and explain each layer's caching.
3. Measure the cold start of the deployed API (first request after 20 min idle) and the
   warm latency of `/api/recommendations`. Put the numbers in `PROJECT_STATUS.md`.

**Hard questions**
- Why run migrations at container start, and what goes wrong with two replicas?
- Where do secrets live, and how do you rotate the database password with no downtime?
- Why is Render's free PostgreSQL a bad choice for this project (expires after 30 days)?

---

## 16. Performance optimisation

**Explain the measured case** (`CHANGELOG.md`, commit "Recommendations 18x faster"): on
448 postings a recommendation request took 7.3 s. Profiling showed the time went into
re-analysing posting text on every request (tokenising, skill extraction, eligibility
regexes) although none of that depends on the user. Fix: split text analysis
(cached with `functools.lru_cache`, keyed by the posting text) from user-dependent
verdicts (`matching/constraints.py`, `matching/skills.py`, `recommend._job_tokens`),
warm the caches at start-up in a background thread (`api/app.py`). Result: 0.4 s warm.
Equivalence checked on 300 postings × 216 profiles with 0 differences.

**Exercises**
1. *Without AI*: profile `recommend` on the benchmark corpus with `cProfile` and
   `snakeviz` (or `pstats` sorted by cumulative time); write down the top five functions.
2. The caches are bounded (`TEXT_CACHE = 8192`). What happens with 20,000 postings? Measure
   memory with `tracemalloc` and propose a bound based on numbers.
3. BM25 and TF-IDF indexes are rebuilt per request. *Without AI*: cache the index per
   corpus version (invalidated when ingestion changes postings), keep results identical,
   and measure the gain.

**Hard questions**
- Why cache by text and not by posting id?
- `lru_cache` on a function returning a mutable list: what is the risk, and why is it
  acceptable in `_job_tokens`?
- When is the warm-up thread a bad idea (memory on a 512 MB instance, multiple workers)?

---

## Self-assessment

You are ready when you can, without notes:
- derive BM25's idf from the RSJ weight and explain k1 and b with a drawing;
- implement BM25, TF-IDF, NDCG@k, AUC with ties and the paired bootstrap from scratch in
  under an hour, with tests;
- explain every number in `docs/EVALUATION.md`, including what it does *not* show;
- walk through a request from the browser to the database and back, naming the security
  control at each step.
