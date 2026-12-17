export const NODE_TYPES = ['paper', 'author', 'institution', 'concept', 'methodology', 'dataset'] as const;
export const EDGE_TYPES = ['CITES', 'AUTHORED_BY', 'AFFILIATED_WITH', 'USES_METHODOLOGY', 'USES_DATASET',
  'STUDIES_CONCEPT', 'RELATED_TO', 'EXTENDS', 'CONTRADICTS'] as const;
export type NodeType = typeof NODE_TYPES[number];
export type EdgeType = typeof EDGE_TYPES[number];

export type GraphNode = {
  id: string; type: NodeType; label: string; degree: number; depth?: number;
  year?: number | null; record_status?: 'complete' | 'reference_only'; doi?: string | null;
};
export type GraphEdge = {
  id: number; type: EdgeType; source: string; target: string; context_paper_id: string | null;
  attributes: Record<string, unknown>; evidence_types: string[]; sources: string[];
  evidence_count: number; verified: boolean;
};
export type GraphData = { nodes: GraphNode[]; edges: GraphEdge[]; truncated?: boolean };

export type Evidence = {
  source: string; evidence_type: string; source_record_id: string; confidence: number | null;
  evidence_text: string | null; extraction_method: string | null; created_at: string; updated_at: string;
};
export type EdgeWithEvidence = GraphEdge & { evidence: Evidence[] };

export type NodeDetails = GraphNode & {
  attributes: Record<string, unknown>;
  degree_by_type: Record<string, number>;
  identifiers: { scheme: string; value: string; source: string | null }[];
  provenance?: Record<string, unknown>[];
  external_citation_counts?: { source: string; count: number; provenance: 'external' }[];
  citations_in_graph?: { cited_by: number; references: number; provenance: 'calculated' };
  possible_duplicates: { node: GraphNode | null; reason: string }[];
};

export type GraphStats = {
  nodes: Record<NodeType, number>; edges: Record<EdgeType, number>;
  evidence_types: Record<string, number>; papers_by_status: Record<string, number>;
  total_nodes: number; total_edges: number;
  most_connected: (GraphNode & { degree: number })[];
  most_cited_in_graph: (GraphNode & { citations_in_graph: number })[];
  identity_review_queue: { papers: number; authors: number };
};

export type RelatedPaper = { paper: GraphNode; shared_total: number; signals: Record<string, number> };

export type IngestSummary = {
  papers_ingested: number; papers_created: number; papers_matched_existing: number;
  edges_created: number; edges_confirmed: number; paper_ids: string[];
  errors: { record: string | number; error: string }[]; source_failures: string[];
};

export type CitationFetch = {
  providers: { provider: string; status: string; references?: number; citing?: number; error?: string; reason?: string; note?: string | null }[];
  links_recorded: number; new_edges: number; skipped_without_identifier: number; note: string;
};
