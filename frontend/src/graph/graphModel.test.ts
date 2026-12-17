import { describe, expect, it } from 'vitest';
import { filterGraph, mergeGraphs, toElements, truncateLabel, countByType } from './graphModel';
import type { GraphData, GraphEdge } from './types';

const edge = (id: number, type: GraphEdge['type'], source: string, target: string, verified = true): GraphEdge => ({
  id, type, source, target, context_paper_id: null, attributes: {}, evidence_types: verified ? ['source_metadata'] : ['text_mention'],
  sources: ['test'], evidence_count: 1, verified,
});

const graph: GraphData = {
  nodes: [
    { id: 'paper:a', type: 'paper', label: 'Paper A', degree: 3, record_status: 'complete' },
    { id: 'paper:b', type: 'paper', label: 'Paper B', degree: 1, record_status: 'reference_only' },
    { id: 'author:x', type: 'author', label: 'Ann', degree: 1 },
    { id: 'methodology:m', type: 'methodology', label: 'BM25', degree: 1 },
  ],
  edges: [edge(1, 'CITES', 'paper:a', 'paper:b'), edge(2, 'AUTHORED_BY', 'paper:a', 'author:x'),
          edge(3, 'USES_METHODOLOGY', 'paper:a', 'methodology:m', false)],
};

describe('graph model', () => {
  it('merges without duplicating nodes or edges', () => {
    const extra: GraphData = { nodes: [{ id: 'paper:a', type: 'paper', label: 'Paper A', degree: 9 },
      { id: 'paper:c', type: 'paper', label: 'C', degree: 1 }], edges: [edge(1, 'CITES', 'paper:a', 'paper:b'), edge(4, 'CITES', 'paper:c', 'paper:a')] };
    const merged = mergeGraphs(graph, extra);
    expect(merged.nodes).toHaveLength(5);
    expect(merged.edges.map(e => e.id).sort()).toEqual([1, 2, 3, 4]);
    expect(merged.nodes.find(n => n.id === 'paper:a')?.degree).toBe(9);
  });

  it('drops edges whose endpoint is hidden', () => {
    const filtered = filterGraph(graph, new Set(['author']), new Set());
    expect(filtered.nodes.map(n => n.id)).not.toContain('author:x');
    expect(filtered.edges.map(e => e.id)).toEqual([1, 3]);
    expect(filterGraph(graph, new Set(), new Set(['CITES'])).edges.map(e => e.id)).toEqual([2, 3]);
  });

  it('keeps citation direction and marks unverified and reference-only items', () => {
    const elements = toElements(graph);
    const cites = elements.find(e => e.data.id === 'e1')!;
    expect([cites.data.source, cites.data.target, cites.data.label]).toEqual(['paper:a', 'paper:b', 'cites']);
    expect(elements.find(e => e.data.id === 'e3')!.classes).toContain('unverified');
    expect(elements.find(e => e.data.id === 'paper:b')!.classes).toContain('reference-only');
  });

  it('truncates long labels and counts node types', () => {
    expect(truncateLabel('x'.repeat(60), 10)).toHaveLength(10);
    expect(countByType(graph)).toMatchObject({ paper: 2, author: 1, methodology: 1, dataset: 0 });
  });
});
