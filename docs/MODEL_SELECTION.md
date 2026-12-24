# DAFTAR — Model Selection & Hardware Feasibility Report

Target machine: **RTX 3050 Laptop GPU (4 GB VRAM), Intel i5-13420H, 16 GB RAM, Windows 11**.
Dev environment verified on 2026-12-24: Python 3.13.7, Node 24.18, torch 2.14.0+cpu (no CUDA build in the active interpreter; `nvidia-smi` reports the RTX 3050 with driver 610.88). All code auto-selects CUDA when `torch.cuda.is_available()`, otherwise CPU.

## 1. Constraints and resulting rules

| Constraint | Consequence |
|---|---|
| 4 GB VRAM | Only encoder models ≤ ~0.6 B params; no local 7B+ chat LLM by default |
| 16 GB RAM | One transformer model loaded at a time; lazy loading + `release()` between models |
| i5 CPU fallback | Batch size 16–32 for embeddings, 32 for cross-encoder; experiments run comfortably on CPU |
| Windows | No vLLM/FlashAttention assumptions; FAISS/pgvector optional, numpy path always available |
| Privacy / offline | All core features run locally without any API key |

## 2. Models selected

| Role | Primary | Size / dim | Why | Fallback |
|---|---|---|---|---|
| Default scientific embedding | `BAAI/bge-small-en-v1.5` | 33 M / 384-d | Strong small retrieval encoder, fast on CPU/4 GB GPU, permissive MIT license | `sentence-transformers/all-MiniLM-L6-v2` (22 M, 384-d, Apache-2.0) |
| Domain-specific embedding (evaluated) | `allenai/scibert_scivocab_uncased` mean-pooled | 110 M / 768-d | Scientific-domain vocabulary; hypothesis that domain pretraining helps scientific IR — tested, not assumed | hashed n-gram embeddings (offline) |
| Reranker (optional) | `cross-encoder/ms-marco-MiniLM-L-6-v2` | 22 M | Cheap top-k reranking; already cached on target machine | lexical reranker / none |
| Extractive / generative assistant | none by default | — | No local LLM fits 4 GB comfortably along with the embedding model; TinyLlama-class models are weak and slow on CPU | Optional external OpenAI-compatible endpoint or Ollama (user-supplied) |
| Graph NLP | regex cue extraction + lexicon | — | Deterministic, reproducible, no model download | Optional spaCy `en_core_sci_sm` if installed |
| PDF parsing | PyMuPDF | ~20 MB | Fast, accurate text + page mapping, AGPL-3.0 (noted) | plain-text upload supported |

Notes on alternatives considered and **not** used by default:

* **SPECTER2 / SciNCL**: strongest scientific retrieval embeddings, but SPECTER2 needs `adapters` + base SciBERT (~450 MB) and its license is CC-BY-NC; SciNCL checkpoints are not uniformly redistributable. Kept as an evaluation extension.
* **BGE-base / mxbai-embed-large**: better quality, 3–6× compute; still fit 4 GB in fp16 but slow the experiment matrix without changing conclusions. `bge-small` is the sweet spot; configurable via `EMBEDDING_MODEL`.
* **Local instruct LLM (Phi-3-mini, Qwen2.5-3B 4-bit)**: ~2.4 GB VRAM and slow CPU fallback; would make the product unusable on machines without CUDA. Offered only as an optional Ollama endpoint.

## 3. Memory budget (estimates)

| Component | CPU RAM | VRAM (fp16, CUDA) |
|---|---|---|
| FastAPI + SQLAlchemy + PyMuPDF | 150–250 MB | — |
| bge-small / MiniLM encoder (batch 16) | 250–400 MB | ~0.3–0.5 GB |
| SciBERT / SPECTER-class encoder | 500–800 MB | ~0.9–1.2 GB |
| Cross-encoder reranker (batch 32) | 250–400 MB | ~0.4 GB |
| PyTorch runtime overhead | 0.6–1.2 GB | 0.3–0.8 GB |
| **Peak with one model + reranker (fp16)** | **~2.5 GB** | **~1.8 GB** |

Fits the 16 GB / 4 GB machine with headroom. Vector storage: 5,000 chunks × 384-d × 4 bytes ≈ 7.4 MB raw (JSON storage ~2.5× larger); 768-d doubles that. Full-text search at this scale is < 50 ms in numpy.

## 4. Inference performance expectations (to be confirmed by experiments/)

* Embedding 5.2k SciFact abstracts (title+abstract) on CPU: 1–3 minutes per model at batch 32; seconds on CUDA.
* Cross-encoder reranking of top-100 for 300 queries: 30k pairs → several minutes CPU; top-50 default in app, top-100 configurable.
* PDF ingestion (10–30 pages): parse < 1 s, extraction < 0.5 s. Embedding dominates.

## 5. Optional external LLM policy

* `LLM_PROVIDER=none` (default). 
* `LLM_PROVIDER=openai_compatible` with `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` (works with OpenAI, Groq, OpenRouter, LM Studio, vLLM).
* `LLM_PROVIDER=ollama` with `OLLAMA_BASE_URL`, `OLLAMA_MODEL`.
* LLM outputs are schema-validated and **quote-verified against source text**; failures degrade to the deterministic path and are logged.

## 6. Risks

| Risk | Mitigation |
|---|---|
| Hugging Face download failure / offline use | automatic fallback to hashed embedding backend, clearly labelled in UI/search response |
| Model licence constraints (SPECTER2 NC, PyMuPDF AGPL) | documented; swap points are config values |
| 4 GB VRAM OOM | `EMBEDDING_DEVICE=auto`, fp16 on CUDA, `release_model()` after experiments, batch size config |
| Rate limits on Semantic Scholar / Crossref | polite contact env var, timeouts, retry with backoff, cached within DB |
