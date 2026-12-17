import type { AdaptiveResponse, Intent, Retrieval, Stage } from './types';

export const INTENT_LABEL: Record<Intent, string> = {
  known_item: 'Known item', definition: 'Definition', methodology: 'Methodology', comparative: 'Comparison',
  dataset_discovery: 'Dataset discovery', author: 'Author / institution', recent: 'Recent research',
  citation: 'Citation / related work', exploratory: 'Exploratory',
};

export const STAGE_LABEL: Record<string, string> = {
  provider_fetch: 'Live sources', query_understanding: 'Understanding', expansion: 'Expansion',
  temporal_filter: 'Year filter', identifier_lookup: 'Identifier lookup', sparse_bm25f: 'BM25F',
  dense_biencoder: 'Bi-encoder', graph_signals: 'Knowledge graph', fusion_weighted_rrf: 'Weighted RRF', fusion_combsum_minmax: 'Score fusion', author_match: 'Author lookup',
  cross_encoder_rerank: 'Cross-encoder', title_match: 'Title lookup',
};

export function strategyLabel(name: string): string {
  return name.replace(/^fixed:/, 'fixed ').replace(/_/g, ' ');
}

/** Human-readable rank movement caused by the cross-encoder. */
export function rerankMove(r: Pick<Retrieval, 'rank'|'rank_before_rerank'>): string|null {
  if (r.rank_before_rerank == null) return null;
  const d = r.rank_before_rerank - r.rank;
  return d > 0 ? `▲ ${d}` : d < 0 ? `▼ ${-d}` : '=';
}

/** Short badges saying which retrieval lists produced a result. */
export function sourceBadges(r: Pick<Retrieval, 'retrieved_by'|'identifier_match'|'graph_only'>): string[] {
  const names: Record<string, string> = { sparse: 'lexical', dense: 'semantic', graph: 'graph', identifier: 'identifier', title_match: 'exact title', author_match: 'author match' };
  const out = r.retrieved_by.filter(n => !n.startsWith('sparse_side')).map(n => names[n] ?? n);
  if (r.retrieved_by.some(n => n.startsWith('sparse_side'))) out.push('comparison side');
  return Array.from(new Set(out));
}

export function stageSummary(s: Stage): string {
  if (!s.executed) return s.reason ? `skipped: ${s.reason.replace(/_/g, ' ')}` : 'skipped';
  return `${s.candidates} · ${s.ms < 1 ? s.ms.toFixed(2) : Math.round(s.ms)} ms`;
}

export function formatScore(v: number|null|undefined, digits = 3): string {
  return v == null ? '—' : v.toFixed(digits);
}

export interface RunSummary {
  strategy: string;
  reranked: { applied: boolean; detail: string };
  graph: { used: boolean; detail: string };
  latencyMs: number;
  degraded: string[];
}

const FALLBACK_TEXT: Record<string, string> = {
  dense_unavailable: 'semantic model unavailable, lexical only',
  rerank_unavailable: 'reranker unavailable',
  source_unavailable: 'literature source unavailable',
  graph_requested_but_no_graph_available: 'knowledge graph not available',
  ann_unavailable_used_exact: 'approximate index unavailable, exact search used',
  dense_only_plan_fell_back_to_sparse: 'semantic-only plan fell back to lexical',
};

/** Plain-language description of a fallback code such as "dense_unavailable:disabled_by_configuration". */
export function describeFallback(code: string): string {
  const [head, ...rest] = code.split(':');
  if (head.startsWith('temporal_filter_')) return 'year filter matched nothing and was dropped';
  const base = FALLBACK_TEXT[head] ?? head.replace(/_/g, ' ');
  return rest.length && head === 'source_unavailable' ? `${base} (${rest.join(':')})` : base;
}

/** What an ordinary user needs to know about a run, derived from the stage trace (never assumed). */
export function runSummary(data: Pick<AdaptiveResponse, 'strategy' | 'stages' | 'fallbacks' | 'elapsed_ms'>): RunSummary {
  const stage = (n: string) => data.stages.find(s => s.name === n);
  const ce = stage('cross_encoder_rerank');
  const g = stage('graph_signals');
  const rerankDetail = ce?.executed ? `top ${ce.candidates} reordered by the cross-encoder`
    : ce?.reason ? (ce.reason === 'disabled by strategy' ? 'off by default: it did not improve tested results' : describeFallback(`rerank_unavailable:${ce.reason}`))
    : 'off by default: it did not improve tested results';
  const graphDetail = g?.executed ? (g.candidates > 0 ? `${g.candidates} papers with graph evidence` : 'consulted, no linked papers')
    : g?.reason ? g.reason : 'not used for this kind of query';
  return {
    strategy: strategyLabel(data.strategy.name),
    reranked: { applied: Boolean(ce?.executed), detail: rerankDetail },
    graph: { used: Boolean(g?.executed && g.candidates > 0), detail: graphDetail },
    latencyMs: data.elapsed_ms,
    degraded: Array.from(new Set(data.fallbacks.map(describeFallback))),
  };
}

export const SCORE_TYPE_LABEL: Record<string, string> = {
  rrf: 'RRF', combsum_minmax: 'FUSED', cross_encoder_logit: 'CE LOGIT', interpolated: 'CE+FUSED',
};
