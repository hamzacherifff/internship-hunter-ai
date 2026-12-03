# Engineering challenges

Problems met while building and validating the project, how each was found, and what
changed. Each one has a regression test unless stated otherwise.

## 1. Ties decided by database row order (ranking)

**Symptom.** The whole test suite passed on SQLite; one fusion test failed on PostgreSQL.
**Cause.** Reciprocal rank fusion gives each document 1/(k + rank) per signal. Tied scores
received different ranks depending on their position in the input, and PostgreSQL returns
rows in a different order than SQLite. In RRF that arbitrary rank can outweigh the other
signal entirely.
**Fix.** Competition ranking ("1224"): equal scores share the best rank of their group
(`matching/retrieval.py: ranks`). **Lesson.** Run the tests on the production database,
not only on the convenient one; CI now does both.

## 2. Ties again, in the statistics

**Symptom.** In the first public benchmark, a method's P@10 was 1.000 with a 95% interval
of [0.40, 0.90]: the point estimate lay outside its own interval.
**Cause, in two layers.** (1) Rankings broke ties by order of the corpus file, so results
depended on how the file was written. (2) Inside each bootstrap draw, ties were broken by
the draw's random order, while on the full set they were broken by index: the interval
and the point estimate did not measure the same thing. In addition, AUC counted a tied
(relevant, irrelevant) pair as fully right or fully wrong depending on order, instead of
one half.
**Fix.** Seeded shuffle of the corpus after sorting by id; ties broken by original index
in every draw; tie-aware AUC (`evaluation/stats.py`). Both regression tests fail on the
old code. **Lesson.** A result that is impossible on its face (an estimate outside its
interval) is a bug report; discard the numbers and find it.

## 3. A 50 KB PDF that takes a minute and 640 MiB

**Found by** writing an adversarial test for the résumé upload: a small PDF whose stream
inflates to 50 MB. With the PDF library's defaults it took 55 s and 640 MiB to parse: a
handful of uploads could exhaust a 512 MB instance.
**Fix.** Explicit decompression and parsing budgets (`resume/parse.py: PDF_LIMITS`), size
cap before parsing, page and character caps, parsing outside the event loop. Measured
after: refused in 0.1 s with 5 MiB. **Lesson.** Upload limits on the request size are not
limits on the work the server does with it.

## 4. Client addresses behind a proxy (and a wrong first fix)

**Symptom.** During end-to-end testing, sign-ups started failing with 429 for everyone.
**Cause.** The web server proxies `/api/*`, so the API sees one address for all visitors;
the per-address sign-up limit was in effect site-wide.
**First fix, wrong.** Trust `X-Forwarded-For` from the web container. Testing showed the
Next.js proxy forwards the client's header unchanged without adding the real address, so
a client could send `X-Forwarded-For: 9.9.9.9` and pick its own address. Reverted.
**Final state.** Forwarded headers are trusted only from configured proxies (default
loopback); sign-in limits are keyed by address *and* e-mail, so they still protect each
account; the sign-up limit is configurable and its site-wide nature is documented as a
known limitation (`docs/SECURITY_MODEL.md`). **Lesson.** Test a security fix with the
attack, not only with the normal case.

## 5. Recommendations taking 7 seconds

**Measured** on 448 postings: 7.3 s per request. **Profiling** showed the time in
re-analysing each posting's text (tokenising, skill extraction, the eligibility
regular expressions) on every request, although none of that depends on the user.
**Fix.** Split each check into a cached text analysis (keyed by posting text) and a cheap
user-dependent verdict; warm the caches in a background thread at start-up. 0.4 s warm,
an 18-fold speed-up. **Verified** by comparing old and new code on 300 postings × 216
profiles: 0 differences. **Lesson.** Profile first; the fix was a refactoring of
boundaries, not a faster algorithm.

## 6. A Unicode line separator in a job posting

**Symptom.** The benchmark crashed reading its own corpus file.
**Cause.** A posting contained U+2028 (LINE SEPARATOR). Python's `str.splitlines()` splits
on it, so one JSON line became two invalid halves. **Fix.** Split JSON Lines on `"\n"`
only. **Lesson.** External text contains everything; JSON Lines is defined on `\n`.

## 7. Being polite to job boards

Fetching 120 boards in parallel is easy; doing it without being rate-limited is the
work. The client limits concurrency per host, books start slots so that requests to one
host are spaced, honours `Retry-After`, retries only on 429 and 5xx with exponential
backoff, and backs off failing sources for up to 24 hours (`ingestion/http.py`,
`ingestion/run.py: is_due`). One vendor (Workable) still answered 429 from this machine's
address after repeated discovery runs: it is documented, not worked around.

## 8. Smaller ones

- Companies imported without industries were stored as JSON `null` and broke a page.
- PhD-only postings were not flagged for master's students.
- `javascript:` URLs from vendors could have been stored as posting links; only http(s)
  is kept now.
- A pgvector column rejected the 2-dimensional vectors used in unit tests: tests now use
  the real dimension.
