# Extraction evaluation: lexicon extractors vs SciERC NER and a hand-labelled limitation gold set

_Generated 2026-12-24T03:30:01+00:00 by `experiments/extraction_eval.py`._

## Datasets

- **SciERC test** (Luan et al., NAACL 2019): 551 sentences with gold entity mentions; archive SHA-256 `bce752fb7ebe4acf…` from https://nlp.cs.washington.edu/sciIE/data/sciERC_processed.tar.gz.
- **Limitation gold set**: 71 sentences sampled from DPR, RAG, BEIR, SimCSE, Contriever, T5, ColBERT (real arXiv PDFs ingested by DAFTAR) real arXiv papers imported into a DAFTAR library, hand-labelled `limitation` / `not_limitation` by the DAFTAR author (see `experiments/gold/limitations.jsonl`).
- Sampling for the gold set is stratified: stratified - every clean sentence from discussion/conclusion sections, all future-work sentences, one broad-lexicon batch, plus a random sample of other content sentences.

## A. Entity extraction vs SciERC gold NER

| Field | Gold type | P | R | F1 | TP | FP | FN | Sentences w/ prediction |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Extract methods | — | 0.312 | 0.035 | 0.063 | 15 | 33 | 410 | 47/551 |
| Extract datasets | — | 1.000 | 0.038 | 0.073 | 6 | 0 | 152 | 6/551 |
| Extract metrics | — | 0.792 | 0.268 | 0.400 | 19 | 5 | 52 | 21/551 |
| All three fields combined | — | 0.513 | 0.061 | 0.109 | 40 | 38 | 614 | —/551 |

Catalog sizes: 58 method patterns, 59 dataset patterns (plus open capitalized-candidate extraction), 34 metric patterns.

Corpus era (heuristic from ACL Anthology doc keys): 275 of 551 sentences carry a year hint; range 1982–2008, median 2002, 50% pre-2017.

Most frequent gold mentions the extractors missed:

- **methods**: `minpran` (×6), `robust pca` (×5), `classifiers` (×5), `plume` (×3), `classifier` (×3), `chat 80` (×3), `tags` (×3), `amorph` (×2)
- **datasets**: `images` (×6), `japanese text` (×3), `english` (×3), `turkish` (×3), `speech` (×2), `records` (×2), `databases` (×2), `video sequences` (×2)
- **metrics**: `robustness` (×4), `summarization quality` (×3), `time complexity` (×2), `per` (×2), `pixel wise differences in image intensity` (×1), `repeatability` (×1), `distinctiveness` (×1), `labelled bracket f score` (×1)

Most frequent spurious predictions (predicted but not gold):

- **methods**: `machine translation` (×7), `summarization` (×5), `cnn` (×5), `attention` (×4), `quantization` (×3), `knowledge distillation` (×3), `support vector machine` (×2), `crf` (×2)
- **metrics**: `map` (×3), `accuracy` (×2)

## B. Limitation-sentence detection vs hand-labelled gold

| Detector | Cues | Precision | Recall | F1 | TP | FP | FN | TN | 95% CI (recall) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline (cue list before this evaluation) | 24 | 0.000 | 0.000 | 0.000 | 0 | 1 | 8 | 34 | 0.00–0.32 |
| Expanded (current app cue list, tuned on this gold set) | 32 | 0.889 | 1.000 | 0.941 | 8 | 1 | 0 | 34 | 0.68–1.00 |

Detector under test = the app's own limitations selector: best cue-phrase score from the cue list plus section prior, threshold 0.50, future-work sections excluded by design. The baseline row uses the frozen cue list recorded in `configs/extraction_eval.json`; the expanded row uses the current `FIELD_CUES['limitations']`.

**Disclosure:** the expanded cue list was written after reading the baseline detector's misses on this very gold set, so the expanded row is an in-sample measurement and over-estimates how well the detector would do on new papers. The baseline row is the unbiased number for the shipped-then code.

Gold composition: 71 sampled sentences, of which 43 are scorable (8 labelled limitations) and 28 are parser artifacts (reference fragments / interleaved two-column text) excluded from scoring (the detector would flag 0 of them — tracked as a parser-quality diagnostic, not as false positives).

### False negatives (gold limitations missed)

- `s001` (discussion, caught by the expanded list): With these advantages also come potential downsides: Wikipedia, or any potential external knowledge source, will probably never be entirely factual and completely devoid 
- `s015` (method, caught by the expanded list): Since these architectural changes are orthogonal to the experimental factors we consider in our empirical survey of transfer learning, we leave the ablation of their impa
- `s047` (other, caught by the expanded list): Indeed, the model attains significantly smaller training losses as the size of the pre-training data set shrinks, suggesting possible memorization.
- `t001` (other, caught by the expanded list): Unfortunately, the computational resources on this server are insufficient for obtaining predictions from our largest models.
- `t004` (abstract, caught by the expanded list): We also note that some MSMARCO questions cannot be answered using Wikipedia alone.
- `t005` (abstract, caught by the expanded list): In contrast, dense and sparse-retrieval models are computationally more efficient but often underperform other approaches, highlighting the considerable room for improvem
- `t012` (other, caught by the expanded list): It follows that low-resource applications often also have limited access to computational resources which can incur additional costs.
- `t013` (other, caught by the expanded list): Our results suggest that scale and English-language pre-training may be insufficient to match the performance of these more sophisticated methods.

### False positives (flagged but not a limitation)

- `s019` (conclusion, cue `we do not`): In our experiments, we do not apply any additional regressors and directly take Unsupervised Supervised cosine similarities for all STS tasks.

Cues that fired on true positives (expanded detector):

- `insufficient` ×2
- `downsides` ×1
- `we leave` ×1
- `memoriz` ×1
- `cannot be answered` ×1
- `room for improvement` ×1
- `limited access` ×1

## Findings (computed from this run)

- Extract methods (lexicon) vs SciERC Method: precision 0.312, recall 0.035, F1 0.063 (TP 15, FP 33, FN 410).
- Extract datasets (lexicon) vs SciERC Material: precision 1.000, recall 0.038, F1 0.073 (TP 6, FP 0, FN 152).
- Extract metrics (lexicon) vs SciERC Metric: precision 0.792, recall 0.268, F1 0.400 (TP 19, FP 5, FN 52).
- Combined micro F1 across the three fields: 0.109 (precision 0.513, recall 0.061).
- SciERC test corpus era (estimated from ACL Anthology keys): median year 2002, 50% of sentences from pre-2017 papers — most predate the modern pretrained-model catalog, which caps recall for methods/metrics.
- Lexicon extraction latency: 1.61 ms/sentence mean, 2.83 ms p95 (CPU, single thread).
- Limitation-sentence detector (baseline cue list, 24 cues): precision 0.000, recall 0.000, F1 0.000 (TP 0, FP 1, FN 8, TN 34).
- Limitation-sentence detector (expanded cue list, 32 cues, tuned on this gold set): precision 0.889, recall 1.000, F1 0.941 (TP 8, FP 1, FN 0, TN 34). These improved numbers are in-sample (the cues were added after reading the misses on this same gold set) and are therefore optimistic; a fresh gold set is needed for an unbiased estimate.
- 1 non-limitation sentences are flagged by the expanded list — typically sentences that use limitation vocabulary while describing a design choice or an unrelated result.

## Protocol

- **Matching**: predicted mention strings and gold spans are normalised (lowercase, non-alphanumerics → space) and matched one-to-one by exact string or containment (min 4 normalised characters). This is a mention-string evaluation, not token-level NER.
- **What is being measured**: DAFTAR's extractors are *closed catalogues* (curated pattern lists) plus cue-driven open extraction for datasets. They are designed for high-precision, evidence-backed extraction inside DAFTAR's 9-slot analysis — not as an open NER system. Recall against an exhaustive NER gold set is therefore expected to be low and is reported honestly as such.
- **Limitation gold**: sentences were sampled from three (originally) to several real papers and labelled by the DAFTAR author by reading each sentence; labels are the annotator's judgement, not a crowd-sourced benchmark. The sampling is stratified (cue-heavy sections over-represented), so precision reflects that sample, not deployment traffic.
- **Determinism**: no model inference is involved in either evaluation; both run on CPU in milliseconds and are fully deterministic.

## Environment

- Platform: Windows-11-10.0.26300-SP0; CPU threads: 12; RAM: 15.7 GB; device: cpu.
- Packages: torch 2.14.0, transformers 5.13.0, sentence-transformers 5.6.0, numpy 2.3.5, rank-bm25 0.2.2, PyMuPDF 1.28.2, scikit-learn 1.9.0, networkx 3.6.1.
- Python 3.13.7.

## Reproduce

```bash
python experiments/download_scierc.py
python experiments/extraction_eval.py
```

## Limitations

- SciERC is a 2017-era scientific IE corpus; method/metric vocabularies have moved on, so absolute recall numbers would differ on a modern corpus.
- The limitation gold set is small (dozens of sentences, a handful of papers) and author-labelled; it measures behaviour on this library, not a field-wide standard.
- Mention-string containment matching can credit a prediction that overlaps a gold span without aligning exactly at the token level.
