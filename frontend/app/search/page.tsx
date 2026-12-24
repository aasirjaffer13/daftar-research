"use client";

import * as React from "react";
import Link from "next/link";
import { Search as SearchIcon } from "lucide-react";
import { api } from "@/lib/api";
import { useAction, useAsync, useDebounced } from "@/lib/hooks";
import { formatNumber, truncate } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label, Select } from "@/components/ui/input";
import { EmptyState, ErrorState, Note } from "@/components/ui/states";
import type { SearchMode, SearchResponse } from "@/lib/types";

const MODES: { id: SearchMode; label: string; hint: string }[] = [
  { id: "bm25", label: "BM25", hint: "Lexical" },
  { id: "dense", label: "Dense", hint: "Embeddings" },
  { id: "hybrid", label: "Hybrid", hint: "BM25 + dense, fused" },
];

function ScoreChip({ label, value }: { label: string; value: number | undefined }) {
  if (value === undefined || value === null) return null;
  return (
    <span className="rounded border border-paper-300 bg-paper-200/70 px-1.5 py-0.5 font-mono text-2xs text-ink-600">
      {label} {value.toFixed(3)}
    </span>
  );
}

export default function SearchPage() {
  const [query, setQuery] = React.useState("");
  const [mode, setMode] = React.useState<SearchMode>("hybrid");
  const [topK, setTopK] = React.useState(10);
  const [rerank, setRerank] = React.useState(true);
  const [yearFrom, setYearFrom] = React.useState("");
  const [yearTo, setYearTo] = React.useState("");
  const [lastQuery, setLastQuery] = React.useState("");
  const [showExplanations, setShowExplanations] = React.useState(true);

  const searchAction = useAction(async (): Promise<SearchResponse> => {
    const q = query.trim();
    if (!q) throw new Error("Type a query first.");
    return api.search({
      query: q,
      mode,
      top_k: topK,
      rerank: mode === "bm25" ? undefined : rerank,
      filters: {
        year_from: yearFrom ? Number(yearFrom) : null,
        year_to: yearTo ? Number(yearTo) : null,
      },
    });
  });

  const reindexAction = useAction(async () => {
    await api.reindex();
  });

  const papersCount = useAsync((signal) => api.meta().then((m) => m.counts), []);

  const run = async () => {
    const r = await searchAction.run();
    if (r) setLastQuery(query.trim());
  };

  const results = searchAction.data;

  return (
    <>
      <PageHeader
        eyebrow="Retrieval"
        title="Semantic Search"
        subtitle="Search across every parsed passage. BM25 matches exact words; dense embeddings match meaning; hybrid fuses both and can rerank with a cross-encoder."
        actions={
          <Button variant="outline" size="sm" disabled={reindexAction.pending} onClick={() => void reindexAction.run().then(() => papersCount.reload())}>
            {reindexAction.pending ? "Reindexing…" : "Re-embed library"}
          </Button>
        }
      />

      <div className="surface mb-5 p-4">
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap gap-2">
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && void run()}
              placeholder="e.g. how do dense retrievers handle out-of-distribution queries?"
              className="min-w-[280px] flex-1"
            />
            <Button onClick={run} disabled={searchAction.pending}>
              <SearchIcon className="h-4 w-4" />
              {searchAction.pending ? "Searching…" : "Search"}
            </Button>
          </div>
          <div className="flex flex-wrap items-end gap-4">
            <div className="flex flex-col gap-1">
              <Label>Mode</Label>
              <div className="flex overflow-hidden rounded-md border border-paper-300">
                {MODES.map((m) => (
                  <button
                    key={m.id}
                    onClick={() => setMode(m.id)}
                    title={m.hint}
                    className={
                      mode === m.id
                        ? "bg-manuscript-600 px-3 py-1.5 text-xs font-medium text-paper-50"
                        : "px-3 py-1.5 text-xs text-ink-600 hover:bg-paper-200"
                    }
                  >
                    {m.label}
                  </button>
                ))}
              </div>
            </div>
            <div className="flex flex-col gap-1">
              <Label>Top K</Label>
              <Select value={String(topK)} onChange={(e) => setTopK(Number(e.target.value))} className="w-20">
                {[5, 10, 20, 30, 50].map((k) => (
                  <option key={k} value={k}>{k}</option>
                ))}
              </Select>
            </div>
            {mode !== "bm25" ? (
              <label className="flex cursor-pointer items-center gap-2 pb-1.5 text-xs text-ink-600">
                <input type="checkbox" checked={rerank} onChange={(e) => setRerank(e.target.checked)} className="h-3.5 w-3.5 accent-manuscript-500" />
                Cross-encoder rerank (if enabled server-side)
              </label>
            ) : null}
            <div className="flex items-center gap-2">
              <div className="flex flex-col gap-1">
                <Label>Year from</Label>
                <Input value={yearFrom} onChange={(e) => setYearFrom(e.target.value)} className="w-24" inputMode="numeric" placeholder="—" />
              </div>
              <div className="flex flex-col gap-1">
                <Label>Year to</Label>
                <Input value={yearTo} onChange={(e) => setYearTo(e.target.value)} className="w-24" inputMode="numeric" placeholder="—" />
              </div>
            </div>
            <label className="flex cursor-pointer items-center gap-2 pb-1.5 text-xs text-ink-600">
              <input
                type="checkbox"
                checked={showExplanations}
                onChange={(e) => setShowExplanations(e.target.checked)}
                className="h-3.5 w-3.5 accent-manuscript-500"
              />
              Show score explanations
            </label>
          </div>
        </div>
        {searchAction.error ? <p className="mt-3 text-sm text-rust-600">{searchAction.error}</p> : null}
      </div>

      {papersCount.data && papersCount.data.papers === 0 ? (
        <EmptyState
          title="Nothing indexed yet"
          description="Import papers first — every parsed paper is embedded automatically."
          action="Open library"
          onAction={() => {
            window.location.assign("/library");
          }}
        />
      ) : null}

      {results ? (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2 text-xs text-ink-500">
            <Badge tone="ink">{results.mode}</Badge>
            <span>
              {formatNumber(results.candidates)} candidates · {results.results.length} shown · {results.took_ms.toFixed(0)} ms
            </span>
            {results.embedding_model ? (
              <span className="font-mono text-2xs">model: {results.embedding_model}</span>
            ) : null}
            {results.rerank_applied ? (
              <Badge tone="sage">reranked: {results.rerank_model}</Badge>
            ) : null}
          </div>
          {results.notes.length > 0 ? (
            <Note tone="neutral" className="mb-4">
              {results.notes.join(" · ")}
            </Note>
          ) : null}
          {results.results.length === 0 ? (
            <EmptyState
              title={`No passage matched “${lastQuery}”`}
              description="Try different wording, a broader mode (hybrid), or remove the year filters."
            />
          ) : (
            <div className="space-y-3">
              {results.results.map((r, i) => (
                <Card key={r.chunk_id}>
                  <CardContent className="py-4">
                    <div className="mb-1.5 flex flex-wrap items-baseline gap-2">
                      <span className="font-mono text-2xs tabular-nums text-ink-500">#{i + 1}</span>
                      <Link href={`/explorer?id=${r.paper_id}`} className="text-sm font-medium text-ink-900 hover:text-manuscript-600">
                        {r.paper_title}
                      </Link>
                      <span className="text-2xs text-ink-500">
                        {[r.year, r.venue].filter(Boolean).join(" · ")}
                      </span>
                      {r.section_title ? (
                        <Badge tone="neutral">{r.section_title}{r.page !== null ? ` · p.${r.page}` : ""}</Badge>
                      ) : null}
                      <span className="ml-auto font-mono text-2xs tabular-nums text-manuscript-600">
                        score {r.score.toFixed(4)}
                      </span>
                    </div>
                    <p className="text-sm leading-relaxed text-ink-800">{truncate(r.text, 480)}</p>
                    {showExplanations ? (
                      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                        {Object.entries(r.scores)
                          .filter(([k]) => k !== "final")
                          .map(([k, v]) => (
                            <ScoreChip key={k} label={k} value={typeof v === "number" ? v : undefined} />
                          ))}
                      </div>
                    ) : null}
                    {showExplanations && r.explanation ? (
                      <p className="mt-2 text-xs italic text-ink-500">{r.explanation}</p>
                    ) : null}
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </>
      ) : null}

      {!results && !searchAction.pending && papersCount.data && papersCount.data.papers > 0 ? (
        <EmptyState
          title="Search your library"
          description={`Full-text passages from ${papersCount.data.papers} papers (${formatNumber(papersCount.data.chunks)} chunks) are indexed and ready.`}
          icon={<SearchIcon className="h-6 w-6" />}
        />
      ) : null}
    </>
  );
}
