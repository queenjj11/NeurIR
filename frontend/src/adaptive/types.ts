// Mirrors backend/app/adaptive (QueryInterpretation, Strategy, ExpandedQuery, RankedResult, StageTrace).
export type Intent = 'known_item'|'definition'|'methodology'|'comparative'|'dataset_discovery'|'author'|'recent'|'citation'|'exploratory';

export interface Entity { text: string; kind: string; normalized?: string|null }
export interface Temporal { year_from: number|null; year_to: number|null; recency: boolean; expression: string }
export interface Interpretation {
  original: string; normalized: string; intent: Intent; secondary_intents: Intent[]; rules_fired: string[];
  topic: string; concepts: string[]; entities: Entity[]; methodologies: string[]; datasets: string[]; acronyms: string[];
  temporal: Temporal|null; authors: string[]; institutions: string[]; identifiers: Record<string,string>;
  comparison_targets: string[]; is_question: boolean; title_like: boolean; specificity: number; ambiguity: string[];
  retrieval_text: string;
}
export interface Strategy {
  name: string; rule: string; description: string; identifier_lookup: boolean; expansion: boolean;
  weights: Record<string, number>; graph_modes: string[]; subqueries: string[]; rerank: boolean;
  rerank_depth: number; candidate_depth: number; year_from: number|null; year_to: number|null;
}
export interface ExpansionTerm { term: string; kind: string; source_term: string; weight: number; provenance: string }
export interface Expansion {
  original_text: string; original_terms: string[]; display_terms: string[]; expansions: ExpansionTerm[];
  rejected: {term: string; source_term: string; reason: string}[]; dense_text: string; expansion_mass: number;
}
export interface ListEvidence { rank: number|null; score: number|null; in_candidates: boolean }
export interface GraphReason { signal: string; via?: string; via_node?: string; relation?: string; weight: number }
export interface Retrieval {
  doc_id: string; rank: number; score: number; score_type: 'cross_encoder_logit'|'interpolated'|'rrf'|'combsum_minmax'; rrf_score: number;
  sparse: ListEvidence|null; sparse_matches: Record<string,string[]>; dense: ListEvidence|null; identifier_match: boolean;
  graph: ListEvidence|null; graph_reasons: GraphReason[]; rerank_score: number|null; rank_before_rerank: number|null;
  retrieved_by: string[]; graph_only: boolean; explanation: string[]; missing_metadata: string[];
  rrf_contributions: Record<string, {rank: number; score: number; weight: number; contribution: number}>;
}
export interface ResultPaper {
  id: string; title: string; abstract: string; authors: string[]; year: number|null; venue: string; source: string;
  url: string|null; doi: string|null; origin: string; graph_node: string|null; evidence: string;
}
export interface Stage { name: string; executed: boolean; reason: string|null; candidates: number; ms: number; detail: Record<string, unknown> }
export interface AdaptiveResponse {
  query: string; interpretation: Interpretation; strategy: Strategy; expansion: Expansion;
  results: {paper: ResultPaper; retrieval: Retrieval}[]; stages: Stage[]; fallbacks: string[];
  models: {dense: {status: string; model?: string|null; model_id?: string|null; dimension?: number|null};
           cross_encoder: {status: string; model?: string|null}; sparse: Record<string, unknown>};
  corpus: Record<string, unknown>; source_failures: string[]; timings_ms: Record<string, number>;
  elapsed_ms: number; scoring_note: string;
}
