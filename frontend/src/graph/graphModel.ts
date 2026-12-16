import type { EdgeType, GraphData, GraphEdge, GraphNode, NodeType } from './types';

export const NODE_STYLE: Record<NodeType, { color: string; shape: string; label: string }> = {
  paper: { color: '#a44932', shape: 'round-rectangle', label: 'Paper' },
  author: { color: '#626b4d', shape: 'ellipse', label: 'Author' },
  institution: { color: '#3d5a73', shape: 'hexagon', label: 'Institution' },
  concept: { color: '#a5731f', shape: 'diamond', label: 'Concept' },
  methodology: { color: '#6b4c7a', shape: 'triangle', label: 'Methodology' },
  dataset: { color: '#2f7a6d', shape: 'barrel', label: 'Dataset' },
};

export const EDGE_LABEL: Record<EdgeType, string> = {
  CITES: 'cites', AUTHORED_BY: 'authored by', AFFILIATED_WITH: 'affiliated with',
  USES_METHODOLOGY: 'uses method', USES_DATASET: 'uses dataset', STUDIES_CONCEPT: 'studies',
  RELATED_TO: 'related to', EXTENDS: 'extends', CONTRADICTS: 'contradicts',
};

export const SYMMETRIC: EdgeType[] = ['RELATED_TO', 'CONTRADICTS'];

export const EMPTY_GRAPH: GraphData = { nodes: [], edges: [] };

/** Union of two graphs; the newer copy of a node wins (it carries fresher degree counts). */
export function mergeGraphs(base: GraphData, extra: GraphData): GraphData {
  const nodes = new Map(base.nodes.map(n => [n.id, n]));
  for (const n of extra.nodes) nodes.set(n.id, { ...nodes.get(n.id), ...n, depth: undefined });
  const edges = new Map(base.edges.map(e => [e.id, e]));
  for (const e of extra.edges) edges.set(e.id, e);
  return { nodes: [...nodes.values()], edges: [...edges.values()].filter(e => nodes.has(e.source) && nodes.has(e.target)) };
}

/** Hide node and edge types; an edge disappears with either endpoint. */
export function filterGraph(graph: GraphData, hiddenNodes: Set<NodeType>, hiddenEdges: Set<EdgeType>): GraphData {
  const nodes = graph.nodes.filter(n => !hiddenNodes.has(n.type));
  const visible = new Set(nodes.map(n => n.id));
  const edges = graph.edges.filter(e => !hiddenEdges.has(e.type) && visible.has(e.source) && visible.has(e.target));
  return { nodes, edges };
}

export function truncateLabel(label: string, max = 46): string {
  const clean = label.replace(/\s+/g, ' ').trim();
  return clean.length > max ? `${clean.slice(0, max - 1)}…` : clean;
}

export type Element = { group: 'nodes' | 'edges'; data: Record<string, unknown>; classes?: string };

export function toElements(graph: GraphData): Element[] {
  const nodes: Element[] = graph.nodes.map((n: GraphNode) => ({
    group: 'nodes',
    data: {
      id: n.id, type: n.type, label: truncateLabel(n.label), fullLabel: n.label,
      color: NODE_STYLE[n.type].color, shape: NODE_STYLE[n.type].shape,
      size: Math.round(22 + Math.min(n.degree, 30) * 1.1),
    },
    classes: [n.type, n.record_status === 'reference_only' ? 'reference-only' : ''].filter(Boolean).join(' '),
  }));
  const edges: Element[] = graph.edges.map((e: GraphEdge) => ({
    group: 'edges',
    data: { id: `e${e.id}`, source: e.source, target: e.target, type: e.type, label: EDGE_LABEL[e.type] },
    classes: [e.type.toLowerCase(), e.verified ? 'verified' : 'unverified',
              SYMMETRIC.includes(e.type) ? 'symmetric' : ''].filter(Boolean).join(' '),
  }));
  return [...nodes, ...edges];
}

export function countByType(graph: GraphData): Record<NodeType, number> {
  const out = { paper: 0, author: 0, institution: 0, concept: 0, methodology: 0, dataset: 0 } as Record<NodeType, number>;
  for (const n of graph.nodes) out[n.type] += 1;
  return out;
}
