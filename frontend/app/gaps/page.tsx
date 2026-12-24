"use client";

import * as React from "react";
import Link from "next/link";
import { Lightbulb } from "lucide-react";
import { api } from "@/lib/api";
import { useAction, useAsync } from "@/lib/hooks";
import { formatPercent } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, Note } from "@/components/ui/states";
import type { GapsResponse } from "@/lib/types";

const CONFIDENCE_TONE: Record<string, "sage" | "brown" | "rust" | "neutral"> = {
  strong: "sage",
  moderate: "brown",
  exploratory: "rust",
};

export default function GapsPage() {
  const papers = useAsync((signal) => api.listPapers({ page_size: 300 }, signal), []);
  const [scope, setScope] = React.useState<"all" | "selection">("all");
  const [selected, setSelected] = React.useState<Set<number>>(new Set());

  const discover = useAction(async (): Promise<GapsResponse> => {
    return api.discoverGaps(
      scope === "selection" && selected.size >= 2 ? { paper_ids: Array.from(selected) } : {}
    );
  });

  const eligible = papers.data?.items ?? [];

  return (
    <>
      <PageHeader
        eyebrow="Discovery"
        title="Research Gap Discovery"
        subtitle="Recurring limitations, under-explored combinations and emerging concepts across your library — each with its evidence and an honest confidence label. These are leads, not conclusions."
        actions={
          <Button onClick={() => void discover.run()} disabled={discover.pending || (scope === "selection" && selected.size < 2)}>
            {discover.pending ? "Analysing…" : "Discover gaps"}
          </Button>
        }
      />

      <Note tone="warn" className="mb-5">
        <strong>How to read this page:</strong> a “gap” here means a pattern in what your papers say — a limitation
        that keeps coming back, or a combination nobody in this library has tested. It does <em>not</em> mean the
        field hasn’t addressed it: your library is a sample, not the literature. Verify against a real literature
        search before committing months to a topic.
      </Note>

      {eligible.length >= 2 ? (
        <div className="surface mb-5 p-4">
          <div className="mb-2.5 flex items-center gap-4">
            <label className="flex cursor-pointer items-center gap-2 text-xs text-ink-600">
              <input type="radio" checked={scope === "all"} onChange={() => setScope("all")} className="accent-manuscript-500" />
              Whole library
            </label>
            <label className="flex cursor-pointer items-center gap-2 text-xs text-ink-600">
              <input type="radio" checked={scope === "selection"} onChange={() => setScope("selection")} className="accent-manuscript-500" />
              Selected papers ({selected.size})
            </label>
          </div>
          {scope === "selection" ? (
            <ul className="grid max-h-56 gap-1 overflow-y-auto sm:grid-cols-2">
              {eligible.map((p) => (
                <li key={p.id}>
                  <label className="flex cursor-pointer items-start gap-2 rounded-md px-2 py-1 hover:bg-paper-200/60">
                    <input
                      type="checkbox"
                      checked={selected.has(p.id)}
                      onChange={() =>
                        setSelected((s) => {
                          const next = new Set(s);
                          if (next.has(p.id)) next.delete(p.id);
                          else next.add(p.id);
                          return next;
                        })
                      }
                      className="mt-0.5 h-3.5 w-3.5 shrink-0 accent-manuscript-500"
                    />
                    <span className="min-w-0 flex-1 truncate text-sm text-ink-800">{p.title}</span>
                  </label>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {discover.error ? <ErrorState message={discover.error} /> : null}

      {discover.data ? (
        <GapResults data={discover.data} />
      ) : !discover.pending && eligible.length < 2 ? (
        <EmptyState
          title="Not enough papers to analyse"
          description="Gap discovery looks for patterns across papers; import at least two parsed papers."
          action="Open library"
          onAction={() => {
            window.location.assign("/library");
          }}
          icon={<Lightbulb className="h-6 w-6" />}
        />
      ) : (
        !discover.data && !discover.pending && (
          <EmptyState
            title="Find what your library is silent about"
            description="DAFTAR will cluster limitation statements, look for method × dataset combinations nobody tried, and surface rising concepts."
            icon={<Lightbulb className="h-6 w-6" />}
          />
        )
      )}
    </>
  );
}

function GapResults({ data }: { data: GapsResponse }) {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-2 text-xs text-ink-500">
        <Badge tone="ink">{data.scope.paper_count} papers in scope</Badge>
        <Badge tone="brown">{data.stats.papers_with_limitations} papers with limitations</Badge>
        <Badge tone="brown">{data.stats.limitation_items} limitation statements</Badge>
        <Badge tone="neutral">{data.stats.concepts} concepts tracked</Badge>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Gap candidates</CardTitle>
          <CardDescription>Ranked leads with supporting evidence and suggested research questions</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {data.candidates.length === 0 ? (
            <p className="text-sm text-ink-500">
              No candidates reached the evidence bar for this scope. That is a result, not a failure — it means the
              library doesn’t contain a recurring pattern strong enough to point at.
            </p>
          ) : (
            data.candidates.map((c) => (
              <div key={c.id} className="rounded-lg border border-paper-300 bg-paper-50 px-4 py-4">
                <div className="mb-2 flex flex-wrap items-center gap-2">
                  <Badge tone="neutral">{c.kind.replace(/_/g, " ")}</Badge>
                  <Badge tone={CONFIDENCE_TONE[c.confidence_label] ?? "neutral"}>{c.confidence_label}</Badge>
                  <span className="text-xs text-ink-500">
                    evidence strength {typeof c.evidence_strength === "number" ? c.evidence_strength.toFixed(2) : c.evidence_strength}
                  </span>
                </div>
                <h4 className="font-serif text-base font-semibold text-ink-900">{c.title}</h4>
                <p className="mt-1.5 text-sm leading-relaxed text-ink-700">{c.rationale}</p>

                {c.evidence.length > 0 ? (
                  <details className="mt-2.5">
                    <summary className="cursor-pointer text-xs font-medium text-manuscript-600">
                      Evidence ({c.evidence.length})
                    </summary>
                    <ul className="mt-2 space-y-1.5">
                      {c.evidence.slice(0, 5).map((e, i) => (
                        <li key={i} className="text-xs italic text-ink-600">
                          “{e.quote}” —{" "}
                          <Link className="not-italic underline" href={`/explorer?id=${e.paper_id}`}>
                            paper #{e.paper_id}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  </details>
                ) : null}

                {c.suggested_research_questions.length > 0 ? (
                  <div className="mt-2.5">
                    <p className="text-2xs font-semibold uppercase tracking-wide text-ink-500">Suggested questions</p>
                    <ul className="mt-1 list-disc space-y-0.5 pl-4 text-sm text-ink-700">
                      {c.suggested_research_questions.map((q, i) => (
                        <li key={i}>{q}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}

                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {c.supporting_papers.map((p) => (
                    <Link key={p.id} href={`/explorer?id=${p.id}`}>
                      <Badge tone="ink" className="hover:border-manuscript-400">#{p.id} {p.title.slice(0, 42)}…</Badge>
                    </Link>
                  ))}
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>

      {data.limitation_clusters.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>Recurring limitation themes</CardTitle>
            <CardDescription>Clusters of limitation statements across the scoped papers</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {data.limitation_clusters.map((cl) => (
              <div key={cl.theme} className="rounded-md border border-paper-300 bg-paper-50 px-3.5 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-ink-900">{cl.theme}</span>
                  <Badge tone="brown">{cl.paper_count} papers</Badge>
                  <span className="text-2xs text-ink-500">
                    {formatPercent(cl.share, 0)} of scope · {cl.evidence_count} quotes
                  </span>
                </div>
                {cl.sample_quotes.length > 0 ? (
                  <blockquote className="mt-1.5 border-l-2 border-manuscript-400 pl-2.5 text-xs italic text-ink-600">
                    “{cl.sample_quotes[0]}”
                  </blockquote>
                ) : null}
              </div>
            ))}
          </CardContent>
        </Card>
      ) : null}

      <Note tone="neutral">{data.disclaimer}</Note>
    </div>
  );
}
