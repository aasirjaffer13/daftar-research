"use client";

import * as React from "react";
import Link from "next/link";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ArrowRight,
  BookOpen,
  Lightbulb,
  MessageSquareText,
  Network,
  Search,
  SlidersHorizontal,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import { formatNumber } from "@/lib/utils";
import { PageHeader, Stat } from "@/components/PageHeader";
import { Reveal } from "@/components/Reveal";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CardSkeleton } from "@/components/ui/skeleton";
import { EmptyState, ErrorState, Note } from "@/components/ui/states";

const CHART_AXIS = { stroke: "#4E493D", fontSize: 11 } as const;
const BAR_FILL = "#84613F";

function QuickLink({
  href,
  icon: Icon,
  title,
  description,
}: {
  href: string;
  icon: React.ComponentType<{ className?: string; strokeWidth?: number }>;
  title: string;
  description: string;
}) {
  return (
    <Link
      href={href}
      className="group flex items-start gap-3 rounded-lg border border-ink-600 bg-ink-850 px-4 py-3.5 transition-colors hover:border-manuscript-500 hover:bg-ink-800"
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0 text-manuscript-300" strokeWidth={1.75} />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-paper-100">{title}</p>
        <p className="mt-0.5 text-xs leading-relaxed text-paper-500">{description}</p>
      </div>
      <ArrowRight className="mt-1 h-3.5 w-3.5 shrink-0 text-ink-500 transition-transform group-hover:translate-x-0.5 group-hover:text-manuscript-300" />
    </Link>
  );
}

const READINESS_META: Record<string, { label: string; href: string; icon: React.ComponentType<{ className?: string; strokeWidth?: number }> }> = {
  can_search: { label: "Semantic search", href: "/search", icon: Search },
  can_analyze: { label: "Paper analysis", href: "/analysis", icon: SlidersHorizontal },
  can_compare: { label: "Comparative analysis", href: "/compare", icon: BookOpen },
  can_explore_graph: { label: "Knowledge graph", href: "/graph", icon: Network },
  can_discover_gaps: { label: "Gap discovery", href: "/gaps", icon: Lightbulb },
  can_assist: { label: "Research assistant", href: "/assistant", icon: MessageSquareText },
};

export default function DashboardPage() {
  const router = useRouter();
  const { data, error, loading, reload } = useAsync((signal) => api.dashboard(), []);

  const yearData = React.useMemo(
    () => (data?.distributions.papers_by_year ?? []).map((d) => ({ ...d, year: String(d.year) })),
    [data]
  );
  const topicData = React.useMemo(() => (data?.distributions.top_topics ?? []).slice(0, 8), [data]);
  const fieldData = React.useMemo(
    () => (data?.distributions.field_coverage ?? []).map((d) => ({ ...d, field: d.field.replace(/_/g, " ") })),
    [data]
  );

  if (error) {
    return (
      <>
        <PageHeader title="Dashboard" subtitle="Your research library at a glance." />
        <ErrorState message={error} onRetry={reload} />
      </>
    );
  }

  if (loading || !data) {
    return (
      <>
        <PageHeader title="Dashboard" subtitle="Your research library at a glance." />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <CardSkeleton key={i} lines={1} />
          ))}
        </div>
        <div className="mt-5 grid gap-4 lg:grid-cols-2">
          <CardSkeleton lines={5} />
          <CardSkeleton lines={5} />
        </div>
      </>
    );
  }

  const t = data.totals;
  const coverage = t.papers > 0 ? t.embedded_chunks / Math.max(1, t.chunks) : 0;

  return (
    <>
      <PageHeader
        eyebrow="DAFTAR"
        title="Dashboard"
        subtitle="Every paper, extraction and relation in your library — computed live from the backend."
        actions={
          <Button variant="outline" size="sm" onClick={reload}>
            Refresh
          </Button>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Reveal>
          <Stat label="Papers" value={formatNumber(t.papers)} hint={`${formatNumber(t.parsed)} parsed · ${formatNumber(t.with_fulltext)} full text`} />
        </Reveal>
        <Reveal delay={0.04}>
          <Stat label="Passages indexed" value={formatNumber(t.chunks)} hint={`${formatNumber(t.embedded_chunks)} embedded (${(coverage * 100).toFixed(0)}%)`} tone="accent" />
        </Reveal>
        <Reveal delay={0.08}>
          <Stat label="Extractions" value={formatNumber(t.extractions)} hint="9-slot analysis with evidence" />
        </Reveal>
        <Reveal delay={0.12}>
          <Stat label="Graph edges" value={formatNumber(t.graph_edges)} hint={`${formatNumber(t.authors)} authors · ${formatNumber(t.topics)} topics`} />
        </Reveal>
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-5">
        <Reveal delay={0.05} className="lg:col-span-3">
          <Card className="h-full">
            <CardHeader>
              <CardTitle>Library growth by year</CardTitle>
              <CardDescription>Papers per publication year</CardDescription>
            </CardHeader>
            <CardContent className="h-56 pt-4">
              {yearData.length === 0 ? (
                <EmptyState title="No papers yet" description="Import your first paper to see the timeline." action="Open library" onAction={() => router.push("/library")} />
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={yearData} margin={{ top: 4, right: 8, left: -18, bottom: 0 }}>
                    <CartesianGrid stroke="#DCD3BE" strokeDasharray="2 4" vertical={false} />
                    <XAxis dataKey="year" tick={CHART_AXIS} tickLine={false} axisLine={{ stroke: "#C7BBA1" }} />
                    <YAxis tick={CHART_AXIS} tickLine={false} axisLine={false} allowDecimals={false} />
                    <Tooltip
                      cursor={{ fill: "rgba(132, 97, 63, 0.08)" }}
                      contentStyle={{
                        background: "#17150F",
                        border: "1px solid #3A362C",
                        borderRadius: 6,
                        fontSize: 12,
                        color: "#F4EFE2",
                      }}
                      formatter={(value) => [`${value} papers`, "Count"]}
                    />
                    <Bar dataKey="count" fill={BAR_FILL} radius={[3, 3, 0, 0]} maxBarSize={44} />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </CardContent>
          </Card>
        </Reveal>

        <Reveal delay={0.1} className="lg:col-span-2">
          <Card className="h-full">
            <CardHeader>
              <CardTitle>Ready when you are</CardTitle>
              <CardDescription>Features unlocked by the current library</CardDescription>
            </CardHeader>
            <CardContent className="space-y-2 pt-4">
              {Object.entries(data.readiness).map(([key, ready]) => {
                const meta = READINESS_META[key];
                if (!meta) return null;
                const Icon = meta.icon;
                return (
                  <Link
                    key={key}
                    href={meta.href}
                    className="flex items-center gap-2.5 rounded-md border border-transparent px-2.5 py-2 transition-colors hover:border-ink-600 hover:bg-paper-200/60"
                  >
                    <Icon className="h-3.5 w-3.5 text-manuscript-500" strokeWidth={1.75} />
                    <span className="flex-1 text-sm text-ink-800">{meta.label}</span>
                    <Badge tone={ready ? "sage" : "neutral"}>{ready ? "ready" : "needs papers"}</Badge>
                  </Link>
                );
              })}
            </CardContent>
          </Card>
        </Reveal>
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Reveal delay={0.06}>
          <Card className="h-full">
            <CardHeader>
              <CardTitle>Top topics</CardTitle>
              <CardDescription>Most frequent topics across the library</CardDescription>
            </CardHeader>
            <CardContent className="h-60 pt-4">
              {topicData.length === 0 ? (
                <div className="flex h-full items-center justify-center text-sm text-ink-500">No topics yet.</div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={topicData} layout="vertical" margin={{ top: 0, right: 12, left: 42, bottom: 0 }}>
                    <CartesianGrid stroke="#DCD3BE" strokeDasharray="2 4" horizontal={false} />
                    <XAxis type="number" tick={CHART_AXIS} tickLine={false} axisLine={{ stroke: "#C7BBA1" }} allowDecimals={false} />
                    <YAxis type="category" dataKey="label" tick={{ ...CHART_AXIS, fontSize: 10 }} tickLine={false} axisLine={false} width={80} />
                    <Tooltip
                      cursor={{ fill: "rgba(132, 97, 63, 0.08)" }}
                      contentStyle={{
                        background: "#17150F",
                        border: "1px solid #3A362C",
                        borderRadius: 6,
                        fontSize: 12,
                        color: "#F4EFE2",
                      }}
                      formatter={(value) => [`${value} mentions`, "Count"]}
                    />
                    <Bar dataKey="count" fill={BAR_FILL} radius={[0, 3, 3, 0]} maxBarSize={16} />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </CardContent>
          </Card>
        </Reveal>

        <Reveal delay={0.1}>
          <Card className="h-full">
            <CardHeader>
              <CardTitle>Analysis coverage</CardTitle>
              <CardDescription>Extracted items per field, and how many papers contribute</CardDescription>
            </CardHeader>
            <CardContent className="h-60 pt-4">
              {fieldData.length === 0 ? (
                <div className="flex h-full items-center justify-center text-sm text-ink-500">No extractions yet.</div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={fieldData} layout="vertical" margin={{ top: 0, right: 12, left: 42, bottom: 0 }}>
                    <CartesianGrid stroke="#DCD3BE" strokeDasharray="2 4" horizontal={false} />
                    <XAxis type="number" tick={CHART_AXIS} tickLine={false} axisLine={{ stroke: "#C7BBA1" }} allowDecimals={false} />
                    <YAxis type="category" dataKey="field" tick={{ ...CHART_AXIS, fontSize: 10 }} tickLine={false} axisLine={false} width={92} />
                    <Tooltip
                      cursor={{ fill: "rgba(132, 97, 63, 0.08)" }}
                      contentStyle={{
                        background: "#17150F",
                        border: "1px solid #3A362C",
                        borderRadius: 6,
                        fontSize: 12,
                        color: "#F4EFE2",
                      }}
                      formatter={(value) => [`${value} items`, "Extracted"]}
                    />
                    <Bar dataKey="count" fill={BAR_FILL} radius={[0, 3, 3, 0]} maxBarSize={16}>
                      {fieldData.map((_, i) => (
                        <Cell key={i} fill={i % 2 === 0 ? "#84613F" : "#9A7550"} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              )}
            </CardContent>
          </Card>
        </Reveal>
      </div>

      <Reveal delay={0.12} className="mt-5">
        <Card>
          <CardHeader className="flex-row items-center justify-between">
            <div>
              <CardTitle>Recently added</CardTitle>
              <CardDescription>Latest papers in the library</CardDescription>
            </div>
            <Button variant="ghost" size="sm" onClick={() => router.push("/library")}>
              View library
            </Button>
          </CardHeader>
          <CardContent className="pt-4">
            {data.recent_papers.length === 0 ? (
              <EmptyState
                title="Your library is empty"
                description="Import a PDF, DOI, arXiv identifier or URL to begin."
                action="Import papers"
                onAction={() => {
                  router.push("/library");
                }}
                icon={<BookOpen className="h-6 w-6" />}
              />
            ) : (
              <ul className="divide-y divide-paper-200">
                {data.recent_papers.slice(0, 6).map((p) => (
                  <li key={p.id}>
                    <Link
                      href={`/explorer?id=${p.id}`}
                      className="group flex items-baseline gap-3 px-1 py-2.5 transition-colors hover:bg-paper-200/50"
                    >
                      <span className="w-8 shrink-0 text-2xs tabular-nums text-ink-500">#{p.id}</span>
                      <span className="min-w-0 flex-1 truncate font-medium text-ink-900 group-hover:text-manuscript-600">
                        {p.title}
                      </span>
                      <span className="hidden shrink-0 text-2xs text-ink-500 sm:block">
                        {p.year ?? "n.d."} · {p.venue ?? p.source ?? "—"}
                      </span>
                      <Badge tone={p.has_fulltext ? "sage" : "neutral"}>
                        {p.has_fulltext ? "full text" : p.parse_status ?? "metadata"}
                      </Badge>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            {data.distributions.embedding_models.length > 0 ? (
              <Note className="mt-4" tone="neutral">
                Embeddings:{" "}
                {data.distributions.embedding_models.map((m) => (
                  <span key={m.model} className="font-mono text-xs text-paper-200">
                    {m.model} ({formatNumber(m.count)}){" "}
                  </span>
                ))}
                — reindex from Settings if you change models.
              </Note>
            ) : null}
          </CardContent>
        </Card>
      </Reveal>
    </>
  );
}
