"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { BookOpen, Filter, FolderPlus, Plus, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { useAction, useAsync, useDebounced } from "@/lib/hooks";
import { formatNumber } from "@/lib/utils";
import { PageHeader } from "@/components/PageHeader";
import { ImportDialog } from "@/components/ImportDialog";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label, Select } from "@/components/ui/input";
import { EmptyState, ErrorState, Note } from "@/components/ui/states";
import { Skeleton } from "@/components/ui/skeleton";
import { Modal } from "@/components/ui/modal";
import type { Collection, PaperSummary } from "@/lib/types";

const PAGE_SIZE = 20;

function ParseBadge({ p }: { p: PaperSummary }) {
  if (p.parse_status === "parsed") return <Badge tone="sage">full text</Badge>;
  if (p.parse_status === "failed") return <Badge tone="rust">parse failed</Badge>;
  if (p.parse_status === "metadata_only" || !p.has_fulltext) return <Badge>metadata</Badge>;
  return <Badge tone="neutral">{p.parse_status}</Badge>;
}

export default function LibraryPage() {
  return (
    <Suspense fallback={<div className="surface h-40 animate-pulse" />}>
      <LibraryContent />
    </Suspense>
  );
}

function LibraryContent() {
  const router = useRouter();
  const params = useSearchParams();
  const collectionFilter = params.get("collection");

  const [query, setQuery] = React.useState("");
  const debouncedQuery = useDebounced(query, 350);
  const [yearFrom, setYearFrom] = React.useState("");
  const [yearTo, setYearTo] = React.useState("");
  const [venue, setVenue] = React.useState("");
  const [topic, setTopic] = React.useState("");
  const [hasFulltext, setHasFulltext] = React.useState("");
  const [sort, setSort] = React.useState("newest");
  const [page, setPage] = React.useState(1);
  const [showFilters, setShowFilters] = React.useState(false);
  const [importOpen, setImportOpen] = React.useState(false);
  const [collectionOpen, setCollectionOpen] = React.useState(false);
  const [newCollection, setNewCollection] = React.useState("");
  const [selected, setSelected] = React.useState<Set<number>>(new Set());

  const papers = useAsync(
    (signal) =>
      api.listPapers(
        {
          q: debouncedQuery || undefined,
          year_from: yearFrom ? Number(yearFrom) : undefined,
          year_to: yearTo ? Number(yearTo) : undefined,
          venue: venue || undefined,
          topic: topic || undefined,
          has_fulltext: hasFulltext === "" ? undefined : hasFulltext === "yes",
          collection_id: collectionFilter ? Number(collectionFilter) : undefined,
          sort,
          page,
          page_size: PAGE_SIZE,
        },
        signal
      ),
    [debouncedQuery, yearFrom, yearTo, venue, topic, hasFulltext, sort, page, collectionFilter]
  );

  const collections = useAsync((signal) => api.listCollections(), []);

  const deleteAction = useAction(async (id: number) => {
    await api.deletePaper(id);
  });

  const createCollectionAction = useAction(async () => {
    if (!newCollection.trim()) throw new Error("Give the collection a name.");
    const c = await api.createCollection({ name: newCollection.trim() });
    return c;
  });

  const addToCollectionAction = useAction(async (collectionId: number) => {
    const ids = Array.from(selected);
    const r = await api.addToCollection(collectionId, ids);
    return r;
  });

  React.useEffect(() => setPage(1), [debouncedQuery, yearFrom, yearTo, venue, topic, hasFulltext, sort, collectionFilter]);

  const reloadAll = () => {
    papers.reload();
    collections.reload();
  };

  const totalPages = papers.data ? Math.max(1, Math.ceil(papers.data.total / papers.data.page_size)) : 1;
  const items = papers.data?.items ?? [];
  const allSelected = items.length > 0 && items.every((p) => selected.has(p.id));

  const toggle = (id: number) =>
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const toggleAll = () =>
    setSelected((s) => {
      const next = new Set(s);
      if (allSelected) items.forEach((p) => next.delete(p.id));
      else items.forEach((p) => next.add(p.id));
      return next;
    });

  const handleDelete = async (id: number) => {
    await deleteAction.run(id);
    reloadAll();
  };

  return (
    <>
      <PageHeader
        eyebrow="Library"
        title="Research Library"
        subtitle="Browse, filter and curate every ingested paper. Import from PDF, arXiv, DOI, URL, pasted text or a live web search."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => setCollectionOpen(true)}>
              <FolderPlus className="h-3.5 w-3.5" /> New collection
            </Button>
            <Button size="sm" onClick={() => setImportOpen(true)}>
              <Plus className="h-3.5 w-3.5" /> Import papers
            </Button>
          </>
        }
      />

      {collectionFilter ? (
        <Note tone="neutral" className="mb-4" title="Filtered by collection">
          Showing papers in collection #{collectionFilter}.{" "}
          <Link className="underline" href="/library" onClick={() => setSelected(new Set())}>
            Clear filter
          </Link>
          .
        </Note>
      ) : null}

      {/* Search + filter bar */}
      <div className="surface mb-4 px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search title or abstract…"
            className="max-w-md flex-1"
          />
          <Select value={sort} onChange={(e) => setSort(e.target.value)} className="w-44">
            <option value="newest">Recently added</option>
            <option value="oldest">Oldest added</option>
            <option value="year_desc">Year (newest)</option>
            <option value="year_asc">Year (oldest)</option>
            <option value="citations">Most cited</option>
            <option value="title">Title A–Z</option>
          </Select>
          <Button variant="outline" size="sm" onClick={() => setShowFilters((v) => !v)}>
            <Filter className="h-3.5 w-3.5" /> Filters
          </Button>
          {selected.size > 0 ? (
            <span className="ml-auto text-xs text-ink-500">{selected.size} selected</span>
          ) : null}
        </div>
        {showFilters ? (
          <div className="mt-3 grid gap-3 border-t border-paper-200 pt-3 sm:grid-cols-2 lg:grid-cols-5">
            <div className="flex flex-col gap-1">
              <Label>Year from</Label>
              <Input value={yearFrom} onChange={(e) => setYearFrom(e.target.value)} placeholder="2018" inputMode="numeric" />
            </div>
            <div className="flex flex-col gap-1">
              <Label>Year to</Label>
              <Input value={yearTo} onChange={(e) => setYearTo(e.target.value)} placeholder="2026" inputMode="numeric" />
            </div>
            <div className="flex flex-col gap-1">
              <Label>Venue</Label>
              <Select value={venue} onChange={(e) => setVenue(e.target.value)}>
                <option value="">Any</option>
                {(papers.data?.facets.venues ?? []).map((v) => (
                  <option key={v.venue} value={v.venue}>
                    {v.venue} ({v.count})
                  </option>
                ))}
              </Select>
            </div>
            <div className="flex flex-col gap-1">
              <Label>Topic</Label>
              <Select value={topic} onChange={(e) => setTopic(e.target.value)}>
                <option value="">Any</option>
                {(papers.data?.facets.topics ?? []).slice(0, 30).map((t) => (
                  <option key={t.name} value={t.name}>
                    {t.display_name} ({t.count})
                  </option>
                ))}
              </Select>
            </div>
            <div className="flex flex-col gap-1">
              <Label>Full text</Label>
              <Select value={hasFulltext} onChange={(e) => setHasFulltext(e.target.value)}>
                <option value="">Any</option>
                <option value="yes">With full text</option>
                <option value="no">Metadata only</option>
              </Select>
            </div>
          </div>
        ) : null}
      </div>

      {collections.data && collections.data.length > 0 ? (
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <span className="text-2xs uppercase tracking-wide text-ink-500">Collections:</span>
          {collections.data.map((c: Collection) => (
            <Link
              key={c.id}
              href={`/library?collection=${c.id}`}
              className={
                collectionFilter === String(c.id)
                  ? "rounded-full border border-manuscript-400 bg-manuscript-600/20 px-2.5 py-0.5 text-2xs font-medium text-paper-50"
                  : "rounded-full border border-ink-600 px-2.5 py-0.5 text-2xs text-paper-300 hover:border-ink-500"
              }
            >
              {c.name}
              {typeof c.paper_count === "number" ? ` (${c.paper_count})` : ""}
            </Link>
          ))}
        </div>
      ) : null}

      {papers.error ? <ErrorState message={papers.error} onRetry={papers.reload} /> : null}
      {papers.loading && !papers.data ? (
        <div className="surface space-y-3 p-4">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-12 w-full bg-paper-200" />
          ))}
        </div>
      ) : null}

      {papers.data ? (
        papers.data.total === 0 ? (
          <EmptyState
            title={debouncedQuery || venue || topic || yearFrom || yearTo || collectionFilter ? "No papers match these filters" : "No papers yet"}
            description={
              debouncedQuery || venue || topic || yearFrom || yearTo || collectionFilter
                ? "Try loosening the filters or clearing the search box."
                : "Import your first paper: PDF, arXiv ID, DOI, URL, pasted text, or search OpenAlex live."
            }
            action="Import papers"
            onAction={() => setImportOpen(true)}
            icon={<BookOpen className="h-6 w-6" />}
          />
        ) : (
          <div className="surface overflow-hidden">
            <div className="flex items-center justify-between border-b border-paper-200 px-4 py-2.5">
              <label className="flex cursor-pointer items-center gap-2 text-2xs text-ink-500">
                <input type="checkbox" checked={allSelected} onChange={toggleAll} className="h-3.5 w-3.5 accent-manuscript-500" />
                Select page
              </label>
              <span className="text-2xs text-ink-500">
                {formatNumber(papers.data.total)} papers · page {papers.data.page}/{totalPages}
              </span>
            </div>
            {selected.size > 0 ? (
              <div className="flex flex-wrap items-center gap-2 border-b border-paper-200 bg-paper-200/60 px-4 py-2">
                <span className="text-2xs font-medium text-ink-600">Add {selected.size} to collection:</span>
                {(collections.data ?? []).map((c: Collection) => (
                  <Button
                    key={c.id}
                    size="sm"
                    variant="outline"
                    disabled={addToCollectionAction.pending}
                    onClick={async () => {
                      await addToCollectionAction.run(c.id);
                      setSelected(new Set());
                      reloadAll();
                    }}
                  >
                    {c.name}
                  </Button>
                ))}
              </div>
            ) : null}
            <ul className="divide-y divide-paper-200">
              {items.map((p) => (
                <li key={p.id} className="flex items-start gap-3 px-4 py-3 transition-colors hover:bg-paper-200/40">
                  <input
                    type="checkbox"
                    checked={selected.has(p.id)}
                    onChange={() => toggle(p.id)}
                    className="mt-1 h-3.5 w-3.5 shrink-0 accent-manuscript-500"
                    aria-label={`Select ${p.title}`}
                  />
                  <div className="min-w-0 flex-1">
                    <Link href={`/explorer?id=${p.id}`} className="font-medium text-ink-900 hover:text-manuscript-600">
                      {p.title}
                    </Link>
                    <p className="mt-0.5 text-2xs text-ink-500">
                      {p.authors.slice(0, 4).join(", ")}
                      {p.authors.length > 4 ? " et al." : ""}
                      {p.year ? ` · ${p.year}` : ""}
                      {p.venue ? ` · ${p.venue}` : ""}
                      {p.citation_count ? ` · ${p.citation_count} citations` : ""}
                      {p.source ? ` · via ${p.source}` : ""}
                    </p>
                    {p.abstract ? (
                      <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-ink-600">{p.abstract}</p>
                    ) : null}
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      <ParseBadge p={p} />
                      {p.doi ? (
                        <a
                          href={`https://doi.org/${p.doi}`}
                          target="_blank"
                          rel="noreferrer"
                          className="rounded-full border border-paper-300 px-2 py-0.5 text-2xs text-ink-500 hover:border-manuscript-400 hover:text-manuscript-600"
                        >
                          DOI ↗
                        </a>
                      ) : null}
                      {p.arxiv_id ? (
                        <a
                          href={`https://arxiv.org/abs/${p.arxiv_id}`}
                          target="_blank"
                          rel="noreferrer"
                          className="rounded-full border border-paper-300 px-2 py-0.5 text-2xs text-ink-500 hover:border-manuscript-400 hover:text-manuscript-600"
                        >
                          arXiv ↗
                        </a>
                      ) : null}
                    </div>
                  </div>
                  <button
                    onClick={() => void handleDelete(p.id)}
                    disabled={deleteAction.pending}
                    aria-label={`Delete ${p.title}`}
                    className="rounded p-1.5 text-ink-500 transition-colors hover:bg-rust-400/15 hover:text-rust-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </li>
              ))}
            </ul>
            {totalPages > 1 ? (
              <div className="flex items-center justify-between border-t border-paper-200 px-4 py-3">
                <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                  Previous
                </Button>
                <span className="text-2xs text-ink-500">
                  Page {page} of {totalPages}
                </span>
                <Button variant="outline" size="sm" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>
                  Next
                </Button>
              </div>
            ) : null}
          </div>
        )
      ) : null}

      <ImportDialog open={importOpen} onClose={() => setImportOpen(false)} onImported={reloadAll} />

      <Modal
        open={collectionOpen}
        onClose={() => {
          setCollectionOpen(false);
          setNewCollection("");
        }}
        title="New collection"
        description="A named subset of your library, usable as a scope for search, gaps and graph views."
        footer={
          <>
            <Button
              variant="outline"
              onClick={() => {
                setCollectionOpen(false);
                setNewCollection("");
              }}
            >
              Cancel
            </Button>
            <Button
              disabled={createCollectionAction.pending}
              onClick={async () => {
                const c = await createCollectionAction.run();
                if (c) {
                  setCollectionOpen(false);
                  setNewCollection("");
                  reloadAll();
                }
              }}
            >
              Create
            </Button>
          </>
        }
      >
        {createCollectionAction.error ? <p className="mb-3 text-sm text-rust-600">{createCollectionAction.error}</p> : null}
        <Input
          value={newCollection}
          onChange={(e) => setNewCollection(e.target.value)}
          placeholder="e.g. Dense retrieval reading group"
        />
      </Modal>
    </>
  );
}
