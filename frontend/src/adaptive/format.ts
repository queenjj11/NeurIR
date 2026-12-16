import type { Intent, Retrieval, Stage } from './types';

export const INTENT_LABEL: Record<Intent, string> = {
  known_item: 'Known item', definition: 'Definition', methodology: 'Methodology', comparative: 'Comparison',
  dataset_discovery: 'Dataset discovery', author: 'Author / institution', recent: 'Recent research',
  citation: 'Citation / related work', exploratory: 'Exploratory',
};

export const STAGE_LABEL: Record<string, string> = {
  provider_fetch: 'Live sources', query_understanding: 'Understanding', expansion: 'Expansion',
  temporal_filter: 'Year filter', identifier_lookup: 'Identifier lookup', sparse_bm25f: 'BM25F',
  dense_biencoder: 'Bi-encoder', graph_signals: 'Knowledge graph', fusion_weighted_rrf: 'Weighted RRF',
  cross_encoder_rerank: 'Cross-encoder',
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
  const names: Record<string, string> = { sparse: 'lexical', dense: 'semantic', graph: 'graph', identifier: 'identifier' };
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
