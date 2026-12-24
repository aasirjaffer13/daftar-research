"use client";

import * as React from "react";
import { Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ClipboardList } from "lucide-react";
import { api } from "@/lib/api";
import { useAction, useAsync } from "@/lib/hooks";
import { NINE_FIELDS, type FieldItem, type NineField } from "@/lib/types";
import { fieldLabel, formatNumber } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { EmptyState, ErrorState, Note } from "@/components/ui/states";
import { Skeleton } from "@/components/ui/skeleton";

export default function AnalysisPage() {
  return (
    <Suspense fallback={<div className="surface h-40 animate-pulse" />}>
      <AnalysisContent />
    </Suspense>
  );
}

function AnalysisContent() {
  const params = useSearchParams();
  const initialId = params.get("id");
  const [paperId, setPaperId] = React.useState<number | null>(initialId ? Number(initialId) : null);
  const [tab, setTab] = React.useState<"slots" | "brief">("slots");

  const papers = useAsync((signal) => api.listPapers({ page_size: 300, sort: "recent" }, signal), []);
  const analysis = useAsync(
    (signal) => (paperId ? api.analysis(paperId, signal) : Promise.reject(new Error("Select a paper"))),
    [paperId]
  );
  const brief = useAsync(
    (signal) => (paperId && tab === "brief" ? api.brief(paperId, false) : Promise.resolve(null)),
    [paperId, tab]
  );

  const eligible = (papers.data?.items ?? []).filter((p) => p.has_fulltext);

  if (!paperId) {
    return (
      <>
        <PageHeader
          eyebrow="Analysis"
          title="Paper Analysis"
          subtitle="The nine-slot dissection: problem, hypothesis, contribution, methodology, datasets, metrics, findings, limitations and future work — each with the verbatim evidence it rests on."
        />
        {eligible.length === 0 ? (
          <EmptyState
            title="No analysable papers"
            description="Analysis needs parsed full text. Import papers with their PDF (arXiv import does this automatically)."
            action="Open library"
            onAction={() => {
              window.location.assign("/library");
            }}
            icon={<ClipboardList className="h-6 w-6" />}
          />
        ) : (
          <div className="surface p-4">
            <p className="mb-3 text-xs text-ink-500">Choose a paper to analyse:</p>
            <ul className="max-h-96 divide-y divide-paper-200 overflow-y-auto">
              {eligible.map((p) => (
                <li key={p.id}>
                  <button
                    onClick={() => setPaperId(p.id)}
                    className="w-full px-1 py-2 text-left text-sm text-ink-800 hover:text-manuscript-600"
                  >
                    <span className="mr-2 text-2xs tabular-nums text-ink-500">#{p.id}</span>
                    <span className="line-clamp-1">{p.title}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </>
    );
  }

  return (
    <>
      <PageHeader
        eyebrow="Analysis"
        title="Paper Analysis"
        subtitle="Every slot below links to the sentence it was extracted from. Empty slots mean no confident evidence was found — nothing is invented."
        actions={
          <>
            <Select
              value={String(paperId)}
              onChange={(e) => setPaperId(Number(e.target.value))}
              className="w-72"
            >
              {eligible.map((p) => (
                <option key={p.id} value={p.id}>
                  #{p.id} — {p.title.length > 60 ? `${p.title.slice(0, 60)}…` : p.title}
                </option>
              ))}
            </Select>
            <div className="flex overflow-hidden rounded-md border border-paper-300">
              <button
                onClick={() => setTab("slots")}
                className={tab === "slots" ? "bg-manuscript-600 px-3 py-1.5 text-xs font-medium text-paper-50" : "px-3 py-1.5 text-xs text-ink-600 hover:bg-paper-200"}
              >
                9 slots
              </button>
              <button
                onClick={() => setTab("brief")}
                className={tab === "brief" ? "bg-manuscript-600 px-3 py-1.5 text-xs font-medium text-paper-50" : "px-3 py-1.5 text-xs text-ink-600 hover:bg-paper-200"}
              >
                Research brief
              </button>
            </div>
          </>
        }
      />

      {analysis.loading ? (
        <div className="surface space-y-3 p-5">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-16 w-full bg-paper-200" />
          ))}
        </div>
      ) : null}

      {analysis.error ? <ErrorState message={analysis.error} onRetry={analysis.reload} /> : null}

      {analysis.data ? (
        tab === "slots" ? (
          <SlotsView data={analysis.data} missing={analysis.data.missing_fields} />
        ) : (
          <BriefView data={brief.data} loading={brief.loading} error={brief.error} />
        )
      ) : null}
    </>
  );
}

function SlotCard({ field, items }: { field: NineField; items: FieldItem[] }) {
  const empty = items.length === 0;
  return (
    <Card className={empty ? "opacity-60" : undefined}>
      <CardHeader>
        <div className="flex items-center justify-between">
          <CardTitle>{fieldLabel(field)}</CardTitle>
          <Badge tone={empty ? "neutral" : items.length > 1 ? "brown" : "sage"}>
            {empty ? "no evidence" : `${items.length} item${items.length === 1 ? "" : "s"}`}
          </Badge>
        </div>
      </CardHeader>
      {empty ? (
        <CardContent>
          <p className="text-xs italic text-ink-500">
            No passage in this paper confidently expresses this slot. The extractor prefers silence over guessing.
          </p>
        </CardContent>
      ) : (
        <CardContent className="space-y-3">
          {items.map((item, i) => (
            <div key={i}>
              <p className="text-sm leading-relaxed text-ink-900">{item.value}</p>
              {item.evidence_quote ? (
                <blockquote className="mt-1.5 border-l-2 border-manuscript-400 pl-2.5 text-xs italic leading-relaxed text-ink-600">
                  “{item.evidence_quote}”
                  <span className="ml-1 not-italic text-ink-500">
                    — {item.section_title ?? "unknown"}
                    {item.page !== null ? `, p.${item.page}` : ""}
                    {item.confidence !== null ? ` · confidence ${item.confidence.toFixed(2)}` : ""}
                  </span>
                </blockquote>
              ) : null}
            </div>
          ))}
        </CardContent>
      )}
    </Card>
  );
}

function SlotsView({
  data,
  missing,
}: {
  data: { fields: Record<NineField, FieldItem[]>; missing_fields: string[]; extraction_mode: string; llm_used: boolean; methods: { name: string; evidence_quote: string | null }[]; datasets: { name: string; evidence_quote: string | null }[]; metrics: string[]; title: string };
  missing: string[];
}) {
  const sorted = [...NINE_FIELDS].sort((a, b) => data.fields[b].length - data.fields[a].length);
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-2 text-xs text-ink-500">
        <Badge tone="ink">{data.extraction_mode}</Badge>
        {data.llm_used ? <Badge tone="brown">LLM-assisted</Badge> : <Badge tone="sage">deterministic</Badge>}
        <span>
          {formatNumber(Object.values(data.fields).reduce((n, f) => n + f.length, 0))} extracted statements across 9
          slots
        </span>
        {missing.length > 0 ? <span>· {missing.length} slot{missing.length === 1 ? "" : "s"} without evidence</span> : null}
      </div>
      <Note tone="neutral" className="mb-5">
        Extractions are verbatim sentences chosen by a deterministic, evidence-gated extractor — an LLM is never used
        unless explicitly configured, and every item cites its source section and page. Judge each claim by opening
        the quote in the Paper Explorer.
      </Note>
      <div className="grid gap-4 lg:grid-cols-2">
        {sorted.map((f) => (
          <SlotCard key={f} field={f} items={data.fields[f]} />
        ))}
      </div>
      {(data.methods.length > 0 || data.datasets.length > 0 || data.metrics.length > 0) ? (
        <Card className="mt-4">
          <CardHeader>
            <CardTitle>Named entities</CardTitle>
            <CardDescription>Methods, datasets and metrics recognised by the lexicon extractors</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            <div>
              <p className="mb-1 text-2xs font-semibold uppercase tracking-wide text-ink-500">Methods</p>
              <div className="flex flex-wrap gap-1">
                {data.methods.length === 0 ? <span className="text-xs italic text-ink-500">none found</span> : null}
                {data.methods.map((m) => (
                  <Badge key={m.name} tone="sage" title={m.evidence_quote ?? undefined}>{m.name}</Badge>
                ))}
              </div>
            </div>
            <div>
              <p className="mb-1 text-2xs font-semibold uppercase tracking-wide text-ink-500">Datasets</p>
              <div className="flex flex-wrap gap-1">
                {data.datasets.length === 0 ? <span className="text-xs italic text-ink-500">none found</span> : null}
                {data.datasets.map((d) => (
                  <Badge key={d.name} tone="brown" title={d.evidence_quote ?? undefined}>{d.name}</Badge>
                ))}
              </div>
            </div>
            <div>
              <p className="mb-1 text-2xs font-semibold uppercase tracking-wide text-ink-500">Metrics</p>
              <div className="flex flex-wrap gap-1">
                {data.metrics.length === 0 ? <span className="text-xs italic text-ink-500">none found</span> : null}
                {data.metrics.map((m) => (
                  <Badge key={m} tone="rust">{m}</Badge>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>
      ) : null}
    </>
  );
}

function BriefView({
  data,
  loading,
  error,
}: {
  data: { markdown: string; citations: { field: string; quote: string; section_title: string | null; page: number | null }[]; missing_fields: string[]; llm_summary: string | null } | null;
  loading: boolean;
  error: string | null;
}) {
  if (loading) {
    return (
      <div className="surface space-y-3 p-5">
        <Skeleton className="h-6 w-1/3 bg-paper-200" />
        {Array.from({ length: 5 }).map((_, i) => (
          <Skeleton key={i} className="h-4 w-full bg-paper-200" />
        ))}
      </div>
    );
  }
  if (error) return <ErrorState message={error} />;
  if (!data) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Research brief</CardTitle>
        <CardDescription>Generated from the 9-slot extractions — a structured summary with citations</CardDescription>
      </CardHeader>
      <CardContent>
        {data.llm_summary ? (
          <Note tone="warn" className="mb-4" title="LLM summary">
            {data.llm_summary}
          </Note>
        ) : null}
        <div className="prose-daftar max-w-none text-sm text-ink-800">
          {data.markdown.split("\n").map((line, i) => {
            if (line.startsWith("### ")) return <h3 key={i} className="font-serif font-semibold">{line.slice(4)}</h3>;
            if (line.startsWith("## ")) return <h2 key={i} className="font-serif font-semibold text-base">{line.slice(3)}</h2>;
            if (line.startsWith("- ")) return <li key={i} className="ml-4 list-disc">{line.slice(2)}</li>;
            if (line.trim() === "") return <div key={i} className="h-2" />;
            return <p key={i}>{line}</p>;
          })}
        </div>
        {data.citations.length > 0 ? (
          <details className="mt-5">
            <summary className="cursor-pointer text-xs font-medium text-manuscript-600">
              Citation list ({data.citations.length})
            </summary>
            <ol className="mt-2 space-y-1.5 text-xs text-ink-500">
              {data.citations.map((c, i) => (
                <li key={i}>
                  <span className="font-medium text-ink-600">{fieldLabel(c.field)}:</span> “{c.quote}” —{" "}
                  {c.section_title ?? "unknown"}
                  {c.page !== null ? `, p.${c.page}` : ""}
                </li>
              ))}
            </ol>
          </details>
        ) : null}
      </CardContent>
    </Card>
  );
}
