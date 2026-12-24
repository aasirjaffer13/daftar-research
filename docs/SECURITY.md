# DAFTAR — Security and data handling

> What this system does and does not protect, written for someone about to run
> it on a machine that matters.

---

## 1. The honest summary

DAFTAR is a **single-user, local-first research tool**. It has **no
authentication, no user accounts and no authorisation model**. Every endpoint is
open to anyone who can reach the port.

That is a deliberate scoping decision, not an oversight, but it has
consequences you must accept before deploying:

- **Run it on localhost or a trusted LAN only.** Do not expose port 8000 or 3000
  to the public internet.
- If you need it exposed, put it behind a reverse proxy that terminates TLS and
  enforces authentication (nginx + OAuth2 proxy, Cloudflare Access, Tailscale,
  or an authenticating load balancer). Everything below assumes that layer
  exists and works.
- Do not store confidential or embargoed material in a deployment that is not
  protected this way. Uploaded PDFs are written to disk in plaintext.

---

## 2. Secrets

### 2.1 How secrets are supplied

All configuration is environment-driven through `pydantic-settings` with the
`DAFTAR_` prefix. Values may come from the process environment or a `.env` file
at the repository root or in `backend/`.

```bash
DAFTAR_LLM_API_KEY=sk-...        # optional, only if you configure an LLM
DAFTAR_S2_API_KEY=...            # optional, raises Semantic Scholar rate limits
DAFTAR_CROSSREF_MAILTO=you@org   # polite-pool identifier, not a secret
```

### 2.2 Guarantees in the repository

- **No secret is ever hardcoded.** `app/core/config.py` contains empty-string
  defaults for `llm_api_key` and `s2_api_key`; `grep` the tree and you will find
  no key material outside `.env`.
- `.gitignore` excludes `.env`, `backend/.env`, `*.db`, `backend/data/`,
  model caches and uploaded PDFs. `.env.example` is committed and contains only
  empty placeholders with comments.
- Secrets are never echoed in API responses. `/api/v1/meta` reports *whether*
  an LLM is enabled and its provider name, never the key.
- Secrets are never written to logs. The logger records model names, counts and
  timings; error handlers return a generic message to the client and log the
  traceback server-side.

### 2.3 What you must do

- Generate your own keys. Never reuse a key that appears in any example.
- Restrict key scope: an OpenAI-compatible key used here only needs
  chat-completions access.
- Rotate a key immediately if it was pasted into a terminal that records
  history, a CI log or a shared screen.
- In Docker Compose, pass secrets via the environment or an env file that is
  **not** committed. The compose file reads `${DAFTAR_LLM_API_KEY}` from your
  shell or a root `.env`; it does not contain a default value.

---

## 3. Data at rest

| Data | Location | Protection |
| --- | --- | --- |
| SQLite database | `backend/data/daftar.db` (`DAFTAR_DATA_DIR`) | filesystem permissions only |
| Uploaded PDFs | `backend/data/uploads/<uuid>.pdf` | filesystem permissions only |
| Embeddings | inside the SQLite DB (JSON float lists) | same as DB |
| Model weights | Hugging Face cache (`HF_HOME`) | world-readable by default |
| Experiment results | `experiments/results/*.json` | committed to git on purpose |

**There is no encryption at rest.** If the disk is not encrypted, the library is
not encrypted. Use full-disk encryption (BitLocker, FileVault, LUKS) if the
papers or questions are sensitive.

In the container image the backend runs as an unprivileged user (`uid 10001`)
and writes only to the mounted `daftar-data` volume. The experiment directory is
mounted read-only, so a compromised backend process cannot alter the recorded
measurements.

---

## 4. Data in transit

- **Outbound:** all metadata and model calls use HTTPS (`httpx` against
  OpenAlex, Crossref, Semantic Scholar, arXiv, Hugging Face). TLS verification
  is **not** disabled anywhere in the codebase.
- **Inbound:** the API serves plain HTTP. TLS is the reverse proxy's job.
- **Frontend proxy:** the browser talks only to the Next.js origin; the server
  component forwards to `DAFTAR_BACKEND_URL`. This avoids a second trust
  boundary and avoids CORS entirely in the shipped stack. Note that the proxy
  forwards request bodies without inspecting them — it is a transport, not a
  filter.

---

## 5. What leaves your machine

This is worth stating precisely, because a research tool that quietly uploads
paper text is a problem.

**Sent outbound:**

| Trigger | What is sent | To |
| --- | --- | --- |
| Import by DOI | the DOI string | OpenAlex, Crossref, Semantic Scholar |
| Import by arXiv ID | the arXiv identifier | arXiv |
| Import by URL | the URL | that server |
| External paper search | your search query | OpenAlex or arXiv |
| Citation refresh | the paper's DOI / OpenAlex id | OpenAlex, Semantic Scholar |
| Embedding model download | model name only | Hugging Face Hub |
| LLM answer (if configured) | **retrieved chunk text** + your question | your configured LLM endpoint |

**Never sent:** your full library, your PDFs, your notes, your conversation
history, or your experiment data.

The LLM row is the one to think about. When `DAFTAR_LLM_PROVIDER` is not
`none`, the retrieved evidence passages are included in the prompt so the model
can answer from them. If you are working with material that must not leave the
machine, either keep the provider at `none` (the default — answers stay
extractive and fully local) or point `DAFTAR_LLM_BASE_URL` at a local Ollama
instance.

Set `DAFTAR_OA_PDF_DOWNLOAD=false` (the default) to avoid fetching PDFs from
third-party hosts during DOI imports.

---

## 6. Input handling

### 6.1 PDF uploads

- Extension and magic-byte check (`%PDF-` header) before parsing.
- Size enforced while streaming, capped by `DAFTAR_MAX_UPLOAD_MB` (25 MB
  default) — the limit is applied to bytes read, not to a header the client
  controls.
- Page count capped by `DAFTAR_MAX_PDF_PAGES` (80 default) to bound parse time
  and memory.
- Parsing uses PyMuPDF, which is a native library. It is the main parser-attack
  surface; keep it patched. Scanned or malformed PDFs degrade to
  metadata-only records rather than crashing the request.
- Stored files are renamed to a random UUID, so a crafted filename cannot
  escape the upload directory or overwrite another paper.

### 6.2 URL import (SSRF)

`/papers/import/url` fetches a URL the user supplies, which is a classic
server-side request forgery surface.

**Current mitigation:** only `http` and `https` schemes are accepted, redirects
are followed, and responses are size-capped before parsing.

**Not currently mitigated:** internal address ranges are not blocked. A caller
who can reach the API can ask it to fetch `http://169.254.169.254/` or an
internal host. On a single-user localhost tool this is not an escalation — the
caller already has your machine. **If you expose this API to anyone else, block
private ranges at the proxy, or disable the URL import route.** Documenting this
rather than silently shipping it is the point.

### 6.3 Text and DOI inputs

- Raw text is length-limited and validated (≥ 80 characters).
- DOIs and arXiv IDs are normalised and validated before any outbound request.
- SQL access goes through SQLAlchemy with bound parameters throughout; there is
  no string-formatted SQL in the codebase.
- JSON request bodies are validated by Pydantic models with explicit bounds
  (`top_k` 1–50, `paper_ids` max length, `question` 3–2000 chars), so oversized
  or malformed payloads are rejected before they reach the services.

### 6.4 Rendered output

- The frontend renders extracted text as React text nodes, which escapes HTML by
  default. There is no `dangerouslySetInnerHTML` in the codebase.
- Report markdown from the experiment artefacts is rendered through the same
  controlled path; it originates from files in this repository, not from
  arbitrary user input.
- The backend never returns file paths or stack traces to the client; errors are
  a typed envelope with a message safe for display.

---

## 7. Known limitations, stated plainly

1. **No authentication.** Covered in §1. This is the largest single caveat.
2. **No rate limiting.** A local tool does not need it; a shared deployment does.
   Add it at the proxy.
3. **No CSRF protection.** Only meaningful once you add authentication and
   session cookies; revisit both together.
4. **URL import does not block private address ranges.** See §6.2.
5. **No audit log.** The only trace of activity is `x-request-id` in backend
   logs, which correlates a client error report with a log line but does not
   record who did what.
6. **No secret encryption at rest.** A `.env` file on disk is readable by
   anyone who can read the filesystem.
7. **Experiment artefacts are read-only in containers but writable locally.** If
   you run the scripts as a user with write access, they can change the numbers
   in `experiments/results/`. The dashboard reads those files as-is; it does not
   verify them. The defence is git history, not the application.
8. **Model downloads are trusted by default.** Weights come from the Hugging
   Face Hub over HTTPS but are not hash-pinned in the app. Pin revisions in
   `DAFTAR_EMBEDDING_MODEL` (append `@<revision>`) if that matters to you.

---

## 8. Dependency and supply chain

- Dependencies are pinned with lower and upper bounds in
  `backend/requirements.txt` and locked exactly in `frontend/package-lock.json`.
  The optional heavy extras are separated into `requirements-optional.txt` so a
  minimal install is possible.
- CI runs the test suite and `ruff` on every push
  (`.github/workflows/ci.yml`), which catches accidental unsafe changes but is
  not a security scanner.
- No post-install scripts are relied on; the frontend image uses `npm ci`, and
  the backend installs from wheels.
- The container image installs torch from the CPU-only index and runs as a
  non-root user with a healthcheck.
- **Not currently done:** automated dependency vulnerability scanning
  (`pip-audit`, `npm audit` in CI) and container image scanning. Both are
  straightforward additions and are the recommended next step.

---

## 9. If something goes wrong

| Situation | Do this |
| --- | --- |
| A key was exposed | Rotate it at the provider first, then update `.env`. Deleting the local file does not invalidate the key. |
| The library was exposed | Assume all papers and questions were read. Check your proxy logs (`x-request-id` helps on the backend side). |
| You imported something sensitive | Delete the paper (`DELETE /api/v1/papers/{id}`) — this removes the DB rows, derived data and the stored PDF file from disk. It does **not** remove it from git history or backups. |
| You need to start clean | Stop the backend, delete `backend/data/` (database, uploads), restart. The library is entirely reconstructable from identifiers. |

---

## 10. Deployment checklist

Before letting anyone else use an instance:

- [ ] Reverse proxy with TLS and authentication in front of both ports.
- [ ] Private address ranges blocked for the URL import route, or that route disabled.
- [ ] `DAFTAR_LLM_PROVIDER=none`, or pointed at a local model whose data handling you accept.
- [ ] Secrets supplied by the environment or an uncommitted `.env`, never baked into an image.
- [ ] Disk encryption enabled if the papers are sensitive.
- [ ] Backups of `backend/data/` if the library matters to you.
- [ ] `pip-audit` / `npm audit` run, or accepted as a known gap.
