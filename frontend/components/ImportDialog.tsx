"use client";

import * as React from "react";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import { Button } from "@/components/ui/button";
import { Field, Input, Label, Select, Textarea } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { Badge } from "@/components/ui/badge";
import { Note } from "@/components/ui/states";
import type { ImportResult } from "@/lib/types";

type Tab = "pdf" | "arxiv" | "doi" | "url" | "text" | "batch" | "search";

const TABS: { id: Tab; label: string }[] = [
  { id: "pdf", label: "Upload PDF" },
  { id: "arxiv", label: "arXiv ID" },
  { id: "doi", label: "DOI" },
  { id: "url", label: "URL" },
  { id: "batch", label: "Batch" },
  { id: "text", label: "Paste text" },
  { id: "search", label: "Search online" },
];

function resultLine(r: ImportResult): { tone: "sage" | "rust" | "neutral"; text: string } {
  const status = r.status;
  const title = r.paper?.title ?? r.message ?? "";
  if (status === "imported") return { tone: "sage", text: `Imported: ${title}` };
  if (status === "duplicate") return { tone: "neutral", text: `Already in library: ${title || r.message || ""}` };
  return { tone: "rust", text: `Failed: ${title || r.message || "unknown error"}` };
}

export function ImportDialog({
  open,
  onClose,
  onImported,
}: {
  open: boolean;
  onClose: () => void;
  onImported: () => void;
}) {
  const [tab, setTab] = React.useState<Tab>("pdf");
  const [arxivId, setArxivId] = React.useState("");
  const [doi, setDoi] = React.useState("");
  const [url, setUrl] = React.useState("");
  const [batchIds, setBatchIds] = React.useState("");
  const [title, setTitle] = React.useState("");
  const [text, setText] = React.useState("");
  const [downloadPdf, setDownloadPdf] = React.useState(true);
  const [searchQuery, setSearchQuery] = React.useState("");
  const [searchSource, setSearchSource] = React.useState("openalex");
  const [searchResults, setSearchResults] = React.useState<Awaited<ReturnType<typeof api.externalSearch>> | null>(null);
  const [outcomes, setOutcomes] = React.useState<{ tone: "sage" | "rust" | "neutral"; text: string }[]>([]);

  const importAction = useAction(async () => {
    if (tab === "arxiv") {
      const r = await api.importArxiv({ arxiv_id: arxivId.trim(), download_pdf: downloadPdf });
      return [r];
    }
    if (tab === "doi") {
      const r = await api.importDoi({ doi: doi.trim(), download_pdf: downloadPdf });
      return [r];
    }
    if (tab === "url") {
      const r = await api.importUrl({ url: url.trim(), download_pdf: downloadPdf });
      return [r];
    }
    if (tab === "batch") {
      const identifiers = batchIds
        .split(/[\n,;]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      if (identifiers.length === 0) throw new Error("Enter at least one identifier.");
      const r = await api.importBatch({ identifiers, download_pdf: downloadPdf });
      return r.results ?? [r];
    }
    if (tab === "text") {
      if (!text.trim()) throw new Error("Paste the paper text first.");
      const r = await api.importText({ title: title.trim() || undefined, text: text.trim() });
      return [r];
    }
    throw new Error("Use the file picker to upload a PDF.");
  });

  const uploadAction = useAction(async (file: File) => {
    const r = await api.uploadPdf(file);
    return [r];
  });

  const searchAction = useAction(async () => {
    if (!searchQuery.trim()) throw new Error("Enter a search query.");
    const r = await api.externalSearch(searchQuery.trim(), searchSource, 12);
    return r;
  });

  const finish = (results: ImportResult[]) => {
    setOutcomes(results.map(resultLine));
    if (results.some((r) => r.status === "imported")) onImported();
  };

  const runImport = async () => {
    const results = await importAction.run();
    if (results) finish(results);
  };

  const runSearch = async () => {
    const r = await searchAction.run();
    if (r) setSearchResults(r);
  };

  const importFromSearch = useAction(async (item: { doi?: string | null; arxiv_id?: string | null; title: string }) => {
    if (item.arxiv_id) return await api.importArxiv({ arxiv_id: item.arxiv_id, download_pdf: true });
    if (item.doi) return await api.importDoi({ doi: item.doi, download_pdf: true });
    throw new Error("This record has neither a DOI nor an arXiv id.");
  });

  const close = () => {
    setOutcomes([]);
    setSearchResults(null);
    onClose();
  };

  return (
    <Modal
      open={open}
      onClose={close}
      title="Import papers"
      description="Add papers by PDF, identifier or text. Duplicates are detected and skipped."
      wide
      footer={
        <div className="flex w-full items-center justify-between gap-2">
          <div className="min-w-0 text-xs text-ink-500">
            {outcomes.length > 0
              ? outcomes.map((o, i) => (
                  <span key={i} className={o.tone === "rust" ? "text-rust-600" : o.tone === "sage" ? "text-sage-600" : "text-ink-500"}>
                    {o.text}
                    {i < outcomes.length - 1 ? "; " : ""}
                  </span>
                ))
              : null}
          </div>
          <div className="flex shrink-0 gap-2">
            {tab !== "pdf" && tab !== "search" ? (
              <Button onClick={runImport} disabled={importAction.pending}>
                {importAction.pending ? "Importing…" : "Import"}
              </Button>
            ) : null}
            <Button variant="outline" onClick={close}>
              Done
            </Button>
          </div>
        </div>
      }
    >
      <div className="mb-4 flex flex-wrap gap-1 border-b border-paper-200 pb-3">
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => {
              setTab(t.id);
              setOutcomes([]);
              importAction.reset();
            }}
            className={
              tab === t.id
                ? "rounded-md bg-ink-800 px-2.5 py-1.5 text-xs font-medium text-paper-50"
                : "rounded-md px-2.5 py-1.5 text-xs text-ink-600 hover:bg-paper-200"
            }
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab !== "search" ? (
        <label className="mb-3 flex cursor-pointer items-center gap-2 text-xs text-ink-600">
          <input
            type="checkbox"
            checked={downloadPdf}
            onChange={(e) => setDownloadPdf(e.target.checked)}
            className="h-3.5 w-3.5 accent-manuscript-500"
          />
          Try to download the full-text PDF when available (arXiv/DOI/URL)
        </label>
      ) : null}

      {tab === "pdf" ? (
        <div>
          <label
            className="flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed border-paper-300 px-6 py-10 text-center transition-colors hover:border-manuscript-400 hover:bg-paper-200/50"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              const file = e.dataTransfer.files?.[0];
              if (file) void uploadAction.run(file).then((r) => r && finish(r));
            }}
          >
            <svg width="28" height="28" viewBox="0 0 24 24" fill="none" className="mb-2 text-ink-500">
              <path d="M12 16V4m0 0 4 4m-4-4L8 8" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
              <path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
            </svg>
            <span className="text-sm font-medium text-ink-800">Drop a PDF here or click to choose</span>
            <span className="mt-1 text-xs text-ink-500">The file is parsed locally; text is extracted with PyMuPDF.</span>
            <input
              type="file"
              accept="application/pdf"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void uploadAction.run(file).then((r) => r && finish(r));
              }}
            />
          </label>
          {uploadAction.pending ? <p className="mt-3 text-sm text-ink-600">Uploading and parsing…</p> : null}
        </div>
      ) : null}

      {tab === "arxiv" ? (
        <Field label="arXiv identifier" hint="e.g. 2004.04906 or 2004.04906v2 — metadata comes from the arXiv API.">
          <Input value={arxivId} onChange={(e) => setArxivId(e.target.value)} placeholder="2004.04906" />
        </Field>
      ) : null}

      {tab === "doi" ? (
        <Field label="DOI" hint="Resolved through Crossref / OpenAlex, e.g. 10.18653/v1/2020.emnlp-main.518">
          <Input value={doi} onChange={(e) => setDoi(e.target.value)} placeholder="10.18653/v1/2020.emnlp-main.518" />
        </Field>
      ) : null}

      {tab === "url" ? (
        <Field label="URL" hint="An arXiv abs/pdf page, a publisher landing page or a direct PDF link.">
          <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://arxiv.org/abs/2004.04906" />
        </Field>
      ) : null}

      {tab === "batch" ? (
        <Field label="Identifiers" hint="One arXiv ID or DOI per line (or comma-separated).">
          <Textarea
            value={batchIds}
            onChange={(e) => setBatchIds(e.target.value)}
            placeholder={"2004.04906\n2005.11401\n10.18653/v1/2020.emnlp-main.518"}
            className="min-h-[120px] font-mono text-xs"
          />
        </Field>
      ) : null}

      {tab === "text" ? (
        <div className="space-y-3">
          <Field label="Title (optional)">
            <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Paper title" />
          </Field>
          <Field label="Full text" hint="Paste the abstract or the whole text. Sections are detected heuristically.">
            <Textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Paste the paper text here…"
              className="min-h-[180px]"
            />
          </Field>
        </div>
      ) : null}

      {tab === "search" ? (
        <div>
          <div className="flex gap-2">
            <Input
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && void runSearch()}
              placeholder="Search OpenAlex / Semantic Scholar / arXiv…"
            />
            <Select value={searchSource} onChange={(e) => setSearchSource(e.target.value)} className="w-44">
              <option value="openalex">OpenAlex</option>
              <option value="semantic_scholar">Semantic Scholar</option>
              <option value="arxiv">arXiv</option>
            </Select>
            <Button onClick={runSearch} disabled={searchAction.pending}>
              {searchAction.pending ? "…" : "Search"}
            </Button>
          </div>
          {searchAction.error ? <p className="mt-2 text-xs text-rust-600">{searchAction.error}</p> : null}
          {searchResults ? (
            <ul className="mt-3 max-h-72 divide-y divide-paper-200 overflow-y-auto rounded-md border border-paper-300">
              {searchResults.results.length === 0 ? (
                <li className="px-3 py-3 text-sm text-ink-500">No results for this query.</li>
              ) : null}
              {searchResults.results.map((r, i) => (
                <li key={i} className="flex items-start gap-3 px-3 py-2.5">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-ink-900">{r.title}</p>
                    <p className="mt-0.5 truncate text-2xs text-ink-500">
                      {[r.authors.slice(0, 3).join(", "), r.year, r.venue, r.source].filter(Boolean).join(" · ")}
                    </p>
                  </div>
                  {r.in_library ? (
                    <Badge tone="neutral">in library</Badge>
                  ) : (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={importFromSearch.pending}
                      onClick={() =>
                        void importFromSearch
                          .run({ doi: r.doi, arxiv_id: r.arxiv_id, title: r.title })
                          .then((res) => res && finish([res]))
                      }
                    >
                      {r.arxiv_id || r.doi ? "Import" : "No ID"}
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          ) : null}
          <Note className="mt-3" tone="neutral">
            External search queries OpenAlex, Semantic Scholar or arXiv directly from your browser; nothing is
            sent anywhere else.
          </Note>
        </div>
      ) : null}

      {importAction.error ? <p className="mt-3 text-sm text-rust-600">{importAction.error}</p> : null}
    </Modal>
  );
}
