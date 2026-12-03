# LinkedIn post (draft)

Not published. Replace the bracketed links before posting; post it only once the
repository is public. No user numbers are claimed because there are none yet.

---

I built an open-source internship search engine, and the most useful result was a
negative one.

Internship Hunter AI collects internships from 122 companies' official job-board APIs
in 10 countries and ranks them for each student, explaining every score: matched and
missing skills, and the exact sentence of a posting that rules you out ("final-year
students only", a start date that does not fit).

What I learnt building it:

1. BM25 is hard to beat. On my evaluation, sentence embeddings and a cross-encoder did
   not beat it significantly, and the cross-encoder cost about 10 s per query on CPU.
   So embeddings are an optional layer, and ONNX Runtime matched PyTorch's metrics
   with half the memory.
2. Confidence intervals catch bugs. A result whose estimate fell outside its own
   bootstrap interval led me to two tie-handling bugs in my evaluation code.
3. Profile before optimising: recommendations went from 7.3 s to 0.4 s by caching the
   text analysis that does not depend on the user, not by a cleverer algorithm.
4. Test security fixes with the attack: my first fix for client addresses behind a proxy
   let anyone choose their own address. I reverted it.

Labels are machine labels for now; human-labelled evaluation is the next step.

Code (Apache-2.0): [repository link]
Write-up: [case study link]

#opensource #informationretrieval #python #fastapi #machinelearning
