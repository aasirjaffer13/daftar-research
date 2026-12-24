# Retrieval benchmark on BEIR SciFact (test split)

_Generated 2026-12-24T22:28:58+00:00 by `experiments/retrieval_benchmark.py`._

## Dataset

- Corpus: 5183 documents; queries evaluated: 300 (test split with qrels); qrels: 339.
- Source: https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip
- Archive SHA-256: `536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165`
- Candidate depth per system: 100; metric cut-offs K ∈ [1, 5, 10, 20, 50].

## Main results

| System | Kind | nDCG@1 | nDCG@5 | nDCG@10 | nDCG@20 | nDCG@50 | P@10 | Recall@10 | Recall@50 | MRR |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Hybrid RRF (BM25 + BGE-small) | hybrid | 0.577 | 0.679 | 0.702 | 0.716 | 0.728 | 0.094 | 0.832 | 0.944 | 0.672 |
| Dense — BGE-small-en-v1.5 | dense | 0.593 | 0.671 | 0.701 | 0.710 | 0.724 | 0.093 | 0.828 | 0.933 | 0.671 |
| Hybrid RRF + cross-encoder reranker | hybrid_rerank | 0.560 | 0.658 | 0.682 | 0.698 | 0.713 | 0.092 | 0.813 | 0.944 | 0.654 |
| BM25 (Okapi) | lexical | 0.543 | 0.642 | 0.665 | 0.678 | 0.688 | 0.087 | 0.782 | 0.875 | 0.638 |
| Dense — all-MiniLM-L6-v2 | dense | 0.503 | 0.629 | 0.645 | 0.660 | 0.671 | 0.088 | 0.783 | 0.892 | 0.611 |
| Dense — SciBERT (mean pooling) | dense | 0.073 | 0.109 | 0.130 | 0.148 | 0.169 | 0.024 | 0.207 | 0.382 | 0.125 |

## Latency and indexing cost (CPU)

| System | Dim | Corpus encode / index | Query mean | p50 | p95 |
| --- | --- | --- | --- | --- | --- |
| Hybrid RRF (BM25 + BGE-small) | — | — | 59.9 ms | 57.6 ms | 81.1 ms |
| Dense — BGE-small-en-v1.5 | 384 | 702.9 s | 52.2 ms | 51.2 ms | 64.1 ms |
| Hybrid RRF + cross-encoder reranker | — | — | 6867.6 ms | 5207.9 ms | 14815.9 ms |
| BM25 (Okapi) | — | 3.6 s | 7.8 ms | 6.4 ms | 17.0 ms |
| Dense — all-MiniLM-L6-v2 | 384 | 320.4 s | 31.0 ms | 28.6 ms | 45.1 ms |
| Dense — SciBERT (mean pooling) | 768 | 4749.1 s | 57.4 ms | 54.5 ms | 72.3 ms |

Hybrid RRF reuses the BM25 and BGE-small rankings, so its latency is the sum of their query latencies (not timed separately). Rerank latency covers scoring 50 candidates per query with the cross-encoder and excludes the hybrid retrieval step.

## Findings (computed from this run)

- Best nDCG@10 on the SciFact test split: Hybrid RRF (BM25 + BGE-small) (0.702).
- BM25 lexical baseline nDCG@10: 0.665 (P@10 0.087).
- Dense — BGE-small-en-v1.5 nDCG@10 0.701 (5.3% above BM25).
- Dense — all-MiniLM-L6-v2 nDCG@10 0.645 (3.0% below BM25).
- Dense — SciBERT (mean pooling) nDCG@10 0.130 (80.5% below BM25).
- Hybrid RRF (BM25 + BGE-small) nDCG@10 0.702 (5.5% above BM25).
- Hybrid RRF + cross-encoder reranker nDCG@10 0.682 (2.6% above BM25).
- RRF hybrid vs BGE-small dense alone on nDCG@10: 0.702 vs 0.701 (+0.1 points).
- Cross-encoder reranking changes nDCG@10 by -2.0 points (0.702 → 0.682) at the cost of reranking latency 6868 ms/query on CPU.
- SciBERT with untrained mean pooling scores 0.130 nDCG@10: a masked-LM encoder without retrieval fine-tuning or pooling adaptation is not a drop-in retriever.
- Per-query latency (CPU): BM25 (Okapi) 8 ms; Dense — all-MiniLM-L6-v2 31 ms; Dense — BGE-small-en-v1.5 52 ms; Dense — SciBERT (mean pooling) 57 ms; Hybrid RRF (BM25 + BGE-small) 60 ms. Rerank latency is reported separately because it is applied after hybrid retrieval.

## Protocol

- **BM25**: `app.retrieval.bm25.BM25Index`, Okapi with Lucene-style non-negative IDF, k1=1.5, b=0.75, app tokenizer (keeps hyphenated compounds and also emits their parts).
- **Dense**: bi-encoders encode `title + text` once (max sequence length 256 as configured) into L2-normalised vectors; queries are encoded per request (BGE uses its recommended query instruction). Retrieval is exact cosine similarity over a flat numpy matrix.
- **Hybrid**: Reciprocal Rank Fusion (k=60) of the BM25 and BGE-small top-100 rankings.
- **Rerank**: `cross-encoder/ms-marco-MiniLM-L-6-v2` reorders the top-50 hybrid candidates; documents beyond rank 50 keep their hybrid order.
- **Metrics**: binary/graded relevance from SciFact qrels, averaged over all evaluated queries. P@K = hits in top K / K; Recall@K = hits / relevant docs; MRR = reciprocal rank of first relevant; nDCG@K with gain 2^rel−1 (rel ∈ {0,1}) and log2 discount.
- **Latency**: wall-clock per query measured in-process on the same machine, excluding model loading and corpus encoding. Single-threaded query loop; CPU inference only (torch CPU build or no CUDA device).

## Environment

- Platform: Windows-11-10.0.26300-SP0; CPU threads: 12; RAM: 15.7 GB; GPU: {'name': None, 'vram_gb': 0.0, 'cuda': None, 'note': 'torch build has no usable CUDA device'}.
- Packages: torch 2.14.0, transformers 5.13.0, sentence-transformers 5.6.0, numpy 2.3.5, rank-bm25 0.2.2, PyMuPDF 1.28.2, scikit-learn 1.9.0, networkx 3.6.1.
- Python 3.13.7.

## Reproduce

```bash
python experiments/download_scifact.py
python experiments/retrieval_benchmark.py
```

## Limitations

- Single dataset (SciFact, scientific claim verification): absolute numbers do not transfer to other domains or larger corpora.
- Dense retrieval uses exact numpy search for transparency, not an ANN index; latency therefore grows linearly with corpus size and is not a production serving benchmark.
- Reranking is applied to a fixed top-50 pool from the hybrid ranking; recall beyond that pool is unchanged by the reranker.
- SciBERT is evaluated with raw mean pooling; fine-tuned scientific retrievers (e.g., SPECTER, SciNCL) would score higher and need separate downloads.
- CPU-only environment for this run; GPU latency would be lower for dense encoding and cross-encoder reranking.
