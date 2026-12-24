"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import ReactFlow, {
  Background,
  BackgroundVariant,
  Controls,
  Edge,
  MarkerType,
  Node,
  Position,
  useEdgesState,
  useNodesState,
  type NodeMouseHandler,
} from "reactflow";
import "reactflow/dist/style.css";
import { api } from "@/lib/api";
import { useAsync, useAction } from "@/lib/hooks";
import { formatNumber, relationLabel } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label, Select } from "@/components/ui/input";
import { EmptyState, ErrorState, Note } from "@/components/ui/states";
import { Modal } from "@/components/ui/modal";
import type { GraphEdge, GraphEdgeDetail, GraphNode } from "@/lib/types";

const TYPE_COLOR: Record<string, string> = {
  paper: "#84613F",
  author: "#64714E",
  topic: "#4F5B3E",
  method: "#9A552D",
  dataset: "#B0663A",
  limitation: "#7E4524",
};
const TYPE_BG: Record<string, string> = {
  paper: "#F4EFE2",
  author: "#EDF0E4",
  topic: "#EDF0E4",
  method: "#FAF6EC",
  dataset: "#FAF6EC",
  limitation: "#F8F0EA",
};

function layout(nodes: GraphNode[], edges: GraphEdge[]): Node[] {
  // Circle layout for papers, concepts orbit their strongest paper.
  const papers = nodes.filter((n) => n.type === "paper");
  const concepts = nodes.filter((n) => n.type !== "paper");
  const R = 190 + papers.length * 14;
  const cx = 0;
  const cy = 0;
  const placed: Node[] = papers.map((p, i) => {
    const angle = (2 * Math.PI * i) / Math.max(1, papers.length) - Math.PI / 2;
    return {
      id: p.id,
      position: { x: cx + R * Math.cos(angle), y: cy + R * Math.sin(angle) },
      data: { label: p.label, type: p.type, degree: p.degree, paperId: p.paper_id },
      style: {
        background: TYPE_BG.paper,
        border: `1.5px solid ${TYPE_COLOR.paper}`,
        borderRadius: 8,
        padding: "6px 10px",
        width: 170,
        fontSize: 11,
        fontFamily: "Georgia, serif",
        color: "#22201A",
      },
    };
  });
  const paperPos = new Map(placed.map((n) => [n.id, n.position]));
  const counts = new Map<string, number>();
  for (const e of edges) {
    if (paperPos.has(e.source)) counts.set(e.target, (counts.get(e.target) ?? 0) + 1);
    if (paperPos.has(e.target)) counts.set(e.source, (counts.get(e.source) ?? 0) + 1);
  }
  const perPaper = new Map<string, GraphNode[]>();
  for (const c of concepts) {
    const best = edges
      .filter((e) => e.source === c.id || e.target === c.id)
      .map((e) => (e.source.startsWith("paper:") ? e.source : e.target))
      .filter((s) => paperPos.has(s))[0];
    const anchor = best ?? "paper:none";
    if (!perPaper.has(anchor)) perPaper.set(anchor, []);
    perPaper.get(anchor)!.push(c);
  }
  for (const [anchor, group] of perPaper) {
    const base = anchor !== "paper:none" ? paperPos.get(anchor)! : { x: 0, y: 0 };
    group.forEach((c, i) => {
      const ring = 110 + Math.floor(i / 9) * 80;
      const angle = (2 * Math.PI * (i % 9)) / 9 + (anchor.length % 7);
      placed.push({
        id: c.id,
        position: { x: base.x + ring * Math.cos(angle), y: base.y + ring * Math.sin(angle) },
        data: { label: c.label, type: c.type, degree: c.degree, paperId: c.paper_id },
        style: {
          background: TYPE_BG[c.type] ?? "#EDF0E4",
          border: `1px solid ${TYPE_COLOR[c.type] ?? "#64714E"}`,
          borderRadius: 999,
          padding: "3px 8px",
          fontSize: 10,
          color: "#22201A",
        },
      });
    });
  }
  return placed;
}

function GraphFlow({
  nodes,
  edges,
  relationLabels,
  onSelect,
}: {
  nodes: GraphNode[];
  edges: GraphEdge[];
  relationLabels: Record<string, string>;
  onSelect: (node: GraphNode) => void;
}) {
  const [rfNodes, setRfNodes, onNodesChange] = useNodesState(
    React.useMemo(() => layout(nodes, edges), [nodes, edges]) as Node[]
  );
  const [rfEdges, setRfEdges, onEdgesChange] = useEdgesState(
    React.useMemo(
      () =>
        edges.map((e) => ({
          id: e.id,
          source: e.source,
          target: e.target,
          label: relationLabel(e.relation, relationLabels),
          style: { stroke: "#C7BBA1", strokeWidth: 1 },
          labelStyle: { fill: "#6B4E33", fontSize: 8 },
          labelBgStyle: { fill: "#F4EFE2", fillOpacity: 0.8 },
          markerEnd: { type: MarkerType.ArrowClosed, color: "#A99B7E" },
          data: { edgeId: e.id },
        })) as Edge[],
      [edges, relationLabels]
    )
  );

  const handleNodeClick: NodeMouseHandler = React.useCallback(
    (_, node) => {
      const src = nodes.find((n) => n.id === node.id);
      if (src) onSelect(src);
    },
    [nodes, onSelect]
  );

  return (
    <div className="h-[560px] w-full overflow-hidden rounded-lg border border-ink-600 bg-ink-950">
      <ReactFlow
        nodes={rfNodes}
        edges={rfEdges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeClick={handleNodeClick}
        fitView
        minZoom={0.15}
        maxZoom={2}
        proOptions={{ hideAttribution: true }}
        nodeOrigin={[0.5, 0.5]}
      >
        <Background variant={BackgroundVariant.Dots} gap={26} size={1.4} color="#2C2921" />
        <Controls
          showInteractive={false}
          style={{ backgroundColor: "#17150F", borderColor: "#3A362C", borderRadius: 6 }}
        />
      </ReactFlow>
    </div>
  );
}

export default function GraphPage() {
  const router = useRouter();
  const [relation, setRelation] = React.useState("");
  const [conceptType, setConceptType] = React.useState("");
  const [query, setQuery] = React.useState("");
  const [selected, setSelected] = React.useState<GraphNode | null>(null);
  const [edgeDetail, setEdgeDetail] = React.useState<GraphEdgeDetail | null>(null);

  const graph = useAsync(
    (signal) =>
      api.graph(
        {
          relation: relation || undefined,
          concept_type: conceptType || undefined,
          q: query || undefined,
          clusters: false,
        },
        signal
      ),
    [relation, conceptType, query]
  );

  const neighborLookup = useAction(async (nodeId: string) => {
    return api.graphNeighbors(nodeId, 1);
  });

  const edgeLookup = useAction(async (edgeId: string) => {
    return api.graphEdge(edgeId);
  });

  const data = graph.data;

  return (
    <>
      <PageHeader
        eyebrow="Evidence"
        title="Knowledge Graph"
        subtitle="Papers, authors, topics, methods, datasets and limitations — every edge is backed by a quoted sentence from the corpus, not by inference."
      />

      <div className="surface mb-4 flex flex-wrap items-end gap-3 p-4">
        <div className="flex min-w-[220px] flex-1 flex-col gap-1">
          <Label>Search nodes</Label>
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Filter by label…" />
        </div>
        <div className="flex w-52 flex-col gap-1">
          <Label>Relation</Label>
          <Select value={relation} onChange={(e) => setRelation(e.target.value)}>
            <option value="">All relations</option>
            {data
              ? Object.entries(data.stats.by_relation).map(([rel, count]) => (
                  <option key={rel} value={rel}>
                    {relationLabel(rel, data.relation_labels)} ({count})
                  </option>
                ))
              : null}
          </Select>
        </div>
        <div className="flex w-44 flex-col gap-1">
          <Label>Node type</Label>
          <Select value={conceptType} onChange={(e) => setConceptType(e.target.value)}>
            <option value="">All types</option>
            {data
              ? Object.entries(data.stats.by_type).map(([t, count]) => (
                  <option key={t} value={t}>
                    {t} ({count})
                  </option>
                ))
              : null}
          </Select>
        </div>
        <div className="flex items-center gap-2 pb-0.5">
          {(["paper", "author", "topic", "method", "dataset", "limitation"] as const).map((t) => (
            <span key={t} className="flex items-center gap-1 text-2xs text-ink-500">
              <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: TYPE_COLOR[t] }} />
              {t}
            </span>
          ))}
        </div>
      </div>

      {graph.error ? <ErrorState message={graph.error} onRetry={graph.reload} /> : null}

      {graph.loading && !data ? <div className="surface h-[560px] animate-pulse" /> : null}

      {data ? (
        data.nodes.length === 0 ? (
          <EmptyState title="No nodes match" description="Clear the filters or import more papers to build the graph." />
        ) : (
          <>
            <Note tone="neutral" className="mb-3">
              {formatNumber(data.stats.nodes)} nodes · {formatNumber(data.stats.edges)} edges ·{" "}
              {formatNumber(data.stats.papers)} papers. Edges are extracted from parsed text (evidence-backed) or
              from metadata (authors, topics). Click a node to inspect it; click an edge label for its evidence.
            </Note>
            <GraphFlow nodes={data.nodes} edges={data.edges} relationLabels={data.relation_labels} onSelect={setSelected} />

            <div className="mt-5 grid gap-5 lg:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle>Most central nodes</CardTitle>
                  <CardDescription>By weighted degree in the current view</CardDescription>
                </CardHeader>
                <CardContent>
                  <ul className="divide-y divide-paper-200">
                    {data.central.slice(0, 8).map((c) => (
                      <li key={c.id} className="flex items-center gap-2 py-2">
                        <Badge tone="neutral">{c.type}</Badge>
                        <span className="min-w-0 flex-1 truncate text-sm text-ink-800">{c.label}</span>
                        <span className="font-mono text-2xs tabular-nums text-ink-500">deg {c.degree}</span>
                      </li>
                    ))}
                  </ul>
                </CardContent>
              </Card>

              <Card>
                <CardHeader>
                  <CardTitle>Clusters</CardTitle>
                  <CardDescription>Communities detected in the concept graph</CardDescription>
                </CardHeader>
                <CardContent className="space-y-2">
                  {data.clusters.length === 0 ? (
                    <p className="text-sm text-ink-500">No clusters detected in the current view.</p>
                  ) : (
                    data.clusters.slice(0, 5).map((cl) => (
                      <div key={cl.id} className="rounded-md border border-paper-300 bg-paper-50 px-3 py-2">
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-ink-900">{cl.label}</span>
                          <Badge tone="brown">{cl.size} papers</Badge>
                        </div>
                        <p className="mt-1 line-clamp-2 text-2xs text-ink-500">
                          {cl.top_concepts.map((c) => c.label).slice(0, 6).join(" · ")}
                        </p>
                      </div>
                    ))
                  )}
                </CardContent>
              </Card>
            </div>
          </>
        )
      ) : null}

      {/* Node inspector */}
      <Modal
        open={selected !== null}
        onClose={() => {
          setSelected(null);
          setEdgeDetail(null);
        }}
        title={selected ? selected.label : ""}
        description={selected ? `${selected.type} · degree ${selected.degree}` : undefined}
        footer={
          <div className="flex w-full justify-between">
            {selected && selected.paper_id ? (
              <Button variant="outline" size="sm" onClick={() => router.push(`/explorer?id=${selected.paper_id}`)}>
                Open in Paper Explorer
              </Button>
            ) : <span />}
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setSelected(null);
                setEdgeDetail(null);
              }}
            >
              Close
            </Button>
          </div>
        }
      >
        {selected ? (
          <div className="space-y-3">
            {neighborLookup.pending ? <p className="text-sm text-ink-500">Loading neighbours…</p> : null}
            {neighborLookup.data ? (
              <div>
                <p className="mb-1.5 text-2xs font-semibold uppercase tracking-wide text-ink-500">Direct connections</p>
                <ul className="max-h-56 space-y-1 overflow-y-auto">
                  {neighborLookup.data.nodes
                    .filter((n) => n.id !== selected.id)
                    .slice(0, 20)
                    .map((n) => (
                      <li key={n.id} className="flex items-center gap-2 py-1 text-sm">
                        <Badge tone="neutral">{n.type}</Badge>
                        <span className="min-w-0 flex-1 truncate text-ink-800">{n.label}</span>
                      </li>
                    ))}
                </ul>
                {neighborLookup.data.edges.length > 0 ? (
                  <details className="mt-2">
                    <summary className="cursor-pointer text-xs font-medium text-manuscript-600">
                      Edge evidence ({neighborLookup.data.edges.length})
                    </summary>
                    <ul className="mt-2 space-y-1.5">
                      {neighborLookup.data.edges.slice(0, 10).map((e) => (
                        <li key={e.id} className="text-xs text-ink-600">
                          <button
                            className="underline decoration-manuscript-300 underline-offset-2 hover:text-manuscript-600"
                            onClick={() => void edgeLookup.run(e.id).then((d) => d && setEdgeDetail(d))}
                          >
                            {relationLabel(e.relation)} — {e.evidence_quote ? "has quote" : "metadata"}
                          </button>
                          {e.evidence_quote ? (
                            <blockquote className="mt-1 border-l-2 border-manuscript-400 pl-2 italic text-ink-500">
                              “{e.evidence_quote}”
                              {e.section_title ? ` — ${e.section_title}` : ""}
                              {e.page !== null ? `, p.${e.page}` : ""}
                            </blockquote>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  </details>
                ) : null}
              </div>
            ) : null}
            {selected.paper_id ? (
              <Link href={`/explorer?id=${selected.paper_id}`} className="text-sm text-manuscript-600 underline underline-offset-2">
                View this paper’s full text →
              </Link>
            ) : null}
          </div>
        ) : null}
      </Modal>

      {/* Edge evidence modal */}
      <Modal
        open={edgeDetail !== null}
        onClose={() => setEdgeDetail(null)}
        title="Edge evidence"
        description="The sentence this relation was extracted from"
      >
        {edgeDetail ? (
          <div className="space-y-2 text-sm text-ink-800">
            <p>
              <span className="font-medium">{String(edgeDetail.source_label ?? edgeDetail.source)}</span>{" "}
              <Badge tone="brown">{relationLabel(String(edgeDetail.relation ?? ""))}</Badge>{" "}
              <span className="font-medium">{String(edgeDetail.target_label ?? edgeDetail.target)}</span>
            </p>
            {edgeDetail.evidence_quote ? (
              <blockquote className="border-l-2 border-manuscript-400 pl-3 italic text-ink-600">
                “{String(edgeDetail.evidence_quote)}”
              </blockquote>
            ) : (
              <p className="text-xs italic text-ink-500">
                This edge comes from paper metadata (authors, topics) rather than a quoted sentence.
              </p>
            )}
            <p className="text-xs text-ink-500">
              {[edgeDetail.section_title, edgeDetail.page !== null ? `p.${edgeDetail.page}` : null, edgeDetail.method]
                .filter(Boolean)
                .join(" · ")}
            </p>
          </div>
        ) : null}
      </Modal>
    </>
  );
}
