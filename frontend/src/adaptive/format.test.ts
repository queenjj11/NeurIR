import { describe, expect, it } from 'vitest';
import { rerankMove, sourceBadges, stageSummary, strategyLabel, formatScore } from './format';

describe('adaptive formatting', () => {
  it('describes cross-encoder rank movement', () => {
    expect(rerankMove({ rank: 1, rank_before_rerank: 4 })).toBe('▲ 3');
    expect(rerankMove({ rank: 5, rank_before_rerank: 2 })).toBe('▼ 3');
    expect(rerankMove({ rank: 2, rank_before_rerank: 2 })).toBe('=');
    expect(rerankMove({ rank: 2, rank_before_rerank: null })).toBeNull();
  });
  it('labels which lists retrieved a result, distinguishing graph-derived candidates', () => {
    expect(sourceBadges({ retrieved_by: ['sparse', 'dense'], identifier_match: false, graph_only: false })).toEqual(['lexical', 'semantic']);
    expect(sourceBadges({ retrieved_by: ['graph'], identifier_match: false, graph_only: true })).toEqual(['graph']);
    expect(sourceBadges({ retrieved_by: ['sparse', 'sparse_side_1', 'sparse_side_2'], identifier_match: false, graph_only: false }))
      .toEqual(['lexical', 'comparison side']);
  });
  it('summarises stages, including skipped ones', () => {
    expect(stageSummary({ name: 'dense_biencoder', executed: false, reason: 'sentence_transformers_not_installed', candidates: 0, ms: 0, detail: {} }))
      .toBe('skipped: sentence transformers not installed');
    expect(stageSummary({ name: 'sparse_bm25f', executed: true, reason: null, candidates: 40, ms: 0.42, detail: {} })).toBe('40 · 0.42 ms');
    expect(strategyLabel('fixed:hybrid_rerank')).toBe('fixed hybrid rerank');
    expect(formatScore(null)).toBe('—');
  });
});

import { describeFallback, runSummary } from './format';
import type { Stage } from './types';

const st = (name: string, executed: boolean, candidates = 0, reason: string | null = null): Stage =>
  ({ name, executed, candidates, reason, ms: 1, detail: {} });

describe('run summary', () => {
  it('reports reranking and graph use from the stage trace', () => {
    const s = runSummary({ strategy: { name: 'hybrid_default' } as any, elapsed_ms: 812,
      stages: [st('cross_encoder_rerank', true, 50), st('graph_signals', true, 7)], fallbacks: [] });
    expect(s.reranked).toEqual({ applied: true, detail: 'top 50 reordered by the cross-encoder' });
    expect(s.graph.used).toBe(true);
    expect(s.degraded).toEqual([]);
    expect(s.strategy).toBe('hybrid default');
  });
  it('says why reranking or the graph did not run, and lists degraded modes in plain words', () => {
    const s = runSummary({ strategy: { name: 'known_item' } as any, elapsed_ms: 40,
      stages: [st('cross_encoder_rerank', false, 0, 'disabled by strategy'), st('graph_signals', true, 0)],
      fallbacks: ['dense_unavailable:disabled_by_configuration', 'source_unavailable:Europe PMC: timeout'] });
    expect(s.reranked).toEqual({ applied: false, detail: 'off by default: it did not improve tested results' });
    expect(s.graph).toEqual({ used: false, detail: 'consulted, no linked papers' });
    expect(s.degraded).toEqual(['semantic model unavailable, lexical only', 'literature source unavailable (Europe PMC: timeout)']);
    expect(runSummary({ strategy: { name: 'x' } as any, elapsed_ms: 1, fallbacks: [],
      stages: [st('cross_encoder_rerank', false, 0, 'sentence_transformers_not_installed')] }).reranked.detail).toBe('reranker unavailable');
  });
  it('describes temporal and index fallbacks', () => {
    expect(describeFallback('temporal_filter_2030-None_matched_nothing_filter_dropped')).toBe('year filter matched nothing and was dropped');
    expect(describeFallback('ann_unavailable_used_exact:hnswlib_not_installed')).toBe('approximate index unavailable, exact search used');
  });
});
