# Benchmarks at a glance

Summary for presentations. Methods, intervals and limits are in
[docs/EVALUATION.md](../EVALUATION.md); every figure below comes from there or from
[PROJECT_STATUS.md](../../PROJECT_STATUS.md).

## Ranking quality (machine labels)

| | Private silver labels (570 postings, 1 real profile) | Public proxy labels (6,445 postings, 5 personas) |
|---|---|---|
| BM25 NDCG@10 | 0.761 | 0.816 |
| Full engine NDCG@10 | 0.701 | 0.865 |
| Best embedding alone, NDCG@10 | 0.687 (MiniLM) | 0.631 (MiniLM, max pooling) |
| BM25 + embedding (RRF), NDCG@10 | 0.795 (E5-small) | 0.823 (MiniLM) |
| Any method significantly better than BM25 on NDCG@10? | no | no on average; RRF significantly worse for one persona |
| Full engine AUC vs BM25 | 0.717 vs 0.681 | 0.793 vs 0.830 |

Takeaway: BM25 is a strong baseline; embeddings did not earn their cost on either label
set; the full engine's components help the top of the ranking on the public set and the
whole ordering on the private set, without significance. Human labels are needed to go
further.

## Cost

| Measurement | Value |
|---|---|
| Recommendations, 448 postings, warm | 0.4 s (7.3 s before caching) |
| Lexical indexing | 130 to 157 postings/s, one thread |
| MiniLM ONNX vs PyTorch | same metrics; 576 vs 1,208 MB added at load; 2.5 vs 37.2 s load |
| Embedding throughput (ONNX, CPU) | 3.8 to 4.6 postings/s, chunked |
| Cross-encoder rerank of 50 postings | about 10 s per query |
| API memory after start | 86 MiB |
| Registry ingestion | 122 sources in 38 s, 181 requests |
