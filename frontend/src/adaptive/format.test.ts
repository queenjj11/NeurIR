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
