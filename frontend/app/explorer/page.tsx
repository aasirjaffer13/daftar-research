"use client";

import * as React from "react";
import { Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ArrowLeft, FileText, Quote, RefreshCw } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useAsync, useAction, useDebounced } from "@/lib/hooks";
import { fieldLabel, formatDate, formatNumber } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { EmptyState, ErrorState, Note } from "@/components/ui/states";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, type TabItem } from "@/components/ui/tabs";
import type { PaperDetail } from "@/lib/types";

const KIND_TONE: Record<string, "brown" | "sage" | "rust" | "neutral" | "ink"> = {
  abstract: "brown",
  introduction: "neutral",
  method: "sage",
  experiments: "sage",
  data: "sage",
  results: "rust",
  discussion: "neutral",
  conclusion: "brown",
  limitations: "rust",
  future_work: "ink",
  related_work: "neutral",
  references: "neutral",
  body: "neutral",
  other: "neutral",
};

function PaperSearch({ papers, onPick }: { papers: PaperDetail[] | undefined; onPick: (id: number) => void }) {
  const [q, setQ] = React.useState("");
  const dq = useDebounced(q, 300);
  const filtered = React.useMemo(() => {
    if (!papers) return [];
    const needle = dq.trim().toLowerCase();
    if (!needle) return papers;
    return papers.filter((p) => p.title.toLowerCase().includes(needle) || p.id.toString() === needle);
  }, [papers, dq]);

  return (
    <div className="surface p-4">
      <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Jump to paper…" className="mb-3" />
      {filtered.length === 0 ? (
        <p className="px-1 py-6 text-center text-sm text-ink-500">
          {papers && papers.length > 0 ? "No paper matches that title or id." : "No papers with full text yet."}
        </p>
      ) : (
        <ul className="max-h-72 divide-y divide-paper-200 overflow-y-auto">
          {filtered.map((p) => (
            <li key={p.id}>
              <button
                onClick={() => onPick(p.id)}
                className="w-full px-1 py-2 text-left text-sm text-ink-800 transition-colors hover:text-manuscript-600"
              >
                <span className="mr-2 text-2xs tabular-nums text-ink-500">#{p.id}</span>
                <span className="line-clamp-1">{p.title}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function ExplorerPage() {
  return (
    <Suspense fallback={<div className="surface h-40 animate-pulse" />}>
      <ExplorerContent />
    </Suspense>
  );
}

function ExplorerContent() {
  const params = useSearchParams();
  const initialId = params.get("id");
  const [paperId, setPaperId] = React.useState<number | null>(initialId ? Number(initialId) : null);
  const [tab, setTab] = React.useState("sections");
  const [fulltextFilter, setFulltextFilter] = React.useState("");

  const allPapers = useAsync(
    (signal) =>
      api
        .listPapers({ page_size: 300, sort: "recent" }, signal)
        .then((r) => r.items)
        .then(async (items) => {
          const details = await Promise.all(
            items.filter((p) => p.has_fulltext).map((p) => api.getPaper(p.id, signal))
          );
          return details;
        }),
    []
  );

  const paper = useAsync(
    (signal) => (paperId ? api.getPaper(paperId, signal) : Promise.reject(new Error("No paper selected"))),
    [paperId]
  );

  const extractions = useAsync(
    (signal) => (paperId ? api.getPaper(paperId, signal).then((p) => p.extractions) : Promise.resolve([])),
    [paperId]
  );

  const reprocess = useAction(async (id: number) => {
    await api.reprocessPaper(id);
  });

  const pickPaper = (id: number) => {
    setPaperId(id);
    setTab("sections");
  };

  const sections = paper.data?.sections ?? [];
  const filteredSections = React.useMemo(() => {
    const needle = fulltextFilter.trim().toLowerCase();
    if (!needle) return sections;
    return sections.filter((s) => (s.text || "").toLowerCase().includes(needle));
  }, [sections, fulltextFilter]);

  const tabs: TabItem[] = [
    { id: "sections", label: "Full text", badge: sections.length },
    {
      id: "extractions",
      label: "Extractions",
      badge: (extractions.data ?? []).length,
    },
  ];

  const byField = React.useMemo(() => {
    const map = new Map<string, NonNullable<typeof extractions.data>>();
    for (const e of extractions.data ?? []) {
      const list = map.get(e.field) ?? [];
      list.push(e);
      map.set(e.field, list);
    }
    return map;
  }, [extractions.data]);

  if (!initialId && !paperId) {
    return (
      <>
        <PageHeader
          eyebrow="Library"
          title="Paper Explorer"
          subtitle="Pick a paper to read its parsed full text and the evidence behind every extraction."
        />
        {allPapers.loading ? (
          <div className="surface space-y-3 p-4">
            <Skeleton className="h-9 w-full bg-paper-200" />
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-6 w-full bg-paper-200" />
            ))}
          </div>
        ) : null}
        {allPapers.data ? (
          allPapers.data.length === 0 ? (
            <EmptyState
              title="No papers with full text"
              description="Import a PDF or an arXiv paper (with PDF download) to explore its content."
              action="Go to library"
              onAction={() => {
                window.location.assign("/library");
              }}
              icon={<FileText className="h-6 w-6" />}
            />
          ) : (
          <PaperSearch papers={allPapers.data} onPick={pickPaper} />
        )
        ) : null}
      </>
    );
  }

  if (paper.loading) {
    return (
      <>
        <PageHeader eyebrow="Library" title="Paper Explorer" subtitle="Loading paper…" />
        <div className="surface space-y-3 p-5">
          <Skeleton className="h-7 w-2/3 bg-paper-200" />
          <Skeleton className="h-4 w-1/3 bg-paper-200" />
          <Skeleton className="h-40 w-full bg-paper-200" />
        </div>
      </>
    );
  }

  if (paper.error || !paper.data) {
    const notFound = paper.error && (paper.error as unknown as ApiError).status === 404;
    return (
      <>
        <PageHeader eyebrow="Library" title="Paper Explorer" subtitle="Could not load the paper." />
        {notFound ? (
          <Note tone="neutral">
            Paper #{paperId} was not found. <Link className="underline" href="/library">Back to the library</Link> to pick another.
          </Note>
        ) : (
          <ErrorState message={paper.error ?? "Unknown error"} onRetry={paper.reload} />
        )}
      </>
    );
  }

  const p = paper.data;

  return (
    <>
      <PageHeader
        eyebrow={`Paper #${p.id}`}
        title={p.title}
        subtitle={
          <span>
            {[p.authors.slice(0, 5).join(", "), p.year, p.venue, p.source ? `via ${p.source}` : null]
              .filter(Boolean)
              .join(" · ")}
            {p.word_count ? ` · ${formatNumber(p.word_count)} words` : ""}
            {p.parse_status === "parsed" ? "" : " · metadata only"}
          </span>
        }
        actions={
          <>
            {p.pdf_available ? (
              <a href={api.paperPdfUrl(p.id)} target="_blank" rel="noreferrer">
                <Button variant="outline" size="sm">Open PDF ↗</Button>
              </a>
            ) : null}
            <Button
              variant="outline"
              size="sm"
              disabled={reprocess.pending}
              onClick={async () => {
                if (paperId) {
                  await reprocess.run(paperId);
                  paper.reload();
                }
              }}
            >
              <RefreshCw className="h-3.5 w-3.5" /> {reprocess.pending ? "Reprocessing…" : "Reprocess"}
            </Button>
            <Link href="/explorer">
              <Button variant="ghost" size="sm">
                <ArrowLeft className="h-3.5 w-3.5" /> Switch paper
              </Button>
            </Link>
          </>
        }
      />

      <div className="mb-4 flex flex-wrap gap-2">
        {p.doi ? <Badge tone="ink">DOI: {p.doi}</Badge> : null}
        {p.arxiv_id ? <Badge tone="ink">arXiv: {p.arxiv_id}</Badge> : null}
        {p.topics.slice(0, 6).map((t) => (
          <Badge key={t} tone="brown">{t}</Badge>
        ))}
      </div>

      {p.parse_status === "failed" && p.parse_error ? (
        <Note tone="warn" className="mb-4" title="PDF parsing failed">
          {p.parse_error}
        </Note>
      ) : null}

      <Tabs items={tabs} value={tab} onChange={setTab} className="mb-4" />

      {tab === "sections" ? (
        <>
          <div className="surface mb-3 px-4 py-2.5">
            <Input
              value={fulltextFilter}
              onChange={(e) => setFulltextFilter(e.target.value)}
              placeholder="Filter sections by text…"
            />
          </div>
          {sections.length === 0 ? (
            <EmptyState
              title="No parsed sections"
              description="This paper is in the library as metadata only. Reprocess with a PDF to get full text."
              action="Reprocess"
              onAction={async () => {
                if (paperId) {
                  await reprocess.run(paperId);
                  paper.reload();
                }
              }}
            />
          ) : (
            <div className="space-y-4">
              {filteredSections.map((s) => (
                <Card key={s.id}>
                  <CardHeader>
                    <div className="flex items-center justify-between gap-2">
                      <CardTitle className="truncate">{s.title || s.kind}</CardTitle>
                      <div className="flex shrink-0 items-center gap-1.5">
                        <Badge tone={KIND_TONE[s.kind] ?? "neutral"}>{s.kind.replace(/_/g, " ")}</Badge>
                        {s.page_start !== null ? (
                          <span className="text-2xs text-ink-500">p.{s.page_start}{s.page_end !== null && s.page_end !== s.page_start ? `–${s.page_end}` : ""}</span>
                        ) : null}
                      </div>
                    </div>
                    <CardDescription>
                      {formatNumber(s.word_count)} words · section {s.ordinal + 1}
                    </CardDescription>
                  </CardHeader>
                  <CardContent>
                    <p className="whitespace-pre-wrap text-sm leading-relaxed text-ink-800">
                      {s.text.length > 4000 ? (
                        <>
                          {s.text.slice(0, 4000)}…{" "}
                          <details className="mt-2 inline">
                            <summary className="cursor-pointer text-xs font-medium text-manuscript-600">
                              show all {formatNumber(s.text.length)} characters
                            </summary>
                            <span className="whitespace-pre-wrap">{s.text.slice(4000)}</span>
                          </details>
                        </>
                      ) : (
                        s.text
                      )}
                    </p>
                  </CardContent>
                </Card>
              ))}
              {filteredSections.length === 0 ? (
                <p className="px-1 py-6 text-center text-sm text-ink-500">No section matches “{fulltextFilter}”.</p>
              ) : null}
            </div>
          )}
        </>
      ) : null}

      {tab === "extractions" ? (
        (extractions.data ?? []).length === 0 ? (
          <EmptyState
            title="No extractions"
            description="Nothing was extracted for this paper yet. Reprocess the paper to run the 9-slot analysis."
            action="Reprocess"
            onAction={async () => {
              if (paperId) {
                await reprocess.run(paperId);
                extractions.reload();
                paper.reload();
              }
            }}
          />
        ) : (
          <div className="space-y-4">
            <Note tone="neutral">
              Every claim below is a verbatim quote from the parsed paper, with the section and page it came from.
              Nothing is paraphrased or generated. Fields with no confident evidence are omitted rather than guessed.
            </Note>
            {Array.from(byField.entries()).map(([field, items]) => (
              <Card key={field}>
                <CardHeader>
                  <CardTitle>{fieldLabel(field)}</CardTitle>
                  <CardDescription>{items.length} extracted item{items.length === 1 ? "" : "s"}</CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {items.map((e) => (
                    <div key={e.id}>
                      <p className="text-sm leading-relaxed text-ink-900">
                        {e.value.startsWith('"') || e.value.length > 220 ? null : <Quote className="mr-1 inline h-3 w-3 text-ink-400" />}
                        {e.value}
                      </p>
                      {e.evidence_quote ? (
                        <blockquote className="mt-1.5 border-l-2 border-manuscript-400 pl-2.5 text-xs italic leading-relaxed text-ink-600">
                          “{e.evidence_quote}”
                          <span className="ml-1 not-italic text-ink-500">
                            — {e.section_title ?? "unknown section"}
                            {e.page !== null ? `, p.${e.page}` : ""}
                            {e.confidence !== null ? ` (confidence ${e.confidence.toFixed(2)})` : ""}
                            {e.method ? ` · ${e.method}` : ""}
                          </span>
                        </blockquote>
                      ) : null}
                    </div>
                  ))}
                </CardContent>
              </Card>
            ))}
          </div>
        )
      ) : null}

      <p className="mt-6 text-2xs text-ink-500">Added to library {formatDate(p.created_at)}.</p>
    </>
  );
}
