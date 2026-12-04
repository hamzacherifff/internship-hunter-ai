# Evaluation

How the ranking engine was evaluated, what the numbers mean, and what they do not show.
Three sources of judgments exist, and they are never mixed:

| | Private silver labels | Public proxy benchmark | Human labels |
|---|---|---|---|
| Postings | 570 from one person's real search | 6,445 public postings (test split) | not collected yet |
| Labels by | a production pipeline (LLM score + rules) | fixed rules on the job title | people |
| Queries | one real profile | five synthetic personas | — |
| Reproducible by anyone | no (private data) | yes | — |
| Measures | agreement with the pipeline | retrieval of the right *kind* of job | relevance |

**Neither set of machine labels is ground truth.** They are the best available evidence
today; human labels are the missing piece (see the end of this page).

## Metrics and statistics

- P@10, R@20, MRR and ROC AUC count a posting as relevant when its gain is 2; NDCG@10 uses
  graded gains (2, 1, 0). AUC counts a tied (relevant, irrelevant) pair as one half.
- 95% intervals: percentile bootstrap over postings, 1,000 draws. Comparisons with BM25
  use a paired bootstrap (same draws for both methods); "P(not better)" is the share of
  draws where the method does not beat BM25.
- Ties in scores are broken by a fixed order (seeded shuffle after sorting by id), the
  same in every draw.
- Code: `backend/src/hunter_ai/evaluation/stats.py`, tested against hand-computed values
  in `backend/tests/test_evaluation.py`.

## 1. Private silver labels (2026-12-03)

570 postings from one person's internship search (138 relevant, 432 not), labelled by
the private pipeline that preceded this project (an LLM score ≥ 60 and no exclusion
rule). The data stays private; only aggregate results are reported. Run on the private
repository's evaluation code.

| Method | NDCG@10 | AUC |
|---|---|---|
| skill overlap (baseline) | 0.572 [0.17, 0.85] | 0.640 [0.60, 0.70] |
| TF-IDF cosine | 0.726 [0.35, 1.00] | 0.690 [0.64, 0.74] |
| BM25 | 0.761 [0.48, 1.00] | 0.681 [0.63, 0.73] |
| full engine (lexical) | 0.701 [0.38, 0.94] | 0.717 [0.67, 0.76] |
| MiniLM-L12 multilingual, PyTorch | 0.687 [0.29, 0.93] | 0.677 [0.63, 0.72] |
| MiniLM-L12 multilingual, ONNX | 0.687 [0.29, 0.93] | 0.677 [0.63, 0.72] |
| multilingual-E5-small | 0.606 [0.28, 0.93] | 0.695 [0.64, 0.74] |
| RRF(BM25, E5-small) | 0.795 [0.44, 1.00] | 0.700 [0.65, 0.75] |
| cross-encoder rerank of BM25 top 50 | 0.364 [0.07, 0.76] | 0.680 [0.63, 0.73] |

- **No method beat BM25 significantly on NDCG@10.** The best, RRF(BM25, E5-small), was
  +0.035 [−0.26, +0.26], P(not better) 0.52.
- The full lexical engine had the highest AUC of the non-circular methods (+0.036 over
  BM25 [−0.01, +0.07], P(not better) 0.08: suggestive, not significant).
- The cross-encoder made the top of the ranking worse and cost about 10 s per query on
  CPU.
- **ONNX vs PyTorch** (MiniLM-L12): identical metrics; resident memory added at load
  576 MB vs 1,208 MB; load time 2.5 s vs 37.2 s; encoding 235 vs 222 ms per posting.
- **Ablation** (AUC of the full engine without one component): without relevance 0.585,
  without skills 0.721, without domain 0.706, without eligibility 0.734, without the
  issue cap 0.694. Relevance carries most of the signal; eligibility *lowers* agreement
  with these labels, which is expected because the pipeline that produced them applied
  its own, different eligibility rules.
- Lexical engine cost: 131 postings/s on one thread, 29.3 MB peak Python allocations.

**Limitations specific to these labels.** One user, so one query: the intervals reflect
the sample of postings, not variation between users. The labels come from a pipeline
that shares vocabulary with lexical methods, which favours them. The evaluation code used
then broke ties by input order inside bootstrap draws and counted tied AUC pairs as 0 or
1 (fixed since in this repository, see `CHANGELOG.md`). Methods with continuous scores
(BM25, TF-IDF, embeddings, the full engine) are barely affected; skill overlap and the
single-component ablation rows ("skills only", "domain only", "eligibility only"), which
have many ties, should be read with that caveat. They have not been re-run.

## 2. Public proxy benchmark (2026-12-03)

Reproducible by anyone with `hunter-ai bench-fetch` then `hunter-ai bench-run`
(`backend/src/hunter_ai/evaluation/public_bench.py`). Full tables:
[benchmarks/PUBLIC_RESULTS.md](benchmarks/PUBLIC_RESULTS.md).

**Corpus.** Up to 150 open jobs per board from the public job-board APIs in
`sources/registry.yaml`, fetched on 2026-12-03 (SmartRecruiters boards are not
included). The ids and content hashes are in `benchmarks/manifest.jsonl`;
the text itself is not redistributed.

**Labels.** Each job's title is mapped by fixed regular expressions to a family (ML,
data, software, quant, product, other). A persona's target family has gain 2, related
families gain 1, the rest 0. **The title is masked before ranking** (removed from the
fields and from the description), so no method reads the label. Consequence: the
engine's title-domain component is inactive in this benchmark.

**Queries.** Five synthetic personas (`benchmarks/personas.yaml`) with neutral
constraints, written before any result was seen.

**Split.** `tune` (sha256 of the id mod 5 = 0) for choosing anything, `test` for
reporting. All numbers below are on `test`: 6,445 postings.

Macro-average over the five personas:

| Method | P@10 | NDCG@10 | MRR | AUC |
|---|---|---|---|---|
| TF-IDF | 0.740 | 0.783 | 0.900 | 0.842 |
| BM25 | 0.740 | 0.816 | 0.900 | 0.830 |
| skill overlap | 0.400 | 0.485 | 0.622 | 0.708 |
| lexical (BM25 + TF-IDF) | 0.800 | 0.817 | 0.900 | 0.836 |
| full engine | 0.840 | 0.865 | 0.900 | 0.793 |

Reading:

- **Top of the ranking**: the full engine has the highest P@10 and NDCG@10 on average,
  but no per-persona difference with BM25 is significant at 95% (largest: quant persona,
  +0.133 [+0.00, +0.27], P(not better) 0.19).
- **Whole ranking**: the full engine has a lower AUC than BM25 for four of the five
  personas (for example 0.826 vs 0.889 for the ML persona; the exception is the data
  persona, 0.779 vs 0.775). Its skill and eligibility
  components reorder the long tail in ways these labels do not reward. Whether that is
  wrong for a real user cannot be decided with title-based labels.
- **Skill overlap alone** is weak and unstable (NDCG@10 from 0.000 to 1.000 depending on
  the persona): counting skills is not a relevance signal by itself.
- R@20 is small by construction (hundreds of relevant postings per persona, 20 slots).
- Cost: lexical indexing 157 postings/s; scoring the whole split for one persona,
  index construction included and caches cold, takes 7 to 37 s depending on the method
  (single thread). This is a benchmark cost, not the application's request latency,
  which caches the text analysis (0.4 s on 448 postings).

**Limitations.** Title families are a coarse proxy (a "Software Engineer, ML Platform"
counts as software). Five personas are five queries. Postings of one company are
correlated; the bootstrap treats them as independent, so intervals are somewhat too
narrow.

### Embedding pooling study

A posting longer than the model's window is split into chunks of 120 words (at most 8).
How to turn chunk vectors into one posting score: **max** (best chunk), **mean** (average
of chunk vectors), or **first** (first chunk only). Model: multilingual MiniLM-L12
(ONNX, quantized, through fastembed).

**Step 1, tune split only** (1,629 postings, 2026-12-04;
[benchmarks/TUNE_EMBEDDINGS.md](benchmarks/TUNE_EMBEDDINGS.md)):

| Method | NDCG@10 | AUC |
|---|---|---|
| BM25 | 0.744 | 0.832 |
| embedding, max pooling | 0.500 | 0.785 |
| embedding, mean pooling | 0.458 | 0.757 |
| embedding, first chunk | 0.424 | 0.577 |
| RRF(BM25, embedding max) | 0.746 | 0.844 |
| RRF(BM25, embedding mean) | 0.616 | 0.841 |

Decision taken on these numbers, before the test split was run: **max pooling** (also
the application's choice). Embeddings alone are clearly worse than BM25 on these labels;
fused with BM25 by RRF they are about level on NDCG@10 and slightly higher on AUC.
Embedding cost: 3.8 postings/s on CPU (11,096 chunks in 426 s).

**Step 2, test split** (6,445 postings, run once after the decision;
[benchmarks/PUBLIC_RESULTS_EMBEDDINGS.md](benchmarks/PUBLIC_RESULTS_EMBEDDINGS.md)).
Macro-average over the five personas:

| Method | P@10 | NDCG@10 | AUC |
|---|---|---|---|
| BM25 | 0.740 | 0.816 | 0.830 |
| full engine (lexical) | 0.840 | 0.865 | 0.793 |
| embedding, max pooling | 0.540 | 0.631 | 0.785 |
| embedding, mean pooling | 0.520 | 0.586 | 0.758 |
| embedding, first chunk | 0.540 | 0.604 | 0.592 |
| RRF(BM25, embedding max) | 0.740 | 0.823 | 0.841 |
| full engine + RRF(lexical, embedding max) | 0.720 | 0.789 | 0.785 |

- Max pooling stays the best way to pool chunks, as on the tune split; using only the
  first chunk loses most of the ordering (AUC 0.592).
- **Embeddings alone are worse than BM25**, significantly so for the quant persona
  (NDCG@10 −0.205 [−0.49, −0.00]). Only the backend-software persona is better with
  embeddings (+0.117), and not significantly.
- **Fusion with BM25 does not help consistently**: +0.007 NDCG@10 on average, with
  per-persona differences from −0.199 (quant, significant: [−0.47, −0.05]) to +0.167
  (product, not significant). AUC rises slightly (0.841 vs 0.830).
- Adding the embedding to the full engine lowers its NDCG@10 (0.789 vs 0.865).
- Cost: 4.6 postings/s to embed on CPU (43,670 chunks in 1,386 s); about 1.9 GB resident
  memory during the run.
- The lexical rows are identical to the lexical-only run of 2026-12-03: the benchmark
  is deterministic.

**Conclusion, consistent with the private labels**: on this evidence the embedding
layer does not earn its cost, so it stays optional and off by default. These are
title-based labels; a semantic model may matter more on human judgments, which is
exactly what the human-labelled evaluation is for.

## 3. Human labels (not started)

What is needed to measure relevance rather than agreement: a person judges postings
for a profile they know, on a 3-level scale (relevant, partly, not), without seeing any
score. Plan: 200 postings sampled at random from the active set, independently of any
ranking; inter-annotator agreement on a subset if a second person is available. The
private repository has an annotation tool for this. **No human label has been collected,
and none will be generated.**
