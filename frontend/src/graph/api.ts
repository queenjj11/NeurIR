import type {
  CitationFetch, EdgeWithEvidence, GraphData, GraphNode, GraphStats, IngestSummary, NodeDetails, NodeType, RelatedPaper,
} from './types';

const API = import.meta.env.VITE_API_BASE || 'http://localhost:8000';

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

function detailMessage(detail: unknown, fallback: string): string {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) return detail.map((d: any) => d?.msg).filter(Boolean).join('; ') || fallback;
  if (detail && typeof detail === 'object' && 'message' in detail) return String((detail as any).message);
  return fallback;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API}${path}`, init);
  } catch {
    throw new ApiError('Cannot reach the NeurIR API. Is the backend running?', 0);
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new ApiError(detailMessage(body.detail, `Request failed (${response.status})`), response.status);
  return body as T;
}

const enc = encodeURIComponent;

export const graphApi = {
  stats: () => request<GraphStats>('/api/graph/stats'),
  overview: (limit = 150) => request<GraphData>(`/api/graph/overview?limit=${limit}`),
  search: (q: string, types: NodeType[] = []) => {
    const p = new URLSearchParams({ q, limit: '15' });
    types.forEach(t => p.append('types', t));
    return request<{ results: GraphNode[] }>(`/api/graph/search?${p}`);
  },
  neighborhood: (seeds: string[], depth = 1, limit = 120) => {
    const p = new URLSearchParams({ depth: String(depth), limit: String(limit) });
    seeds.forEach(s => p.append('seed', s));
    return request<GraphData>(`/api/graph/neighborhood?${p}`);
  },
  node: (id: string) => request<NodeDetails>(`/api/graph/nodes/${enc(id)}`),
  edges: (id: string) => request<{ total: number; edges: EdgeWithEvidence[]; nodes: GraphNode[] }>(
    `/api/graph/nodes/${enc(id)}/edges?limit=100`),
  citations: (id: string, direction: 'references' | 'cited_by' | 'both' = 'both') =>
    request<GraphData & { counts: { references_in_graph: number; cited_by_in_graph: number } }>(
      `/api/graph/papers/${enc(id)}/citations?direction=${direction}`),
  related: (id: string) => request<{ results: RelatedPaper[]; method: string }>(`/api/graph/papers/${enc(id)}/related?limit=10`),
  connection: (source: string, target: string) => request<{ found: boolean; length?: number; path: GraphNode[]; edges: GraphData['edges'] }>(
    `/api/graph/connection?source=${enc(source)}&target=${enc(target)}`),
  ingestSearch: (query: string, source: string, limit: number) => request<IngestSummary>('/api/graph/ingest/search', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ query, source, limit }),
  }),
  fetchCitations: (id: string) => request<CitationFetch>(`/api/graph/papers/${enc(id)}/citations/fetch`, { method: 'POST' }),
};
