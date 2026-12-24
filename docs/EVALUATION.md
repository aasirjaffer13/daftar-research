# DAFTAR — Evaluation

> Every number in this document was produced on this machine by the scripts in
> `experiments/` and is stored verbatim in `experiments/results/`. Nothing here
> is copied from a paper or estimated. Raw artefacts, generated reports and the
> exact environment are committed alongside the code.

Last refreshed: 2026-12-25.

---

## 0. What is and is not measured

| Area | Status | How |
| --- | --- | --- |
| Retrieval quality | **Measured** | BEIR SciFact, 6 systems, P@K / Recall@K / MRR / nDCG@K |
| Retrieval latency | **Measured** | per-query wall clock on CPU |
| Embedding model comparison | **Measured** | same corpus, three encoders + BM25 baseline |
| Entity extraction | **Measured** | SciERC test set, mention-string P/R/F1 |
| Limitation detection | **Measured (in-sample)** | 71-sentence hand-labelled gold set |
| Comparison / gaps / graph / assistant | **Not benchmarked** | no public task with gold labels; behaviour is covered by tests and described honestly |
| Frontend performance | **Not measured** | no load or profiling run has been done |

This honesty is deliberate. A document that reports invented F1 scores for
"research gap discovery" would be worse than one that says the task has no gold
standard and explains what *is* verified instead.

---

## 1. Retrieval benchmark — BEIR SciFact

**Question:** which retrieval configuration should DAFTAR ship by default, and
what does each option actually buy?

### 1.1 Setup

- Dataset: **BEIR SciFact** test split, 5,183 corpus documents, 300 queries with
  qrels (339 graded judgements).
- Archive SHA-256: `536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165`
- Candidate depth per system: 100. K ∈ {1, 5, 10, 20, 50}.
- Metrics: binary/graded nDCG@K, P@K, Recall@K, MRR.
- Hardware: Windows 11, 12 CPU threads, 15.7 GB RAM, **no usable CUDA device**
  (`torch 2.14.0` CPU build). Every encoding and query is CPU-only.

### 1.2 Results

| System | nDCG@1 | nDCG@10 | nDCG@50 | P@10 | Recall@10 | Recall@50 | MRR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Hybrid RRF (BM25 + BGE-small) | 0.577 | **0.702** | **0.728** | **0.094** | **0.832** | **0.944** | **0.672** |
| Dense — BGE-small-en-v1.5 | **0.593** | 0.701 | 0.724 | 0.093 | 0.828 | 0.933 | 0.671 |
| Hybrid RRF + cross-encoder rerank | 0.560 | 0.682 | 0.713 | 0.092 | 0.813 | **0.944** | 0.654 |
| BM25 (Okapi) | 0.543 | 0.665 | 0.688 | 0.087 | 0.782 | 0.875 | 0.638 |
| Dense — all-MiniLM-L6-v2 | 0.503 | 0.645 | 0.671 | 0.088 | 0.783 | 0.892 | 0.611 |
| Dense — SciBERT (mean pooling) | 0.073 | 0.130 | 0.169 | 0.024 | 0.207 | 0.382 | 0.125 |

Six systems are reported because the fusion and reranking stages are separate
choices. Hybrid RRF leads on nDCG@10 by 0.0013 (0.702 vs 0.701) and on the
single-precision digit of every metric it wins, but this protocol computes no
per-query test, so the repo treats that difference as **undetermined rather than
a win**. Dense BGE-small stays the shipped default.

### 1.3 Latency and indexing cost (CPU)

| System | Dim | Corpus encode | Query mean | p50 | p95 |
| --- | --- | --- | --- | --- | --- |
| BM25 (Okapi) | — | 3.6 s | 7.8 ms | 6.4 ms | 17.0 ms |
| Dense — all-MiniLM-L6-v2 | 384 | 320.4 s | 31.0 ms | 28.6 ms | 45.1 ms |
| Dense — BGE-small-en-v1.5 | 384 | 702.9 s | 52.2 ms | 51.2 ms | 64.1 ms |
| Dense — SciBERT (mean pooling) | 768 | 4,749.1 s | 57.4 ms | 54.5 ms | 72.3 ms |
| Hybrid RRF (BM25 + BGE-small) | — | — | 59.9 ms | 57.6 ms | 81.1 ms |
| Hybrid RRF + rerank | — | — | 6,867.6 ms | 5,207.9 ms | 14,815.9 ms |

Hybrid reuses the BM25 and BGE-small rankings, so its latency is the sum of
those two query latencies (not timed separately). The rerank figure covers
scoring 50 candidates per query with `cross-encoder/ms-marco-MiniLM-L-6-v2` and
**excludes** the hybrid retrieval step that feeds it; end to end it therefore
costs about 6,928 ms, or 115× plain hybrid.

### 1.4 What the numbers mean

1. **Hybrid RRF and plain BGE-small are not distinguishable here.** RRF leads
   by 0.0013 nDCG@10 (0.702 vs 0.701) and by a single precision digit on every
   other metric, but no per-query test is computed, so the difference is
   undetermined rather than a win. BGE-small ships as the default because it
   reaches the same measured quality with one index instead of two. That is a
   simplicity argument, not a quality argument — worth stating plainly.
2. **BGE-small is clearly ahead of the lexical and smaller baselines.** 0.701
   nDCG@10 is 5.3% above BM25 (0.665) and 8.6% above MiniLM (0.645), at 52 ms
   per query and 703 s of one-off corpus encoding on CPU. This is the sample
   where the dense advantage is unambiguous.
3. **The cross-encoder reranker costs a great deal and loses quality here.** It
   ends at 0.682 nDCG@10 — 2.8% *below* the hybrid ranking it reorders — for
   roughly 115× the end-to-end query latency (6,928 ms vs 60 ms). On a small,
   dense-retrieval-friendly corpus the reranker has little to fix and its
   ordering hurts the top of the list. It is available and off by default; it
   would need evidence on a larger or noisier corpus to justify shipping on.
4. **Hybrid raises recall at depth.** Recall@50 goes from 0.933 (dense) to
   0.944 (hybrid), tied for best with the reranked variant. Fusing lexical and
   dense signals helps the tail even though the top of the ranking is a wash.
   For an assistant that needs to *find* the supporting passage, that tail is
   the part that matters.
5. **SciBERT is a bad retriever without retrieval training.** 0.130 nDCG@10 is
   80.5% below BM25. A masked-language-model encoder with raw mean pooling has
   never been trained to place queries and passages near each other. This is
   reported rather than hidden: the repo records the negative result so nobody
   repeats the experiment expecting it to work.
6. **MiniLM is the speed/quality fallback.** 3.0% below BM25 on nDCG@10, but it
   needs 54% less corpus encoding than BGE and answers queries in 31 ms against
   52 ms — about 40% faster. It is the right choice on very constrained
   machines.

### 1.5 Protocol details

- **BM25**: `app.retrieval.bm25.BM25Index`, Okapi with Lucene-style
  non-negative IDF, k1 = 1.5, b = 0.75, DAFTAR's tokenizer (keeps hyphenated
  compounds and also emits their parts).
- **Dense**: bi-encoders encode `title + text` once into L2-normalised vectors;
  queries are encoded per request. BGE receives its recommended query
  instruction prefix. Retrieval is exact cosine similarity over a flat numpy
  matrix — no ANN approximation.
- **Hybrid**: Reciprocal Rank Fusion (k = 60) of the BM25 and BGE-small top-100.
- **Rerank**: cross-encoder reorders the top-50 hybrid candidates; documents
  beyond rank 50 keep their hybrid order.
- **Latency**: wall clock per query, in-process, excluding model loading and
  corpus encoding; single-threaded query loop.

### 1.6 Threats to validity

- One dataset, one domain (scientific claim verification). Absolute numbers do
  not transfer to legal, biomedical or web corpora.
- Exact numpy search, not an ANN index: latency grows linearly with corpus size
  and is **not** a production serving benchmark.
- The reranker only sees the top-50 pool, so it cannot recover recall lost
  before rank 50.
- SciBERT is evaluated with raw mean pooling; a fine-tuned scientific retriever
  (SPECTER, SciNCL) would score far higher and needs a separate download.
- CPU only. GPU latency would be substantially lower for dense encoding and the
  cross-encoder.

**Reproduce:**

```bash
python experiments/download_scifact.py
python experiments/retrieval_benchmark.py
# SciBERT encoding costs ~66 min on CPU; re-runs can reuse cached rankings:
python experiments/retrieval_benchmark.py --reuse-rankings
```

---

## 2. Extraction evaluation — SciERC + a hand-labelled limitation set

**Question:** how good are the rule/lexicon extractors that fill the 9-slot
analysis, and how should that be described to users?

### 2.1 Datasets

- **SciERC test** (Luan et al., NAACL 2019): 551 sentences with gold entity
  mentions. SHA-256 `bce752fb7ebe4acf…`.
- **Limitation gold set**: 71 sentences sampled from the 7 real arXiv papers in
  a DAFTAR library (DPR, RAG, BEIR, SimCSE, Contriever, T5, ColBERT), labelled
  `limitation` / `not_limitation` by reading each sentence. Sampling is
  stratified: every clean discussion/conclusion sentence, all future-work
  sentences, one broad-lexicon batch, plus a random sample of other content.

### 2.2 Entity extraction vs SciERC gold NER

| Field | Gold type | P | R | F1 | TP | FP | FN |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Extract methods | Method | 0.312 | 0.035 | 0.063 | 15 | 33 | 410 |
| Extract datasets | Material | **1.000** | 0.038 | 0.073 | 6 | 0 | 152 |
| Extract metrics | Metric | 0.792 | 0.268 | **0.400** | 19 | 5 | 52 |
| All three combined (micro) | — | 0.513 | 0.061 | 0.109 | 40 | 38 | 614 |

Catalogues: 58 method patterns, 59 dataset patterns (plus open capitalised-
candidate extraction), 34 metric patterns.

**Interpretation, stated plainly:**

- Precision on datasets is 1.000 — when the extractor names a dataset it is
  right. Recall is 0.038 because it is a *closed catalogue*, not an open NER
  system. It is designed to recognise well-known benchmarks reliably, not to
  enumerate every noun phrase in a 2002 paper.
- Metrics generalise best (F1 0.400) because metric vocabulary is stable across
  decades.
- Methods generalise worst (F1 0.063). SciERC's median sentence year is 2002:
  the gold labels are full of pre-deep-learning method names (`minpran`,
  `robust pca`, `plume`) that no modern catalogue contains, while the extractor
  predicts things like `machine translation` and `cnn` that are correct in
  spirit but absent from that era's gold spans.

This is a measurement of catalogue coverage against an outdated gold standard,
not of whether the extracted fields are *useful* in 2026 — which is why recall
against SciERC is reported honestly instead of being tuned to look better.

- Extraction latency: **1.61 ms/sentence** mean, 2.83 ms p95 (CPU, single thread).

### 2.3 Limitation detection vs hand-labelled gold

| Detector | Cues | P | R | F1 | TP | FP | FN | TN |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline (before this evaluation) | 24 | 0.000 | 0.000 | 0.000 | 0 | 1 | 8 | 34 |
| Expanded (current shipped list) | 32 | 0.889 | 1.000 | 0.941 | 8 | 1 | 0 | 34 |

**Read this table with the disclosure attached to it.** The expanded cue list
was written *after* reading the baseline's misses on this same gold set. The
0.941 is therefore an **in-sample** measurement and over-estimates performance
on new papers. The honest unbiased number is the baseline row: **0.000**. A
fresh, independently labelled gold set is required for a trustworthy estimate,
and that is an open task rather than a completed one.

What the gold set did establish, and what survives the caveat:

- The baseline detector missed limitations phrased in modern vocabulary
  ("downsides", "room for improvement", "limited access", "memoriz…"). The
  failure was lexical, not conceptual.
- 28 of the 71 sampled sentences were parser artefacts (reference fragments,
  interleaved two-column text) and are excluded from scoring. The detector
  flagged **0** of them, which is a useful parser-quality diagnostic.
- One false positive remains: `we do not` fires on a sentence describing an
  experimental design choice rather than a limitation.

### 2.4 Threats to validity

- SciERC is a 2017-era corpus; absolute recall would differ on modern papers.
- The limitation gold set is small (dozens of scorable sentences, 7 papers) and
  single-annotator. It measures behaviour on this library, not a field standard.
- Matching is by normalised mention string (exact or containment, ≥ 4 chars),
  not token-level span alignment. A prediction that overlaps a gold span is
  credited even without exact boundaries.
- The expanded-detector result is in-sample, as disclosed above.

**Reproduce:**

```bash
python experiments/download_scierc.py
python experiments/extraction_eval.py
```

Both evaluations are deterministic, model-free and run in seconds.

---

## 3. Assistant behaviour — verified, not benchmarked

The grounded assistant has no public benchmark. What was verified on this build
is its refusal behaviour, because a research assistant that invents answers is
worse than useless.

Method: 11 hand-written questions run against a library of 7 real arXiv papers.

| Behaviour | Questions | Observed | Threshold |
| --- | --- | --- | --- |
| Answered with citations | 8 on-topic retrieval/NLP questions | dense 0.77–0.85, lexical coverage 0.50–0.80 | dense ≥ 0.62 |
| Correctly refused | "chocolate cake recipe", "capital of France", "quantum chromodynamics" | dense 0.43–0.59, coverage below requirement | dense < 0.62 |

The gate is `dense ≥ 0.62 **and** (≥ 2 content words matched with ≥ 0.40
coverage, or a single-word question with ≥ 1 match)`. Thresholds are calibrated
per embedding backend (0.38 for the hash fallback, 0.55 for other models)
because a fixed cut-off tuned for BGE is far too permissive for a weaker
embedder. Every response exposes the numbers in `relevance_check`, so a refusal
can be audited rather than taken on faith.

**Limitation:** 11 questions is a smoke test, not a benchmark. It establishes
that the gate is not obviously broken in either direction; it does not
characterise accuracy across a research library.

---

## 4. Not measured, and why

| Capability | Why there is no number |
| --- | --- |
| Multi-paper comparison | No gold standard for "correct comparison". The API's useful contribution is the *comparability verdict* (comparable / partially / not comparable), which is a classification without a labelled benchmark here. |
| Gap discovery | Novelty is not objectively verifiable. Reporting an accuracy figure would imply a ground truth that does not exist; the design instead bounds claims to "evidence-weighted candidates". |
| Knowledge graph | Edge precision could in principle be measured on a labelled sample; that sampling has not been done. Edge evidence is verbatim and inspectable, which is a weaker but honest guarantee. |
| Citation resolution | Depends on third-party provider coverage at request time; a fixed score would misrepresent it. |
| End-to-end answer quality | Would need human raters and a corpus of research questions. Out of scope for this build. |
| Frontend performance | No Lighthouse or load test has been run. |

These are stated as gaps rather than glossed over. Each is a concrete next task,
not a claim of completeness.

---

## 5. Reproducing everything

```bash
# from the repository root, with the backend dependencies installed
python experiments/download_scifact.py     # ~5k documents
python experiments/download_scierc.py      # NER test split
python experiments/retrieval_benchmark.py  # ~12 min (CPU, cached models)
python experiments/extraction_eval.py      # < 1 min

# artefacts
experiments/results/*.json    # raw metrics + environment + config
experiments/reports/*.md      # the generated human-readable reports
experiments/gold/*.jsonl      # the hand-labelled limitation set
```

Every result file records platform, CPU count, RAM, GPU availability, Python
version and the versions of torch, transformers, sentence-transformers, numpy,
rank-bm25, PyMuPDF, scikit-learn and networkx — so a different number on
different hardware is explainable rather than mysterious.

The Experiment Dashboard (`/experiments` in the UI) reads these same files, so
the numbers shown to users are the numbers measured here.
