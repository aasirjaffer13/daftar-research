"use client";

import * as React from "react";
import { Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { GitBranch, RefreshCw } from "lucide-react";
import { api } from "@/lib/api";
import { useAction, useAsync } from "@/lib/hooks";
import { formatNumber } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { EmptyState, ErrorState, Note } from "@/components/ui/states";
import type { CitationLink } from "@/lib/types";

export default function CitationsPage() {
  return (
    <Suspense fallback={<div className="surface h-40 animate-pulse" />}>
      <CitationsContent />
    </Suspense>
  );
}

function CitationsContent() {
  const params = useSearchParams();
  const initialId = params.get("id");
  const [paperId, setPaperId] = React.useState<number | null>(initialId ? Number(initialId) : null);
  const [useExternal, setUseExternal] = React.useState(false);

  const papers = useAsync((signal) => api.listPapers({ page_size: 300, sort: "citations" }, signal), []);
  const citations = useAsync(
    (signal) =>
      paperId
        ? api.citations(paperId, { external: useExternal }, signal)
        : Promise.reject(new Error("Select a paper")),
    [paperId, useExternal]
  );
  const related = useAsync(
    (signal) => (paperId ? api.related(paperId, 8, ).catch(() => null) : Promise.resolve(null)),
    [paperId]
  );

  const refreshAction = useAction(async () => {
    if (!paperId) return;
    await api.citations(paperId, { refresh: true, external: useExternal });
  });

  const eligible = papers.data?.items ?? [];

  if (!paperId) {
    return (
      <>
        <PageHeader
          eyebrow="Intelligence"
          title="Citation Explorer"
          subtitle="References and citations for each paper — local links inside your library, plus optional live lookup through OpenAlex or Semantic Scholar."
        />
        {eligible.length === 0 ? (
          <EmptyState
            title="No papers yet"
            description="Import papers to explore their citation networks."
            action="Open library"
            onAction={() => {
              window.location.assign("/library");
            }}
            icon={<GitBranch className="h-6 w-6" />}
          />
        ) : (
          <div className="surface p-4">
            <p className="mb-3 text-xs text-ink-500">Choose a paper:</p>
            <ul className="max-h-96 divide-y divide-paper-200 overflow-y-auto">
              {eligible.map((p) => (
                <li key={p.id}>
                  <button
                    onClick={() => setPaperId(p.id)}
                    className="flex w-full items-baseline gap-2 px-1 py-2 text-left hover:text-manuscript-600"
                  >
                    <span className="text-2xs tabular-nums text-ink-500">#{p.id}</span>
                    <span className="min-w-0 flex-1 truncate text-sm text-ink-800">{p.title}</span>
                    {p.citation_count ? (
                      <span className="shrink-0 text-2xs text-ink-500">{formatNumber(p.citation_count)} citations</span>
                    ) : null}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </>
    );
  }

  const data = citations.data;

  return (
    <>
      <PageHeader
        eyebrow={`Paper #${paperId}`}
        title="Citation Explorer"
        subtitle={data ? data.paper.title : "Loading…"}
        actions={
          <>
            <Select value={String(paperId)} onChange={(e) => setPaperId(Number(e.target.value))} className="w-72">
              {eligible.map((p) => (
                <option key={p.id} value={p.id}>
                  #{p.id} — {p.title.length > 60 ? `${p.title.slice(0, 60)}…` : p.title}
                </option>
              ))}
            </Select>
            <label className="flex cursor-pointer items-center gap-2 text-xs text-ink-500" title="Query OpenAlex / Semantic Scholar for this paper's references and citations">
              <input
                type="checkbox"
                checked={useExternal}
                onChange={(e) => setUseExternal(e.target.checked)}
                className="h-3.5 w-3.5 accent-manuscript-500"
              />
              External lookup
            </label>
            <Button variant="outline" size="sm" disabled={refreshAction.pending} onClick={() => void refreshAction.run().then(() => citations.reload())}>
              <RefreshCw className="h-3.5 w-3.5" /> {refreshAction.pending ? "Refreshing…" : "Refresh"}
            </Button>
          </>
        }
      />

      {citations.error ? <ErrorState message={citations.error} onRetry={citations.reload} /> : null}
      {citations.loading && !data ? <div className="surface h-64 animate-pulse" /> : null}

      {data ? (
        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-4">
            {[
              { label: "References", value: data.counts.references },
              { label: "Cited by (known)", value: data.counts.cited_by },
              { label: "In-library refs", value: data.counts.library_cited },
              { label: "In-library citing", value: data.counts.library_citing },
            ].map((s) => (
              <div key={s.label} className="surface px-4 py-3">
                <p className="text-2xs uppercase tracking-wide text-ink-500">{s.label}</p>
                <p className="mt-0.5 font-serif text-xl font-semibold tabular-nums text-ink-900">{formatNumber(s.value)}</p>
              </div>
            ))}
          </div>

          {data.providers_used.length > 0 ? (
            <Note tone="neutral">
              External data from: {data.providers_used.join(", ")}. Reference titles come from the paper’s own
              bibliography where available, and from the external provider otherwise.
            </Note>
          ) : (
            <Note tone="neutral">
              Showing library-internal links only. Turn on “External lookup” to query OpenAlex / Semantic Scholar.
            </Note>
          )}

          {data.warnings.length > 0 ? (
            <Note tone="warn" title="Notes">
              {data.warnings.join(" · ")}
            </Note>
          ) : null}

          <div className="grid gap-5 lg:grid-cols-2">
            <CitationList title="References" subtitle="Papers this work cites" items={data.references} emptyNote="No references parsed or fetched for this paper." />
            <CitationList title="Cited by" subtitle="Papers citing this work (that DAFTAR knows about)" items={data.cited_by} emptyNote="No citing papers found yet — enable external lookup for live data." />
          </div>

          {related.data && related.data.related.length > 0 ? (
            <Card>
              <CardHeader>
                <CardTitle>Related in your library</CardTitle>
                <CardDescription>Nearest papers by shared concepts</CardDescription>
              </CardHeader>
              <CardContent>
                <ul className="divide-y divide-paper-200">
                  {related.data.related.map((r) => (
                    <li key={r.paper_id} className="flex items-center gap-3 py-2">
                      <Link href={`/explorer?id=${r.paper_id}`} className="min-w-0 flex-1 truncate text-sm text-ink-800 hover:text-manuscript-600">
                        {r.title}
                      </Link>
                      <span className="shrink-0 font-mono text-2xs text-ink-500">{r.score.toFixed(2)}</span>
                      <span className="hidden shrink-0 text-2xs text-ink-500 sm:block">{r.reasons.slice(0, 2).join(" · ")}</span>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ) : null}
        </div>
      ) : null}
    </>
  );
}

function CitationList({
  title,
  subtitle,
  items,
  emptyNote,
}: {
  title: string;
  subtitle: string;
  items: CitationLink[];
  emptyNote: string;
}) {
  return (
    <Card className="h-fit">
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{subtitle}</CardDescription>
      </CardHeader>
      <CardContent>
        {items.length === 0 ? (
          <p className="text-sm italic text-ink-500">{emptyNote}</p>
        ) : (
          <ul className="max-h-[420px] divide-y divide-paper-200 overflow-y-auto">
            {items.map((c, i) => (
              <li key={i} className="flex items-start gap-2 py-2.5">
                <div className="min-w-0 flex-1">
                  {c.library_paper_id || c.paper_id ? (
                    <Link
                      href={`/explorer?id=${c.library_paper_id ?? c.paper_id}`}
                      className="text-sm font-medium text-ink-900 hover:text-manuscript-600"
                    >
                      {c.title}
                    </Link>
                  ) : c.url ? (
                    <a href={c.url} target="_blank" rel="noreferrer" className="text-sm text-ink-800 hover:text-manuscript-600">
                      {c.title} ↗
                    </a>
                  ) : (
                    <span className="text-sm text-ink-800">{c.title}</span>
                  )}
                  <p className="mt-0.5 text-2xs text-ink-500">
                    {[
                      c.authors && c.authors.length > 0 ? c.authors.slice(0, 2).join(", ") : null,
                      c.year,
                      c.venue,
                      c.provider,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                </div>
                {c.in_library ? <Badge tone="sage">in library</Badge> : null}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
