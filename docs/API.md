# DAFTAR — API guide

> Task-oriented documentation for the DAFTAR HTTP API. Every endpoint below is
> implemented and covered by the test suite. Interactive schemas live at
> `/docs` (Swagger) and `/redoc` on a running backend.

Base URL: `http://localhost:8000/api/v1`
Content type: `application/json` unless stated otherwise.
No authentication is implemented — the API is designed to run on a trusted
local network. Put it behind a reverse proxy before exposing it publicly.

---

## 1. Call a flow, not an endpoint

Each section below is one thing you want to do, in the order you would do it.
The endpoints listed are the minimum set that flow needs; the remaining
operations are listed in [§9](#9-full-endpoint-index).

| I want to… | Go to |
| --- | --- |
| Add papers and check them | [§2 Ingest](#2-ingest-a-paper) |
| Find something I forgot the wording of | [§3 Search](#3-search-the-library) |
| Pull the 9-slot structured view of a paper | [§4 Analyse](#4-analyse-one-paper) |
| Decide whether two papers are comparable | [§5 Compare](#5-compare-papers) |
| See how concepts, methods and claims connect | [§6 Graph](#6-explore-the-knowledge-graph) |
| Find under-explored areas with evidence | [§7 Gaps](#7-find-research-gaps) |
| Follow references / find citing work | [§8 Citations](#8-citation-intelligence) |
| Ask a question and get cited evidence | [§10 Assistant](#10-ask-the-research-assistant) |
| Show measured experiment numbers | [§11 Experiments](#11-experiments-and-system-state) |

---

## 2. Ingest a paper

### 2.1 Import by arXiv ID (most reliable full text)

```bash
curl -X POST http://localhost:8000/api/v1/papers/import/arxiv \
  -H "Content-Type: application/json" \
  -d '{"arxiv_id":"2004.04906","download_pdf":true}'
```

`download_pdf: true` fetches the PDF and runs the full pipeline
(sections → chunks → embeddings → 9-field extraction → topics → citations →
graph edges). With `false` only metadata and the abstract are indexed.

### 2.2 Import by DOI

```bash
curl -X POST http://localhost:8000/api/v1/papers/import/doi \
  -H "Content-Type: application/json" \
  -d '{"doi":"10.48550/arXiv.2005.11401","download_pdf":false}'
```

Metadata is resolved through OpenAlex → Crossref → Semantic Scholar, in that
order, stopping at the first hit. `download_pdf` is governed by
`DAFTAR_OA_PDF_DOWNLOAD` when omitted.

### 2.3 Import from a URL

```bash
curl -X POST http://localhost:8000/api/v1/papers/import/url \
  -H "Content-Type: application/json" \
  -d '{"url":"https://arxiv.org/abs/2104.08663"}'
```

arXiv and DOI URLs are rewritten to the dedicated importers. Other URLs are
handled in this order: direct PDF → page-level `citation_*` meta tags → linked
PDF from those tags.

### 2.4 Upload a PDF you already have

```bash
curl -X POST http://localhost:8000/api/v1/papers/upload \
  -F "file=@./my-paper.pdf"
```

Multipart form. Adds an optional `collection_id` field to file it immediately.
Size and page limits come from `DAFTAR_MAX_UPLOAD_MB` (default 25) and
`DAFTAR_MAX_PDF_PAGES` (default 80).

### 2.5 Batch import

```bash
curl -X POST http://localhost:8000/api/v1/papers/import/batch \
  -H "Content-Type: application/json" \
  -d '{"arxiv_ids":["2004.04906","2005.11401"],"dois":["10.48550/arXiv.2104.08663"]}'
```

Capped at `DAFTAR_MAX_IMPORT_BATCH` (default 20) identifiers per request. One
failure does not abort the batch — you always get a per-item result.

### 2.6 Import raw text (no PDF)

```bash
curl -X POST http://localhost:8000/api/v1/papers/import/text \
  -H "Content-Type: application/json" \
  -d '{"title":"My draft","text":"<at least 80 characters of body text>"}'
```

Useful for drafts or abstracts-only records. The text is chunked and indexed
like a parsed PDF, but no page numbers are available.

### 2.7 Result shape and duplicate handling

All import endpoints return:

```json
{
  "status": "imported | duplicate | failed",
  "paper_id": 12,
  "title": "Dense Passage Retrieval for Open-Domain Question Answering",
  "message": "Imported from arXiv (full text parsed) with 187 chunks and 64 graph edges.",
  "warnings": ["Open-access PDF could not be downloaded; metadata-only record created."]
}
```

Deduplication is by SHA-256 of the file, then DOI, then arXiv ID, then
normalised title. Re-importing the same paper returns `status: "duplicate"` with
the existing `paper_id` — it is not an error, and it is safe to retry network
failures blindly.

### 2.8 Check what you have

```bash
curl "http://localhost:8000/api/v1/papers?q=retrieval&sort=year_desc&page_size=5"
```

Filters: `q`, `year_from`, `year_to`, `topic`, `venue`, `author`, `source`,
`has_fulltext`, `collection_id`. Sorts: `newest`, `oldest`, `year_desc`,
`year_asc`, `title`, `citations`. The response carries `total`, `page`,
`page_size` and a `facets` block (years, venues, topics, sources, fulltext
count) so a UI can build filter controls without extra calls.

Then fetch the detail view, which adds sections, extractions, citations and
collections:

```bash
curl http://localhost:8000/api/v1/papers/12
```

If a paper failed to embed or you changed embedding models, re-derive it:

```bash
curl -X POST http://localhost:8000/api/v1/papers/12/reprocess
```

### 2.9 Assemble a collection

```bash
curl -X POST http://localhost:8000/api/v1/collections \
  -H "Content-Type: application/json" \
  -d '{"name":"Dense retrieval","description":"Starter set","paper_ids":[12,13]}'
```

Collections are the unit used by gap discovery and by collection-scoped search.

---

## 3. Search the library

One endpoint, three retrieval modes.

```bash
curl -X POST http://localhost:8000/api/v1/search \
  -H "Content-Type: application/json" \
  -d '{"query":"dense retrieval for claim verification","mode":"hybrid","top_k":5}'
```

| `mode` | What it does | When to use |
| --- | --- | --- |
| `bm25` | Okapi BM25 over chunk text | exact terms, identifiers, method names |
| `dense` | cosine similarity over embeddings | paraphrases, conceptual questions |
| `hybrid` | reciprocal rank fusion of both | default; best overall recall |

Request fields: `query` (1–1000 chars), `mode`, `top_k` (1–50), `rerank`
(bool, requires the cross-encoder to be enabled), and `filters`
(`year_from`, `year_to`, `topic`, `venue`, `author`, `section_kind`,
`collection_id`, `paper_ids`).

Response:

```json
{
  "query": "dense retrieval for claim verification",
  "mode": "hybrid",
  "embedding_model": "BAAI/bge-small-en-v1.5",
  "rerank_applied": false,
  "candidates": 40,
  "took_ms": 61.4,
  "results": [
    {
      "chunk_id": 918,
      "paper_id": 12,
      "paper_title": "BEIR: A Heterogeneous Benchmark for ...",
      "section_title": "3.2 Baselines",
      "section_kind": "method",
      "page": 5,
      "text": "...",
      "score": 0.8123,
      "scores": {"bm25": 0.42, "dense": 0.77, "rrf": 0.032},
      "matched_terms": ["retrieval", "claim"],
      "explanation": "Matched 2 of 5 query terms; dense similarity 0.77."
    }
  ],
  "notes": []
}
```

`scores` tells you *which* signals produced the ranking, and `explanation`
states it in words — that is the mechanism behind the "explainable search" UI.

If the library has never been embedded for the active model:

```bash
curl -X POST http://localhost:8000/api/v1/search/reindex
```

Returns `{"model","dim","embedded","total_chunks"}`. Only chunks lacking a
vector for the active model are encoded, so it is safe to call repeatedly.

### 3.1 Discover papers you do not have yet

```bash
curl "http://localhost:8000/api/v1/papers/external/search?q=late+interaction+retrieval&source=arxiv&limit=5"
```

Results carry `in_library` so a search UI can offer "Add" only where it makes
sense. `source` is `openalex` (default, falls back to arXiv when empty) or
`arxiv`.

---

## 4. Analyse one paper

```bash
curl http://localhost:8000/api/v1/papers/12/analysis
```

Returns the 9 slots — `problem_statement`, `hypothesis`, `contribution`,
`methodology`, `datasets`, `metrics`, `findings`, `limitations`,
`future_work` — plus flattened `methods`, `datasets`, `metrics`.

Each item carries its provenance:

```json
{
  "value": "BEIR evaluates 18 retrieval datasets across 9 task types.",
  "evidence_quote": "BEIR evaluates 18 retrieval datasets across 9 task types.",
  "section_title": "1 Introduction",
  "page": 1,
  "char_start": 1840,
  "char_end": 1901,
  "confidence": 0.72,
  "method": "cue+position"
}
```

`evidence_quote` is a verbatim substring of the paper, so it can be highlighted
directly in a rendered PDF. `missing_fields` lists slots the extractor found
nothing defensible for — those are reported as missing rather than guessed.

A human-readable version, with a citation list, for reports:

```bash
curl "http://localhost:8000/api/v1/papers/12/brief?use_llm=false"
```

`use_llm=true` only changes anything when an LLM is configured; otherwise the
extractive brief is returned and `llm_used` is `false`.

---

## 5. Compare papers

```bash
curl -X POST http://localhost:8000/api/v1/compare \
  -H "Content-Type: application/json" \
  -d '{"paper_ids":[12,13,14]}'
```

Two to six papers. The response has five parts:

- `dimensions` — a row per analysis field, a cell per paper, with items and evidence.
- `matrices` — concept × paper presence grids for methods, datasets, metrics.
- `shared` — concepts every paper mentions.
- `conflicts` — dimensions where papers state *different* values.
- `comparability` — the important one: a verdict per dimension of
  `comparable`, `partially_comparable` or `not_comparable`, derived from
  `shared_datasets` and `shared_metrics` and explained in `reasons`.

The distinction matters: two papers with different numbers on a shared dataset
are a **conflict**; two papers on unrelated datasets are **not comparable**, and
the API says so instead of implying one beat the other. `trends` adds a
timeline and method-evolution view.

---

## 6. Explore the knowledge graph

```bash
curl "http://localhost:8000/api/v1/graph?concept_type=method&concept_type=dataset&clusters=true"
```

Query parameters: repeatable `concept_type` (author, topic, method, dataset,
limitation), repeatable `relation`, repeatable `paper_id`, `q` (label search),
`ego` (node id to centre on), `depth` (1–3), `clusters` (bool).

Returns `nodes`, `edges`, `stats` (counts by type and relation), `clusters`
(connected components with their top concepts and papers), `central`(the
highest-degree nodes) and `relation_labels` for display.

Every edge carries `evidence_quote`, `section_title`, `page` and `confidence`:

```bash
curl http://localhost:8000/api/v1/graph/edges/4821
```

So an edge in the UI is never an unexplained line — clicking it shows the
sentence that produced it.

Neighbourhood expansion for a clicked node:

```bash
curl "http://localhost:8000/api/v1/graph/neighbors/method:colbert?depth=2"
```

Node ids are namespaced (`paper:12`, `method:colbert`, `dataset:msmarco`), so
they are stable across requests and safe to store in UI state.

---

## 7. Find research gaps

```bash
curl -X POST http://localhost:8000/api/v1/gaps/discover \
  -H "Content-Type: application/json" \
  -d '{"collection_id":1}'
```

Scope by `collection_id` **or** `paper_ids` (not both; omitting both uses the
whole library).

The response is deliberately hedged:

- `limitation_clusters` — themes (e.g. compute cost, evaluation coverage) with
  `paper_count`, `share`, sample quotes and `future_work_mentions`.
- `candidates` — each with `rationale`, `related_concepts`, `supporting_papers`,
  `evidence` (paper id + verbatim quote), `evidence_strength`,
  `confidence_label` and `suggested_research_questions`.
- `disclaimer` — always present; states that these are evidence-weighted
  *candidates*, not claims of novelty.

A gap is expressed only when the evidence supports it. A theme mentioned by one
paper out of twenty produces a weak candidate, not a headline finding.

---

## 8. Citation intelligence

```bash
curl "http://localhost:8000/api/v1/papers/12/citations?external=true"
```

Returns `references`, `cited_by`, `counts`, `providers_used`, a `network` block
ready for graph rendering, and `warnings`. Citations come from two sources
merged: references parsed out of the PDF, and external providers (OpenAlex /
Semantic Scholar). Every entry reports `in_library` and `library_paper_id`, so
you can tell a citation you can open from one you would have to import.

`external=true` (default) refreshes from providers; pass `refresh=true` to
bypass the cache. Provider failures surface in `warnings` rather than as errors,
because partial citation data is still useful.

Content-similar related papers (independent of citation links):

```bash
curl "http://localhost:8000/api/v1/papers/12/related?limit=8"
```

Each result carries `score` and human-readable `reasons`.

---

## 9. Full endpoint index

40 operations. `GET /api/v1/health`, `/meta`, `/dashboard` and the experiment
endpoints are documented in [§11](#11-experiments-and-system-state).

```
Papers & collections
GET     /papers                        list with filters, pagination, facets
POST    /papers/upload                 multipart PDF upload
POST    /papers/import/doi             DOI import
POST    /papers/import/arxiv           arXiv import
POST    /papers/import/url             URL import
POST    /papers/import/text            raw-text import
POST    /papers/import/batch           batch DOI + arXiv import
GET     /papers/external/search        search OpenAlex / arXiv
GET     /papers/{id}                   detail: sections, extractions, citations
PATCH   /papers/{id}                   edit title/abstract/year/venue/doi
DELETE  /papers/{id}                   delete paper and derived data
POST    /papers/{id}/reprocess         re-run the pipeline
GET     /papers/{id}/pdf               stream the stored PDF
GET     /collections                   list collections
POST    /collections                   create collection
GET     /collections/{id}              collection with papers
DELETE  /collections/{id}              delete collection
POST    /collections/{id}/papers       add papers
DELETE  /collections/{id}/papers/{pid} remove paper from collection

Retrieval
POST    /search                        hybrid | bm25 | dense
POST    /search/reindex                embed chunks missing a vector

Intelligence
GET     /papers/{id}/analysis          9-slot structured extraction
GET     /papers/{id}/brief             markdown brief + citations
POST    /compare                       multi-paper comparison
POST    /gaps/discover                 gap candidates
GET     /papers/{id}/citations         references + cited_by
GET     /papers/{id}/related           content-similar papers

Graph
GET     /graph                         nodes, edges, clusters
GET     /graph/concepts                flat concept list
GET     /graph/neighbors/{node_id}     ego neighbourhood
GET     /graph/edges/{edge_id}         edge evidence

Assistant
POST    /assistant/ask                 grounded answer with citations
GET     /assistant/conversations       conversation list
GET     /assistant/conversations/{id}  conversation transcript
DELETE  /assistant/conversations/{id}  delete conversation

System
GET     /health                        liveness + database check
GET     /meta                          models, counts, versions, warnings
GET     /dashboard                     aggregate statistics
GET     /experiments                   measured experiment summaries
GET     /experiments/{name}            one experiment with its report
```

---

## 10. Ask the research assistant

```bash
curl -X POST http://localhost:8000/api/v1/assistant/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"How does BEIR evaluate retrieval models?","top_k":6}'
```

`question` (3–2000 chars), optional `conversation_id` to continue a thread,
optional `paper_ids` to restrict the search, `top_k` 2–20, and `mode`
(`auto` or `extractive`).

Response:

```json
{
  "conversation_id": 3,
  "message_id": 17,
  "answer": "BEIR evaluates 18 retrieval datasets ... [1][2]",
  "mode": "extractive",
  "llm_used": false,
  "citations": [
    {"index": 1, "chunk_id": 918, "paper_id": 12, "paper_title": "BEIR: ...",
     "section_title": "1 Introduction", "page": 1, "quote": "...", "used": true}
  ],
  "evidence_sufficient": true,
  "relevance_check": {
    "sufficient": true, "coverage": 0.62, "dense": 0.77,
    "hits": ["beir", "evaluate", "retrieval"], "needed": 2,
    "threshold": 0.62, "basis": "dense_bge_small"
  },
  "evidence": [ { "...": "the retrieved chunks, with scores" } ],
  "notes": []
}
```

The assistant refuses rather than improvises. When the retrieved evidence does
not cover the question it returns `evidence_sufficient: false` with an
explanation and no fabricated answer. `relevance_check` exposes the numbers
behind that decision, so a refusal is auditable instead of mysterious.

Off-topic questions are rejected this way. Verified behaviour on this build:
retrieval/NLP questions answer at dense similarity 0.77–0.85 and lexical
coverage 0.5–0.8; "what is the capital of France" and "chocolate cake recipe"
are refused at 0.43–0.59, below the 0.62 threshold.

Without an LLM configured (the default) answers are extractive: sentences copied
from the cited chunks, with markers `[1]`, `[2]`. With an LLM configured every
sentence is checked against the citation markers, and an answer that cites
nothing is downgraded to the extractive path.

Continue or review threads:

```bash
curl http://localhost:8000/api/v1/assistant/conversations
curl http://localhost:8000/api/v1/assistant/conversations/3
```

---

## 11. Experiments and system state

```bash
curl http://localhost:8000/api/v1/health   # {"status":"ok","database":true,"version":"0.1.0"}
curl http://localhost:8000/api/v1/meta     # models, counts, versions, warnings
```

`/meta` is what the Settings page renders: the configured vs. active embedding
model, the device actually in use, whether a CUDA probe is still running,
per-model vector counts, the reranker and LLM state, library counts, library
versions and any `warnings` (for example, stored vectors produced by the
offline hash fallback).

Measured experiment results, read straight from `experiments/results/*.json`:

```bash
curl http://localhost:8000/api/v1/experiments
curl http://localhost:8000/api/v1/experiments/retrieval_benchmark
```

The detail response carries `summary` (systems, headline metrics, findings,
dataset and environment metadata) plus `report_markdown` — the generated report.
These numbers come from the scripts in `experiments/`; nothing on that endpoint
is hardcoded. If no results exist yet, the list is empty and the UI says so.

---

## 12. Errors

Application errors:

```json
{"error": {"type": "NotFoundError", "message": "Paper 99 not found.", "detail": null}}
```

Request-validation errors (422) use the same envelope with the first offending
field named in `message`:

```json
{"error": {"type": "RequestValidationError", "message": "arxiv_id: String should have at least 4 characters", "detail": null}}
```

| Status | Meaning |
| --- | --- |
| 200 / 201 | success |
| 400 | invalid input that passed schema validation (bad DOI, binary is not a PDF, batch too large) |
| 404 | paper, collection, conversation or edge does not exist |
| 413 | upload exceeds `DAFTAR_MAX_UPLOAD_MB` |
| 422 | schema validation failed |
| 500 | unexpected error; details are in the backend log, not the response |
| 502 | frontend proxy only — backend unreachable |

Every response carries `x-request-id` and `x-response-time-ms` headers; the
request id is echoed in backend logs, so a user-reported failure can be traced
from one header value.

---

## 13. Client notes

The shipped frontend does not call the backend origin directly. Page code calls
`/api/v1/...`, and `frontend/app/api/[...path]/route.ts` forwards to
`DAFTAR_BACKEND_URL` at request time. That keeps one origin for the browser
(no CORS, cookies work later) and lets the backend URL change between
`localhost:8000`, `http://backend:8000` in compose, and a hosted deployment
without rebuilding the frontend.

If you are writing your own client:

- Treat `status: "duplicate"` as success.
- Poll nothing; imports are synchronous and return when the pipeline finishes.
- Send long-running search `top_k` values conservatively on CPU (each dense
  query is ~52 ms for BGE-small on this hardware, plus rerank if enabled).
- Read `/meta` first to learn whether embeddings are available, which model is
  active, and whether any stored vectors came from the hash fallback.
