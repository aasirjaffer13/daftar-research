"use client";

import * as React from "react";
import Link from "next/link";
import { Columns3 } from "lucide-react";
import { api } from "@/lib/api";
import { useAction, useAsync } from "@/lib/hooks";
import { fieldLabel, verdictLabel } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, Note } from "@/components/ui/states";
import { Skeleton } from "@/components/ui/skeleton";
import { TBody, TD, TH, THead, TR, Table } from "@/components/ui/table";
import type { CompareResponse } from "@/lib/types";

const VERDICT_TONE: Record<string, "sage" | "brown" | "rust" | "neutral"> = {
  comparable: "sage",
  partially_comparable: "brown",
  not_comparable: "rust",
};

export default function ComparePage() {
  const [selected, setSelected] = React.useState<Set<number>>(new Set());
  const papers = useAsync((signal) => api.listPapers({ page_size: 300, sort: "recent" }, signal), []);

  const compare = useAction(async (): Promise<CompareResponse> => {
    const ids = Array.from(selected);
    if (ids.length < 2) throw new Error("Select at least two papers (and at most eight).");
    if (ids.length > 8) throw new Error("Compare at most eight papers at a time.");
    return api.compare({ paper_ids: ids });
  });

  const eligible = (papers.data?.items ?? []).filter((p) => p.has_fulltext);

  const toggle = (id: number) =>
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const data = compare.data;

  return (
    <>
      <PageHeader
        eyebrow="Analysis"
        title="Comparative Analysis"
        subtitle="Put papers side by side across the nine slots. DAFTAR refuses to over-claim: papers are marked comparable only when they share datasets or metrics, and disagreements are shown as evidence-backed conflicts, not verdicts."
        actions={
          <Button onClick={() => void compare.run()} disabled={selected.size < 2 || compare.pending}>
            {compare.pending ? "Comparing…" : `Compare ${selected.size} paper${selected.size === 1 ? "" : "s"}`}
          </Button>
        }
      />

      {papers.loading ? (
        <div className="surface space-y-2 p-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-8 w-full bg-paper-200" />
          ))}
        </div>
      ) : null}

      {eligible.length < 2 && !papers.loading ? (
        <EmptyState
          title="Need at least two parsed papers"
          description="Comparative analysis aligns extracted slots across papers, so both must have full text."
          action="Open library"
          onAction={() => {
            window.location.assign("/library");
          }}
          icon={<Columns3 className="h-6 w-6" />}
        />
      ) : null}

      {eligible.length >= 2 ? (
        <div className="surface mb-5 p-4">
          <p className="mb-2.5 text-xs text-ink-500">Select papers to compare ({selected.size} selected):</p>
          <ul className="grid max-h-72 gap-1 overflow-y-auto sm:grid-cols-2">
            {eligible.map((p) => (
              <li key={p.id}>
                <label className="flex cursor-pointer items-start gap-2 rounded-md px-2 py-1.5 hover:bg-paper-200/60">
                  <input
                    type="checkbox"
                    checked={selected.has(p.id)}
                    onChange={() => toggle(p.id)}
                    className="mt-0.5 h-3.5 w-3.5 shrink-0 accent-manuscript-500"
                  />
                  <span className="min-w-0 flex-1 truncate text-sm text-ink-800">
                    <span className="mr-1.5 text-2xs tabular-nums text-ink-500">#{p.id}</span>
                    {p.title}
                  </span>
                </label>
              </li>
            ))}
          </ul>
          {compare.error ? <p className="mt-2 text-sm text-rust-600">{compare.error}</p> : null}
        </div>
      ) : null}

      {data ? (
        <div className="space-y-5">
          {/* Comparability verdicts */}
          <Card>
            <CardHeader>
              <CardTitle>Comparability</CardTitle>
              <CardDescription>Whether these papers can be honestly compared, and why</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {data.comparability.map((v, i) => (
                <div key={i} className="rounded-md border border-paper-300 bg-paper-50 px-4 py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={VERDICT_TONE[v.verdict] ?? "neutral"}>{verdictLabel(v.verdict)}</Badge>
                    <span className="text-xs text-ink-500">
                      {v.paper_titles.map((t) => (t.length > 40 ? `${t.slice(0, 40)}…` : t)).join(" · ")}
                    </span>
                  </div>
                  <ul className="mt-2 space-y-1 text-sm text-ink-700">
                    {v.reasons.map((r, j) => (
                      <li key={j}>— {r}</li>
                    ))}
                  </ul>
                  {v.shared_datasets.length > 0 || v.shared_metrics.length > 0 ? (
                    <div className="mt-2 flex flex-wrap gap-1">
                      {v.shared_datasets.map((d) => (
                        <Badge key={d} tone="sage">dataset: {d}</Badge>
                      ))}
                      {v.shared_metrics.map((m) => (
                        <Badge key={m} tone="brown">metric: {m}</Badge>
                      ))}
                    </div>
                  ) : null}
                </div>
              ))}
            </CardContent>
          </Card>

          {/* Conflicts */}
          {data.conflicts.length > 0 ? (
            <Card>
              <CardHeader>
                <CardTitle>Possible conflicts</CardTitle>
                <CardDescription>
                  Flagged by a directional-wording heuristic — always verify against the quotes
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {data.conflicts.map((c, i) => (
                  <div key={i} className="rounded-md border border-rust-400/40 bg-rust-400/10 px-4 py-3">
                    <p className="text-xs uppercase tracking-wide text-rust-600">{fieldLabel(String(c.dimension ?? c.field ?? ""))}</p>
                    <p className="mt-1 text-sm text-ink-800">{String(c.description ?? "")}</p>
                    {Array.isArray(c.evidence) ? (
                      <div className="mt-2 space-y-1.5">
                        {c.evidence.map((e, j) => (
                          <blockquote key={j} className="border-l-2 border-rust-400 pl-2.5 text-xs italic text-ink-600">
                            “{e.quote}” — paper #{e.paper_id}
                          </blockquote>
                        ))}
                      </div>
                    ) : null}
                  </div>
                ))}
              </CardContent>
            </Card>
          ) : (
            <Note tone="good">No conflicting claims detected across the selected papers.</Note>
          )}

          {/* Timeline */}
          {data.trends.timeline.length > 0 ? (
            <Card>
              <CardHeader>
                <CardTitle>Chronology</CardTitle>
                <CardDescription>Selected papers by publication year</CardDescription>
              </CardHeader>
              <CardContent>
                <div className="flex flex-wrap items-end gap-4">
                  {data.trends.timeline.map((t) => (
                    <div key={t.year} className="flex flex-col items-center gap-1">
                      <Badge tone="ink">{t.year}</Badge>
                      <div className="flex flex-col items-center gap-0.5">
                        {t.paper_titles.map((title, i) => (
                          <Link
                            key={i}
                            href={`/explorer?id=${t.paper_ids[i]}`}
                            title={title}
                            className="block h-2 w-8 rounded-sm bg-manuscript-500 hover:bg-manuscript-400"
                          />
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
                <p className="mt-3 text-xs text-ink-500">Each bar is a paper; hover for the title, click to open it.</p>
              </CardContent>
            </Card>
          ) : null}

          {/* Method co-occurrence matrix */}
          {data.matrices.methods && data.matrices.methods.length > 0 ? (
            <Card>
              <CardHeader>
                <CardTitle>Method matrix</CardTitle>
                <CardDescription>Which methods each selected paper uses</CardDescription>
              </CardHeader>
              <CardContent>
                <Table>
                  <THead>
                    <TR>
                      <TH>Method</TH>
                      {data.papers.map((p) => (
                        <TH key={p.id} title={p.title}>
                          #{p.id}
                        </TH>
                      ))}
                    </TR>
                  </THead>
                  <TBody>
                    {data.matrices.methods.slice(0, 24).map((m) => (
                      <TR key={m.name}>
                        <TD className="font-medium">{m.name}</TD>
                        {data.papers.map((p) => (
                          <TD key={p.id} className="text-center">
                            {m.by_paper[String(p.id)] ? (
                              <span className="text-sage-600">●</span>
                            ) : (
                              <span className="text-paper-400">—</span>
                            )}
                          </TD>
                        ))}
                      </TR>
                    ))}
                  </TBody>
                </Table>
                <p className="mt-2 text-2xs text-ink-500">
                  Showing top {Math.min(24, data.matrices.methods.length)} of {data.matrices.methods.length} methods.
                </p>
              </CardContent>
            </Card>
          ) : null}

          {/* Shared concepts */}
          <Card>
            <CardHeader>
              <CardTitle>Shared vs distinct</CardTitle>
              <CardDescription>Concepts common to every selected paper, and the per-paper totals</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-3">
              {Object.entries(data.shared).map(([key, values]) => (
                <div key={key}>
                  <p className="mb-1.5 text-2xs font-semibold uppercase tracking-wide text-ink-500">
                    Shared {fieldLabel(key)} ({values.length})
                  </p>
                  <div className="flex flex-wrap gap-1">
                    {values.length === 0 ? (
                      <span className="text-xs italic text-ink-500">none shared by all</span>
                    ) : (
                      values.slice(0, 12).map((v) => <Badge key={v} tone="brown">{v}</Badge>)
                    )}
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      ) : null}

      {!data && !compare.pending && eligible.length >= 2 ? (
        <EmptyState
          title="Select two or more papers"
          description="The comparison aligns methods, datasets, metrics and findings, checks for directional conflicts, and tells you honestly whether the comparison is meaningful."
          icon={<Columns3 className="h-6 w-6" />}
        />
      ) : null}
    </>
  );
}
