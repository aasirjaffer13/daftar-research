/**
 * Typed fetch client for the DAFTAR backend.
 *
 * Same-origin by default: Next.js rewrites /api/* to the backend (see
 * next.config.mjs), so no CORS setup is needed in the browser. Override with
 * NEXT_PUBLIC_API_BASE for a remote deployment.
 */

import type {
  AnalysisResponse,
  AskRequest,
  AskResponse,
  BriefResponse,
  Collection,
  CompareRequest,
  CompareResponse,
  ConversationDetail,
  ConversationSummary,
  CitationsResponse,
  DashboardResponse,
  ExperimentDetailResponse,
  ExperimentListResponse,
  ExternalSearchResponse,
  GapsResponse,
  GapRequest,
  GraphConceptsResponse,
  GraphEdgeDetail,
  GraphResponse,
  HealthResponse,
  ImportResult,
  MetaResponse,
  PaperDetail,
  PaperListParams,
  PaperListResponse,
  PaperUpdate,
  RelatedResponse,
  SearchRequest,
  SearchResponse,
} from "./types";

const BASE = process.env.NEXT_PUBLIC_API_BASE || "/api/v1";

export class ApiError extends Error {
  readonly status: number;
  readonly body: unknown;

  constructor(status: number, message: string, body: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.body = body;
  }
}

function buildQuery(params: Record<string, unknown> | undefined): string {
  if (!params) return "";
  const usp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    if (typeof value === "boolean") {
      usp.set(key, value ? "true" : "false");
    } else {
      usp.set(key, String(value));
    }
  }
  const qs = usp.toString();
  return qs ? `?${qs}` : "";
}

async function request<T>(method: string, path: string, options: {
  body?: unknown;
  query?: Record<string, unknown>;
  signal?: AbortSignal;
  formData?: FormData;
} = {}): Promise<T> {
  const url = `${BASE}${path}${buildQuery(options.query)}`;
  const headers: Record<string, string> = {};
  let body: BodyInit | undefined;

  if (options.formData) {
    body = options.formData;
  } else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }

  let res: Response;
  try {
    res = await fetch(url, {
      method,
      headers,
      body,
      signal: options.signal,
      cache: "no-store",
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError(0, "Cannot reach the DAFTAR backend. Is it running on the configured port?", err);
  }

  if (res.status === 204) return undefined as T;

  const text = await res.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }

  if (!res.ok) {
    const detail =
      typeof payload === "object" && payload !== null && "detail" in payload
        ? (payload as { detail: unknown }).detail
        : null;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d) => (typeof d === "object" && d && "msg" in d ? String((d as { msg: string }).msg) : JSON.stringify(d))).join("; ")
          : `Request failed (${res.status})`;
    throw new ApiError(res.status, message, payload);
  }

  return payload as T;
}

const get = <T>(path: string, query?: Record<string, unknown>, signal?: AbortSignal) =>
  request<T>("GET", path, { query, signal });
const post = <T>(path: string, body?: unknown, query?: Record<string, unknown>, signal?: AbortSignal) =>
  request<T>("POST", path, { body, query, signal });
const patch = <T>(path: string, body?: unknown) => request<T>("PATCH", path, { body });

export const api = {
  // system
  health: () => get<HealthResponse>("/health"),
  meta: () => get<MetaResponse>("/meta"),
  dashboard: () => get<DashboardResponse>("/dashboard"),

  // papers
  listPapers: (params?: PaperListParams, signal?: AbortSignal) =>
    get<PaperListResponse>("/papers", params as Record<string, unknown>, signal),
  /**
   * Walks every page of /papers (the API caps page_size at 100) and returns the
   * full result set. Used by pages that need the whole library in memory.
   */
  listAllPapers: async (params?: PaperListParams, signal?: AbortSignal): Promise<PaperListResponse> => {
    const pageSize = 100;
    const first = await api.listPapers({ ...params, page: 1, page_size: pageSize }, signal);
    const pages = Math.ceil(first.total / pageSize);
    if (pages <= 1) return first;
    const rest = await Promise.all(
      Array.from({ length: pages - 1 }, (_, i) =>
        api.listPapers({ ...params, page: i + 2, page_size: pageSize }, signal)
      )
    );
    return { ...first, items: [first, ...rest].flatMap((r) => r.items), page_size: first.total };
  },
  getPaper: (id: number, signal?: AbortSignal) => get<PaperDetail>(`/papers/${id}`, undefined, signal),
  updatePaper: (id: number, paperUpdate: PaperUpdate) => patch<PaperDetail>(`/papers/${id}`, paperUpdate),
  deletePaper: (id: number) => request<void>("DELETE", `/papers/${id}`),
  reprocessPaper: (id: number) => post<{ status: string; message?: string }>(`/papers/${id}/reprocess`),
  paperPdfUrl: (id: number) => `${BASE}/papers/${id}/pdf`,

  importText: (body: { title?: string; text: string; year?: number | null; venue?: string | null }) =>
    post<ImportResult>("/papers/import/text", body),
  importDoi: (body: { doi: string; download_pdf?: boolean | null }) =>
    post<ImportResult>("/papers/import/doi", body),
  importArxiv: (body: { arxiv_id: string; download_pdf?: boolean | null }) =>
    post<ImportResult>("/papers/import/arxiv", body),
  importUrl: (body: { url: string; download_pdf?: boolean | null }) =>
    post<ImportResult>("/papers/import/url", body),
  importBatch: (body: { identifiers: string[]; download_pdf?: boolean | null }) =>
    post<ImportResult>("/papers/import/batch", body),
  uploadPdf: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<ImportResult>("POST", "/papers/upload", { formData: fd });
  },
  externalSearch: (q: string, source?: string, limit?: number) =>
    get<ExternalSearchResponse>("/papers/external/search", { q, source, limit }),

  // collections
  listCollections: () => get<Collection[]>("/collections"),
  createCollection: (body: { name: string; description?: string }) => post<Collection>("/collections", body),
  deleteCollection: (id: number) => request<void>("DELETE", `/collections/${id}`),
  addToCollection: (collectionId: number, paperIds: number[]) =>
    post<{ added: number }>(`/collections/${collectionId}/papers`, { paper_ids: paperIds }),
  removeFromCollection: (collectionId: number, paperId: number) =>
    request<void>("DELETE", `/collections/${collectionId}/papers/${paperId}`),

  // search
  search: (body: SearchRequest, signal?: AbortSignal) => post<SearchResponse>("/search", body, undefined, signal),
  reindex: () => post<{ status: string; embedded: number; total: number; model: string } | Record<string, unknown>>("/search/reindex"),

  // analysis
  analysis: (paperId: number, signal?: AbortSignal) =>
    get<AnalysisResponse>(`/papers/${paperId}/analysis`, undefined, signal),
  brief: (paperId: number, useLlm?: boolean) =>
    get<BriefResponse>(`/papers/${paperId}/brief`, { use_llm: useLlm }, undefined),

  // compare
  compare: (body: CompareRequest) => post<CompareResponse>("/compare", body),

  // gaps
  discoverGaps: (body: GapRequest) => post<GapsResponse>("/gaps/discover", body),

  // citations
  citations: (paperId: number, opts?: { refresh?: boolean; external?: boolean }, signal?: AbortSignal) =>
    get<CitationsResponse>(`/papers/${paperId}/citations`, opts, signal),
  related: (paperId: number, limit?: number) => get<RelatedResponse>(`/papers/${paperId}/related`, { limit }),

  // graph
  graph: (params?: { concept_type?: string; relation?: string; paper_id?: number; q?: string; ego?: string; depth?: number; clusters?: boolean }, signal?: AbortSignal) =>
    get<GraphResponse>("/graph", params as Record<string, unknown>, signal),
  graphConcepts: (conceptType?: string, limit?: number) =>
    get<GraphConceptsResponse>("/graph/concepts", { concept_type: conceptType, limit }),
  graphEdge: (edgeId: string) => get<GraphEdgeDetail>(`/graph/edges/${encodeURIComponent(edgeId)}`),
  graphNeighbors: (nodeId: string, depth?: number) =>
    get<GraphResponse>(`/graph/neighbors/${encodeURIComponent(nodeId)}`, { depth }),

  // assistant
  ask: (body: AskRequest, signal?: AbortSignal) => post<AskResponse>("/assistant/ask", body, undefined, signal),
  conversations: () => get<{ conversations: ConversationSummary[] }>("/assistant/conversations"),
  conversation: (id: number) => get<ConversationDetail>(`/assistant/conversations/${id}`),
  deleteConversation: (id: number) => request<void>("DELETE", `/assistant/conversations/${id}`),

  // experiments
  experiments: () => get<ExperimentListResponse>("/experiments"),
  experiment: (name: string, signal?: AbortSignal) =>
    get<ExperimentDetailResponse>(`/experiments/${name}`, undefined, signal),
};

export type Api = typeof api;
