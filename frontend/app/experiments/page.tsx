"use client";

import * as React from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { FlaskConical } from "lucide-react";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import { formatDateTime, formatNumber } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { EmptyState, ErrorState, Note } from "@/components/ui/states";
import { Skeleton } from "@/components/ui/skeleton";
import type { ExperimentSummary, ExperimentSystem } from "@/lib/types";

const CHART_AXIS = { stroke: "#4E493D", fontSize: 10 } as const;
const SERIES_COLORS = ["#84613F", "#B0663A", "#64714E", "#9A552D", "#543D28", "#A99B7E", "#C7BBA1"];
const TOOLTIP_STYLE = {
  background: "#17150F",
  border: "1px solid #3A362C",
  borderRadius: 6,
  fontSize: 12,
  color: "#F4EFE2",
} as const;

function friendlyName(name: string): string {
  const map: Record<string, string> = {
    bm25: "BM25",
    dense_minilm: "MiniLM",
    dense_bge_small: "BGE-small",
    dense_scibert: "SciBERT",
    hybrid_rrf: "Hybrid RRF",
    hybrid_rrf_rerank: "Hybrid + rerank",
    ner_methods: "Methods",
    ner_datasets: "Datasets",
    ner_metrics: "Metrics",
    ner_all: "All fields",
    limitation_detector_baseline: "Limitation (baseline)",
    limitation_detector: "Limitation (current)",
  };
  return map[name] ?? name;
}

export default function ExperimentsPage() {
  const [selectedStem, setSelectedStem] = React.useState<string | null>(null);
  const list = useAsync((signal) => api.experiments(), []);
  const firstStem = list.data?.experiments[0]?.stem ?? null;
  const activeStem = selectedStem ?? firstStem;
  // Fetching with an empty stem would hit the collection endpoint and hand back
  // a list-shaped payload, so wait until we know which experiment to load.
  const detail = useAsync(
    (signal) => (activeStem ? api.experiment(activeStem, signal) : Promise.resolve(null)),
    [activeStem]
  );

  if (list.error) {
    return (
      <>
        <PageHeader eyebrow="System" title="Experiment Dashboard" subtitle="Measured retrieval and extraction results from experiments/." />
        <ErrorState message={list.error} onRetry={list.reload} />
      </>
    );
  }

  if (list.loading && !list.data) {
    return (
      <>
        <PageHeader eyebrow="System" title="Experiment Dashboard" subtitle="Measured retrieval and extraction results from experiments/." />
        <div className="surface h-64 animate-pulse" />
      </>
    );
  }

  const experiments = list.data?.experiments ?? [];

  if (experiments.length === 0) {
    return (
      <>
        <PageHeader eyebrow="System" title="Experiment Dashboard" subtitle="Measured retrieval and extraction results from experiments/." />
        <EmptyState
          title="No experiment results yet"
          description="Run python experiments/retrieval_benchmark.py and python experiments/extraction_eval.py to populate this dashboard with real measurements."
            icon={<FlaskConical className="h-6 w-6" />}
          action="Refresh"
          onAction={list.reload}
        />
      </>
    );
  }

  return (
    <>
      <PageHeader
        eyebrow="System"
        title="Experiment Dashboard"
        subtitle="Every number on this page was measured on this machine by the scripts in experiments/ — nothing here is estimated or copied from papers."
      />

      <div className="mb-4 flex flex-wrap gap-2">
        {experiments.map((e) => (
          <button
            key={e.stem}
            onClick={() => setSelectedStem(e.stem)}
            className={
              activeStem === e.stem
                ? "rounded-md border border-manuscript-400 bg-manuscript-600/20 px-3 py-1.5 text-xs font-medium text-paper-50"
                : "rounded-md border border-ink-600 px-3 py-1.5 text-xs text-paper-300 hover:border-ink-500"
            }
          >
            {e.stem}
            <span className="ml-1.5 text-2xs text-ink-500">{e.system_count} systems</span>
          </button>
        ))}
      </div>

      {detail.loading && !detail.data ? (
        <div className="surface h-96 animate-pulse" />
      ) : null}

      {detail.error ? <ErrorState message={detail.error} onRetry={detail.reload} /> : null}

      {detail.data ? <ExperimentDetail summary={detail.data.summary} reportMarkdown={detail.data.report_markdown} /> : null}
    </>
  );
}

function ExperimentDetail({
  summary,
  reportMarkdown,
}: {
  summary: ExperimentSummary;
  reportMarkdown: string | null;
}) {
  const [showReport, setShowReport] = React.useState(false);
  const systems = summary.systems as unknown as ExperimentSystem[];
  const retrieval = systems.some((s) => "nDCG@10" in s.metrics || "Recall@10" in s.metrics);
  const extraction = !retrieval && systems.some((s) => "precision" in s.metrics);

  // Recharts-friendly rows: one row per system, series = metric.
  const chartRows = systems.map((s) => ({
    name: friendlyName(s.name),
    ...Object.fromEntries(Object.entries(s.metrics).filter(([, v]) => typeof v === "number" && v <= 1.5)),
  }));
  const metricKeys = retrieval
    ? ["nDCG@10", "Recall@10", "Recall@50", "MRR", "P@10"].filter((k) => systems.some((s) => k in s.metrics))
    : ["precision", "recall", "f1"].filter((k) => systems.some((s) => k in s.metrics));

  const ks = (summary.dataset as { ks_evaluated?: number[] }).ks_evaluated ?? [];
  const recallKeys = ks.map((k) => `Recall@${k}`).filter((k) => systems.some((s) => k in s.metrics));

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <CardTitle>{summary.title}</CardTitle>
              <CardDescription>
                {formatDateTime(summary.generated_at)} · {(summary.dataset as { name?: string }).name ?? ""}
              </CardDescription>
            </div>
            <Badge tone="sage">{systems.length} systems measured</Badge>
          </div>
        </CardHeader>
        <CardContent>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {summary.headline_metrics.slice(0, 4).map((h) => (
              <div key={h.metric} className="rounded-md border border-paper-300 bg-paper-50 px-3.5 py-3">
                <p className="text-2xs uppercase tracking-wide text-ink-500">Best {h.label ?? h.metric}</p>
                <p className="mt-0.5 font-serif text-xl font-semibold tabular-nums text-ink-900">
                  {typeof h.best_value === "number" ? h.best_value.toFixed(3) : h.best_value}
                </p>
                <p className="mt-0.5 line-clamp-1 text-2xs text-ink-500">{h.best_label}</p>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {metricKeys.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>{retrieval ? "Retrieval quality" : "Extraction quality (P / R / F1)"}</CardTitle>
            <CardDescription>
              {retrieval
                ? "Higher is better. P@10 looks small because SciFact has ~1 relevant doc per query."
                : "Precision, recall and F1 against gold annotations; see the report for what the numbers mean."}
            </CardDescription>
          </CardHeader>
          <CardContent className="h-72 pt-4">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartRows} margin={{ top: 4, right: 8, left: -14, bottom: 0 }}>
                <CartesianGrid stroke="#DCD3BE" strokeDasharray="2 4" vertical={false} />
                <XAxis dataKey="name" tick={CHART_AXIS} tickLine={false} axisLine={{ stroke: "#C7BBA1" }} />
                <YAxis tick={CHART_AXIS} tickLine={false} axisLine={false} domain={[0, 1]} />
                <Tooltip cursor={{ fill: "rgba(132, 97, 63, 0.08)" }} contentStyle={TOOLTIP_STYLE} />
                <Legend wrapperStyle={{ fontSize: 11, color: "#4E493D" }} />
                {metricKeys.map((k, i) => (
                  <Bar key={k} dataKey={k} fill={SERIES_COLORS[i % SERIES_COLORS.length]} radius={[2, 2, 0, 0]} maxBarSize={26} />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      ) : null}

      {recallKeys.length > 1 ? (
        <Card>
          <CardHeader>
            <CardTitle>Recall by depth</CardTitle>
            <CardDescription>Recall@K across cut-offs for each system</CardDescription>
          </CardHeader>
          <CardContent className="h-60 pt-4">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart
                data={recallKeys.map((k) => ({
                  k: k.replace("Recall@", "@"),
                  ...Object.fromEntries(systems.filter((s) => k in s.metrics).map((s) => [friendlyName(s.name), s.metrics[k]])),
                }))}
                margin={{ top: 4, right: 8, left: -14, bottom: 0 }}
              >
                <CartesianGrid stroke="#DCD3BE" strokeDasharray="2 4" vertical={false} />
                <XAxis dataKey="k" tick={CHART_AXIS} tickLine={false} axisLine={{ stroke: "#C7BBA1" }} />
                <YAxis tick={CHART_AXIS} tickLine={false} axisLine={false} domain={[0, 1]} />
                <Tooltip contentStyle={TOOLTIP_STYLE} />
                <Legend wrapperStyle={{ fontSize: 11, color: "#4E493D" }} />
                {systems
                  .filter((s) => recallKeys.some((k) => k in s.metrics))
                  .map((s, i) => (
                    <Line
                      key={s.name}
                      type="monotone"
                      dataKey={friendlyName(s.name)}
                      stroke={SERIES_COLORS[i % SERIES_COLORS.length]}
                      strokeWidth={1.8}
                      dot={{ r: 2.5 }}
                    />
                  ))}
              </LineChart>
            </ResponsiveContainer>
          </CardContent>
        </Card>
      ) : null}

      {extraction ? (
        <Card>
          <CardHeader>
            <CardTitle>Per-field extraction detail</CardTitle>
            <CardDescription>Exact counts behind the P / R / F1 bars</CardDescription>
          </CardHeader>
          <CardContent>
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-paper-300 text-left text-2xs uppercase tracking-wide text-ink-500">
                  <th className="py-1.5 pr-3">System</th>
                  <th className="py-1.5 pr-3">Precision</th>
                  <th className="py-1.5 pr-3">Recall</th>
                  <th className="py-1.5 pr-3">F1</th>
                  <th className="py-1.5 pr-3">TP / FP / FN</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-paper-200">
                {systems.map((s) => (
                  <tr key={s.name}>
                    <td className="py-2 pr-3 font-medium text-ink-900">{friendlyName(s.name)}</td>
                    <td className="py-2 pr-3 tabular-nums">{(s.metrics.precision ?? 0).toFixed(3)}</td>
                    <td className="py-2 pr-3 tabular-nums">{(s.metrics.recall ?? 0).toFixed(3)}</td>
                    <td className="py-2 pr-3 tabular-nums">{(s.metrics.f1 ?? 0).toFixed(3)}</td>
                    <td className="py-2 pr-3 tabular-nums text-ink-500">
                      {formatNumber(s.metrics.tp ?? 0)} / {formatNumber(s.metrics.fp ?? 0)} / {formatNumber(s.metrics.fn ?? 0)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Findings from this run</CardTitle>
          <CardDescription>Computed from the measurements, not editorialised</CardDescription>
        </CardHeader>
        <CardContent>
          <ul className="list-disc space-y-1.5 pl-4 text-sm leading-relaxed text-ink-700">
            {summary.findings.map((f, i) => (
              <li key={i}>{f}</li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Environment</CardTitle>
          <CardDescription>The exact hardware and package versions these numbers were produced with</CardDescription>
        </CardHeader>
        <CardContent>
          <pre className="overflow-x-auto rounded-md bg-ink-950 p-3 font-mono text-2xs leading-relaxed text-paper-200">
            {JSON.stringify(summary.environment, null, 2)}
          </pre>
        </CardContent>
      </Card>

      <Note tone="neutral" title="Reproduce these numbers">
        The scripts, configs and gold data live in <code className="font-mono">experiments/</code> — run them
        yourself; results regenerate with your hardware recorded.
      </Note>

      <div>
        <button
          onClick={() => setShowReport((v) => !v)}
          className="mb-2 text-sm font-medium text-manuscript-300 underline underline-offset-2 hover:text-manuscript-400"
        >
          {showReport ? "Hide" : "Show"} full written report
        </button>
        {showReport && reportMarkdown ? (
          <div className="surface max-h-[560px] overflow-y-auto p-5">
            <div className="prose-daftar max-w-none text-sm text-paper-200">
              {reportMarkdown.split("\n").map((line, i) => {
                if (line.startsWith("### ")) return <h3 key={i} className="font-serif font-semibold">{line.slice(4)}</h3>;
                if (line.startsWith("## ")) return <h2 key={i} className="font-serif text-base font-semibold">{line.slice(3)}</h2>;
                if (line.startsWith("# ")) return <h1 key={i} className="font-serif text-lg font-semibold">{line.slice(2)}</h1>;
                if (line.startsWith("|")) return <p key={i} className="font-mono text-2xs">{line}</p>;
                if (line.startsWith("- ")) return <p key={i} className="ml-3">• {line.slice(2)}</p>;
                if (line.trim() === "") return <div key={i} className="h-2" />;
                return <p key={i}>{line}</p>;
              })}
            </div>
          </div>
        ) : null}
        {showReport && !reportMarkdown ? (
          <p className="text-sm italic text-paper-500">The report file is not available next to the results JSON.</p>
        ) : null}
      </div>
    </div>
  );
}
