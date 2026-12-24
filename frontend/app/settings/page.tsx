"use client";

import * as React from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { useAction, useAsync } from "@/lib/hooks";
import { formatNumber } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Note, ErrorState } from "@/components/ui/states";

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-paper-200 py-2 last:border-0">
      <span className="text-xs text-ink-500">{label}</span>
      <span className="min-w-0 truncate text-right text-sm font-medium text-ink-900">{value}</span>
    </div>
  );
}

export default function SettingsPage() {
  const meta = useAsync((signal) => api.meta(), []);
  const [confirming, setConfirming] = React.useState(false);

  const reindexAction = useAction(async () => {
    await api.reindex();
  });

  const m = meta.data;

  return (
    <>
      <PageHeader
        eyebrow="System"
        title="Settings"
        subtitle="A live view of the backend configuration — model, device, feature availability and library state. All configuration is environment-driven (DAFTAR_* variables), never hardcoded."
      />

      {meta.error ? <ErrorState message={meta.error} onRetry={meta.reload} /> : null}

      {meta.loading && !m ? <div className="surface h-64 animate-pulse" /> : null}

      {m ? (
        <div className="grid gap-5 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Embedding model</CardTitle>
              <CardDescription>Used for dense retrieval and the semantic side of hybrid search</CardDescription>
            </CardHeader>
            <CardContent>
              <Row label="Configured" value={<span className="font-mono text-xs">{m.embedding.configured_model}</span>} />
              <Row label="Active" value={<span className="font-mono text-xs">{m.embedding.active_model}</span>} />
              <Row label="Backend setting" value={m.embedding.backend_setting} />
              <Row label="Device" value={m.embedding.device} />
              <Row
                label="CUDA"
                value={
                  m.embedding.cuda_probe_pending ? (
                    <Badge tone="neutral">probing…</Badge>
                  ) : m.embedding.cuda_available ? (
                    <Badge tone="sage">available</Badge>
                  ) : (
                    <Badge tone="neutral">CPU only</Badge>
                  )
                }
              />
              <Row label="Dimension" value={m.embedding.dim ?? "—"} />
              <Row label="Batch size / max tokens" value={`${m.embedding.batch_size} / ${m.embedding.max_seq_length}`} />
              {m.embedding.stored_models.length > 0 ? (
                <Row
                  label="Vectors stored as"
                  value={
                    <span className="font-mono text-xs">
                      {m.embedding.stored_models.map((s) => `${s.model} (${formatNumber(s.count)})`).join(", ")}
                    </span>
                  }
                />
              ) : null}
              {m.warnings.length > 0 ? (
                <Note tone="warn" className="mt-3">
                  {m.warnings.join(" · ")}
                </Note>
              ) : null}
              <div className="mt-4 flex items-center gap-2">
                <Button
                  variant={confirming ? "danger" : "outline"}
                  size="sm"
                  disabled={reindexAction.pending}
                  onClick={async () => {
                    if (!confirming) {
                      setConfirming(true);
                      setTimeout(() => setConfirming(false), 4000);
                      return;
                    }
                    setConfirming(false);
                    await reindexAction.run();
                    meta.reload();
                  }}
                >
                  {reindexAction.pending
                    ? "Re-embedding…"
                    : confirming
                      ? "Click again to confirm"
                      : "Re-embed whole library"}
                </Button>
                <span className="text-2xs text-ink-500">
                  Run this after changing DAFTAR_EMBEDDING_MODEL so stored vectors match the active model.
                </span>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Retriever and assistant</CardTitle>
              <CardDescription>Optional components that change answer quality</CardDescription>
            </CardHeader>
            <CardContent>
              <Row
                label="Cross-encoder reranker"
                value={
                  m.reranker.enabled_by_default ? (
                    <span className="flex items-center gap-1.5">
                      <Badge tone="sage">on by default</Badge>
                      <span className="font-mono text-xs">{m.reranker.model}</span>
                    </span>
                  ) : (
                    <span className="flex items-center gap-1.5">
                      <Badge tone="neutral">off</Badge>
                      <span className="font-mono text-xs">{m.reranker.model}</span>
                    </span>
                  )
                }
              />
              <Row label="LLM provider" value={m.llm.provider} />
              <Row label="LLM model" value={m.llm.model ?? "—"} />
              <Row
                label="Grounded assistant"
                value={
                  m.llm.enabled ? (
                    <Badge tone="brown">LLM synthesis enabled (citation-validated)</Badge>
                  ) : (
                    <Badge tone="sage">extractive only</Badge>
                  )
                }
              />
              <Note tone="neutral" className="mt-3">
                Without an LLM the assistant still works: it composes answers from verbatim retrieved sentences
                with citations. The LLM path is validated against citation markers and falls back to the extractive
                answer if validation fails.
              </Note>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Library state</CardTitle>
              <CardDescription>What is currently stored</CardDescription>
            </CardHeader>
            <CardContent>
              <Row label="Papers" value={formatNumber(m.counts.papers)} />
              <Row label="Passages (chunks)" value={formatNumber(m.counts.chunks)} />
              <Row label="Embedded passages" value={formatNumber(m.counts.embedded_chunks)} />
              <Row label="Extractions" value={formatNumber(m.counts.extractions)} />
              <Row label="Graph edges" value={formatNumber(m.counts.graph_edges)} />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Feature availability</CardTitle>
              <CardDescription>Detected from installed packages and configuration</CardDescription>
            </CardHeader>
            <CardContent>
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(m.features).map(([key, enabled]) => (
                  <Badge key={key} tone={enabled ? "sage" : "neutral"}>
                    {key.replace(/_/g, " ")}
                  </Badge>
                ))}
              </div>
            </CardContent>
          </Card>

          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle>Versions</CardTitle>
              <CardDescription>Backend stack, reported by the running process</CardDescription>
            </CardHeader>
            <CardContent>
              <div className="grid gap-x-8 sm:grid-cols-2">
                {Object.entries(m.versions).map(([k, v]) => (
                  <Row key={k} label={k} value={v ?? "not installed"} />
                ))}
              </div>
              <p className="mt-3 text-2xs text-ink-500">
                DAFTAR {m.version} · env {m.env}. See{" "}
                <Link className="underline" href="/experiments">
                  the experiment dashboard
                </Link>{" "}
                for measured quality of each component.
              </p>
            </CardContent>
          </Card>
        </div>
      ) : null}
    </>
  );
}
