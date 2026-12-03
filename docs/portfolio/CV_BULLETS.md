# CV bullets

Every figure below is measured and documented in this repository; keep them exact. Pick
three or four, adapt the verb to the job.

## English

- Built **Internship Hunter AI**, an open-source internship search platform (FastAPI,
  PostgreSQL + pgvector, Next.js) that ranks postings from 122 official job-board APIs in
  10 countries with an explainable engine quoting the eligibility evidence.
- Implemented BM25, TF-IDF, reciprocal rank fusion and Rocchio feedback from scratch;
  benchmarked them against sentence embeddings (PyTorch and ONNX) and a cross-encoder
  with bootstrap confidence intervals and paired tests; kept the lexical engine after no
  method beat BM25 significantly.
- Cut recommendation latency 18-fold (7.3 s to 0.4 s on 448 postings) by separating
  cached, user-independent text analysis from per-user verdicts, verified identical on
  300 postings × 216 profiles.
- Found and fixed two tie-handling bugs in ranking and evaluation code (rank fusion
  depending on database row order; bootstrap intervals excluding their own estimate),
  each with a regression test that fails on the old code.
- Hardened the API: Argon2id, hashed session tokens, CSRF tokens, per-user isolation
  tests, and PDF parsing limits that refuse a decompression bomb in 0.1 s instead of 55 s
  and 640 MiB.

## Français

- Conception d'**Internship Hunter AI**, plateforme open source de recherche de stage
  (FastAPI, PostgreSQL + pgvector, Next.js) : 122 sources officielles d'offres dans 10
  pays, classement explicable qui cite la phrase de l'offre posant problème.
- Implémentation de BM25, TF-IDF, fusion RRF et retour de pertinence (Rocchio) ;
  comparaison avec des plongements (PyTorch, ONNX) et un cross-encoder, intervalles de
  confiance par bootstrap et tests appariés.
- Latence des recommandations divisée par 18 (7,3 s à 0,4 s sur 448 offres) par mise en
  cache de l'analyse de texte indépendante de l'utilisateur, résultats identiques vérifiés.
- Sécurité : Argon2id, jetons de session hachés, CSRF, tests d'isolation entre
  utilisateurs, limites d'analyse PDF (bombe de décompression refusée en 0,1 s au lieu de
  55 s et 640 Mio).
