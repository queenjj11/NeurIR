import { useCallback, useEffect, useMemo, useState } from 'react';
import GraphCanvas from './GraphCanvas';
import { graphApi } from './api';
import { EDGE_LABEL, EMPTY_GRAPH, NODE_STYLE, countByType, filterGraph, mergeGraphs, toElements } from './graphModel';
import type {
  CitationFetch, EdgeType, EdgeWithEvidence, GraphData, GraphNode, GraphStats, IngestSummary, NodeDetails, NodeType, RelatedPaper,
} from './types';
import { EDGE_TYPES, NODE_TYPES } from './types';
import './graph.css';

const SIGNAL_LABEL: Record<string, string> = {
  shared_concept: 'shared concepts', shared_methodology: 'shared methods', shared_dataset: 'shared datasets',
  shared_reference: 'shared references', co_cited: 'cited together', direct_citation: 'direct citation',
  shared_author: 'shared authors',
};

const DUP_REASON: Record<string, string> = {
  same_title: 'same title', same_name: 'same name', same_name_and_affiliation: 'same name and affiliation',
  shared_record_identifiers: 'a source record lists both', identifier_conflict: 'conflicting identifiers',
  legacy_shared_identifier: 'shared identifier in legacy data', legacy_shared_orcid: 'shared ORCID in legacy data',
};

const EVIDENCE_LABEL: Record<string, string> = {
  source_metadata: 'source metadata', reference_list: 'reference list', citation_list: 'citation list',
  text_mention: 'mentioned in abstract — use not verified', asserted: 'asserted', legacy: 'legacy import',
};

export default function KnowledgeGraph() {
  const [graph, setGraph] = useState<GraphData>(EMPTY_GRAPH);
  const [stats, setStats] = useState<GraphStats | null>(null);
  const [busy, setBusy] = useState<string | null>('Loading graph…');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [hiddenNodes, setHiddenNodes] = useState<Set<NodeType>>(new Set());
  const [hiddenEdges, setHiddenEdges] = useState<Set<EdgeType>>(new Set());
  const [selected, setSelected] = useState<string | null>(null);
  const [details, setDetails] = useState<NodeDetails | null>(null);
  const [relations, setRelations] = useState<{ total: number; edges: EdgeWithEvidence[]; nodes: GraphNode[] } | null>(null);
  const [related, setRelated] = useState<RelatedPaper[] | null>(null);
  const [citationFetch, setCitationFetch] = useState<CitationFetch | null>(null);
  const [detailBusy, setDetailBusy] = useState(false);
  const [searchText, setSearchText] = useState('');
  const [searchResults, setSearchResults] = useState<GraphNode[] | null>(null);
  const [buildQuery, setBuildQuery] = useState('');
  const [buildSource, setBuildSource] = useState('all');
  const [buildLimit, setBuildLimit] = useState(15);
  const [lastIngest, setLastIngest] = useState<IngestSummary | null>(null);
  const [fitSignal, setFitSignal] = useState(0);

  const run = useCallback(async <T,>(label: string, task: () => Promise<T>): Promise<T | undefined> => {
    setBusy(label); setError('');
    try { return await task(); }
    catch (e: any) { setError(e.message || 'Request failed.'); return undefined; }
    finally { setBusy(null); }
  }, []);

  const refreshStats = useCallback(() => graphApi.stats().then(setStats).catch(() => {}), []);

  useEffect(() => {
    run('Loading graph…', async () => {
      const [s, overview] = await Promise.all([graphApi.stats(), graphApi.overview()]);
      setStats(s); setGraph(overview);
      if (overview.truncated) setNotice('Overview limited to the best-connected papers and their neighbours. Search or expand nodes to explore further.');
    });
  }, [run]);

  useEffect(() => {
    if (!selected) { setDetails(null); setRelations(null); setRelated(null); setCitationFetch(null); return; }
    let cancelled = false;
    setDetailBusy(true); setRelated(null); setCitationFetch(null);
    Promise.all([graphApi.node(selected), graphApi.edges(selected)])
      .then(([d, r]) => { if (!cancelled) { setDetails(d); setRelations(r); } })
      .catch(e => { if (!cancelled) setError(e.message); })
      .finally(() => { if (!cancelled) setDetailBusy(false); });
    return () => { cancelled = true; };
  }, [selected]);

  const visible = useMemo(() => filterGraph(graph, hiddenNodes, hiddenEdges), [graph, hiddenNodes, hiddenEdges]);
  const elements = useMemo(() => toElements(visible), [visible]);
  const counts = useMemo(() => countByType(graph), [graph]);
  const labels = useMemo(() => new Map([...graph.nodes, ...(relations?.nodes || [])].map(n => [n.id, n])), [graph, relations]);

  const expand = useCallback(async (id: string) => {
    const data = await run('Expanding neighbours…', () => graphApi.neighborhood([id], 1, 80));
    if (data) {
      setGraph(g => mergeGraphs(g, data));
      setNotice(data.truncated ? 'This node has more neighbours than shown (limit 80). Use the relationship list to see them all.' : '');
    }
  }, [run]);

  async function focusNode(id: string, replace = false) {
    const data = await run('Loading neighbourhood…', () => graphApi.neighborhood([id], 1, 120));
    if (!data) return;
    setGraph(g => replace ? data : mergeGraphs(g, data));
    setSelected(id); setSearchResults(null);
    if (replace) setFitSignal(x => x + 1);
  }

  async function searchEntities(e: React.FormEvent) {
    e.preventDefault();
    if (!searchText.trim()) return;
    const data = await run('Searching graph…', () => graphApi.search(searchText.trim()));
    if (data) setSearchResults(data.results);
  }

  async function build(e: React.FormEvent) {
    e.preventDefault();
    if (buildQuery.trim().length < 2) { setError('Enter a research topic of at least two characters.'); return; }
    const summary = await run('Retrieving papers from live sources and building the graph…',
      () => graphApi.ingestSearch(buildQuery.trim(), buildSource, buildLimit));
    if (!summary) return;
    setLastIngest(summary);
    if (summary.paper_ids.length) {
      const data = await run('Loading the new papers…', () => graphApi.neighborhood(summary.paper_ids.slice(0, 20), 1, 250));
      if (data) { setGraph(data); setSelected(null); setFitSignal(x => x + 1); }
    }
    refreshStats();
  }

  async function showCitations() {
    if (!selected) return;
    const data = await run('Loading citation network…', () => graphApi.citations(selected));
    if (data) {
      setGraph(g => mergeGraphs(g, data));
      setNotice(data.nodes.length <= 1 ? 'No citation links for this paper are stored yet. Fetch them from the providers below.' : '');
    }
  }

  async function fetchCitations() {
    if (!selected) return;
    const result = await run('Fetching references and citing papers from Crossref and Europe PMC…', () => graphApi.fetchCitations(selected));
    if (!result) return;
    setCitationFetch(result);
    const data = await graphApi.citations(selected).catch(() => null);
    if (data) setGraph(g => mergeGraphs(g, data));
    const [d, r] = await Promise.all([graphApi.node(selected), graphApi.edges(selected)]).catch(() => [null, null]);
    if (d && r) { setDetails(d); setRelations(r); }
    refreshStats();
  }

  async function loadRelated() {
    if (!selected) return;
    const data = await run('Computing related papers…', () => graphApi.related(selected));
    if (data) setRelated(data.results);
  }

  function toggle<T>(set: Set<T>, value: T, update: (s: Set<T>) => void) {
    const next = new Set(set);
    next.has(value) ? next.delete(value) : next.add(value);
    update(next);
  }

  const empty = !busy && stats && stats.total_nodes === 0;

  return <section className="kg-page">
    <div className="system-intro">
      <div className="eyebrow compact"><span>KNOWLEDGE GRAPH</span><span className="eyebrow-line"></span><span>LOCAL DATABASE</span></div>
      <h2>Trace how papers, people and ideas connect.</h2>
      <p>Every node and relationship below comes from records retrieved from arXiv, Europe PMC and Crossref and stored locally. Papers are linked only through shared identifiers; relationships carry the source that reported them.</p>
    </div>

    {stats && <div className="kg-stats" aria-label="Graph statistics (calculated from the local database)">
      {NODE_TYPES.map(t => <div key={t}><span><i style={{ background: NODE_STYLE[t].color }} />{NODE_STYLE[t].label}s</span><strong>{stats.nodes[t]}</strong></div>)}
      <div><span>Relationships</span><strong>{stats.total_edges}</strong></div>
      <div><span>Review queue</span><strong title="Possible duplicates flagged for review; never merged automatically">{stats.identity_review_queue.papers + stats.identity_review_queue.authors}</strong></div>
    </div>}

    <div className="kg-toolbar">
      <form className="kg-build" onSubmit={build}>
        <label>ADD PAPERS FROM A LIVE SEARCH
          <input value={buildQuery} onChange={e => setBuildQuery(e.target.value)} placeholder="e.g. graph neural networks for drug discovery" /></label>
        <select aria-label="Source" value={buildSource} onChange={e => setBuildSource(e.target.value)}>
          <option value="all">All sources</option><option value="arxiv">arXiv</option>
          <option value="europe-pmc">Europe PMC</option><option value="crossref">Crossref</option>
        </select>
        <select aria-label="Papers per source" value={buildLimit} onChange={e => setBuildLimit(Number(e.target.value))}>
          {[5, 10, 15, 25, 40].map(n => <option key={n} value={n}>{n} per source</option>)}
        </select>
        <button className="search-button" disabled={!!busy}>Build graph</button>
      </form>
      <form className="kg-search" onSubmit={searchEntities}>
        <label>FIND AN ENTITY IN THE GRAPH
          <input value={searchText} onChange={e => setSearchText(e.target.value)} placeholder="Paper title, author, concept…" /></label>
        <button className="kg-secondary" disabled={!!busy}>Search</button>
      </form>
    </div>

    {searchResults && <div className="kg-search-results">
      <div className="kg-panel-head"><span>{searchResults.length} MATCH{searchResults.length === 1 ? '' : 'ES'}</span><button className="kg-link" onClick={() => setSearchResults(null)}>Close</button></div>
      {searchResults.length === 0 && <p className="kg-muted">Nothing in the graph matches “{searchText}”. Add papers with a live search first.</p>}
      {searchResults.map(n => <button key={n.id} className="kg-result" onClick={() => focusNode(n.id, true)}>
        <TypeChip type={n.type} /><span>{n.label}</span><em>{n.degree} links</em></button>)}
    </div>}

    {lastIngest && <div className="kg-ingest-note" role="status">
      Ingested {lastIngest.papers_ingested} records: {lastIngest.papers_created} new papers, {lastIngest.papers_matched_existing} matched to existing papers by identifier, {lastIngest.edges_created} new relationships.
      {lastIngest.errors.length > 0 && <> {lastIngest.errors.length} record{lastIngest.errors.length === 1 ? '' : 's'} skipped (no title or identifier).</>}
      {lastIngest.source_failures.length > 0 && <> Unavailable sources: {lastIngest.source_failures.join(', ')}.</>}
    </div>}
    {error && <div className="error-banner" role="alert"><strong>Graph request failed</strong><span>{error}</span></div>}

    <div className="kg-workspace">
      <aside className="kg-filters">
        <div className="kg-panel-head"><span>NODE TYPES</span></div>
        {NODE_TYPES.map(t => <label key={t} className="kg-check">
          <input type="checkbox" checked={!hiddenNodes.has(t)} onChange={() => toggle(hiddenNodes, t, setHiddenNodes)} />
          <svg width="14" height="14" aria-hidden="true"><Shape type={t} /></svg>{NODE_STYLE[t].label}<em>{counts[t]}</em></label>)}
        <div className="kg-panel-head"><span>RELATIONSHIPS</span></div>
        {EDGE_TYPES.map(t => <label key={t} className="kg-check">
          <input type="checkbox" checked={!hiddenEdges.has(t)} onChange={() => toggle(hiddenEdges, t, setHiddenEdges)} />
          <span className={`kg-edge-swatch ${t === 'CITES' ? 'cites' : ''}`} />{EDGE_LABEL[t]}
          <em>{graph.edges.filter(e => e.type === t).length}</em></label>)}
        <div className="kg-legend">
          <p><span className="kg-edge-swatch cites" /> Citation: arrow points from the citing paper to the cited paper.</p>
          <p><span className="kg-edge-swatch dashed" /> Dashed: only mentioned in an abstract, not verified as used.</p>
          <p><span className="kg-hollow" /> Hollow: paper known only from a reference list.</p>
          <p>Double-click a node to expand it. Scroll to zoom, drag to pan.</p>
        </div>
      </aside>

      <div className="kg-stage">
        <div className="kg-stage-bar">
          <span>{visible.nodes.length} NODES · {visible.edges.length} RELATIONSHIPS SHOWN</span>
          <div>
            <button className="kg-link" onClick={() => setFitSignal(x => x + 1)} disabled={!graph.nodes.length}>Fit view</button>
            <button className="kg-link" onClick={() => run('Loading overview…', async () => { const o = await graphApi.overview(); setGraph(o); setSelected(null); setFitSignal(x => x + 1); })}>Reset to overview</button>
            <button className="kg-link" onClick={() => { setGraph(EMPTY_GRAPH); setSelected(null); }} disabled={!graph.nodes.length}>Clear canvas</button>
          </div>
        </div>
        <GraphCanvas elements={elements} selectedId={selected} onSelect={setSelected} onExpand={expand} fitSignal={fitSignal} />
        {busy && <div className="kg-overlay"><div className="loading-line"><span></span>{busy}</div></div>}
        {empty && <div className="kg-overlay"><div className="kg-empty">
          <strong>The knowledge graph is empty.</strong>
          <p>Add papers with a live search above. NeurIR retrieves them from the public sources, resolves duplicates by identifier and records each relationship with its source.</p>
        </div></div>}
        {!busy && !empty && graph.nodes.length === 0 && <div className="kg-overlay"><div className="kg-empty">
          <strong>Nothing on the canvas.</strong><p>Search for an entity or reset to the overview.</p></div></div>}
        {!busy && graph.nodes.length > 0 && visible.nodes.length === 0 && <div className="kg-overlay"><div className="kg-empty">
          <strong>All loaded nodes are hidden by the filters.</strong></div></div>}
        {notice && <p className="kg-notice">{notice}</p>}
      </div>

      <aside className="kg-details" aria-live="polite">
        {!selected && <div className="kg-muted kg-details-empty">Select a node to see its identifiers, provenance and relationships.</div>}
        {selected && detailBusy && !details && <div className="loading-line"><span></span>Loading details…</div>}
        {selected && details && details.id === selected && <NodePanel
          details={details} relations={relations} labels={labels} related={related} citationFetch={citationFetch}
          busy={!!busy} onExpand={() => expand(selected)} onCitations={showCitations} onFetchCitations={fetchCitations}
          onRelated={loadRelated} onFocus={id => focusNode(id)} />}
      </aside>
    </div>
  </section>;
}

function TypeChip({ type }: { type: NodeType }) {
  return <span className="kg-chip" style={{ borderColor: NODE_STYLE[type].color, color: NODE_STYLE[type].color }}>{NODE_STYLE[type].label}</span>;
}

function Shape({ type }: { type: NodeType }) {
  const c = NODE_STYLE[type].color;
  switch (type) {
    case 'paper': return <rect x="1" y="2" width="12" height="10" rx="2" fill={c} />;
    case 'author': return <circle cx="7" cy="7" r="6" fill={c} />;
    case 'institution': return <polygon points="4,1 10,1 13,7 10,13 4,13 1,7" fill={c} />;
    case 'concept': return <polygon points="7,0 14,7 7,14 0,7" fill={c} />;
    case 'methodology': return <polygon points="7,1 13,13 1,13" fill={c} />;
    case 'dataset': return <rect x="1" y="1" width="12" height="12" rx="4" fill={c} />;
  }
}

type PanelProps = {
  details: NodeDetails; relations: { total: number; edges: EdgeWithEvidence[] } | null; labels: Map<string, GraphNode>;
  related: RelatedPaper[] | null; citationFetch: CitationFetch | null; busy: boolean;
  onExpand: () => void; onCitations: () => void; onFetchCitations: () => void; onRelated: () => void; onFocus: (id: string) => void;
};

function NodePanel({ details, relations, labels, related, citationFetch, busy, onExpand, onCitations, onFetchCitations, onRelated, onFocus }: PanelProps) {
  const a = details.attributes as Record<string, any>;
  const isPaper = details.type === 'paper';
  const dups = details.possible_duplicates ?? [];
  const groups = new Map<string, EdgeWithEvidence[]>();
  for (const e of relations?.edges || []) {
    const outgoing = e.source === details.id;
    const key = `${e.type}:${outgoing ? 'out' : 'in'}`;
    groups.set(key, [...(groups.get(key) || []), e]);
  }
  return <div className="kg-node-panel">
    <TypeChip type={details.type} />
    <h3>{details.label}</h3>
    {isPaper && <p className="kg-muted">{[a.year, a.venue].filter(Boolean).join(' · ') || 'Year and venue not reported'}
      {details.record_status === 'reference_only' && <><br /><b>Known only from a reference list</b>: no full record has been retrieved.</>}</p>}
    {details.type === 'author' && a.orcid && <p className="kg-muted">ORCID <a href={`https://orcid.org/${a.orcid}`} target="_blank" rel="noreferrer">{a.orcid} ↗</a></p>}
    {details.type === 'author' && a.identity_status === 'unresolved' && <p className="kg-warn">Identified by name only. Records with the same name are kept separate and flagged for review.</p>}

    {dups.length > 0 && <div className="kg-dup">
      <b>Possible duplicate{dups.length > 1 ? 's' : ''}, kept separate pending review.</b> No shared identifier links {dups.length > 1 ? 'these records' : 'this record'}, so they are not merged automatically.
      {dups.map(d => d.node && <button key={d.node.id} className="kg-link" onClick={() => onFocus(d.node!.id)}>
        {d.node.label} ({DUP_REASON[d.reason] || d.reason.replace(/_/g, ' ')})</button>)}
    </div>}

    <div className="kg-actions">
      <button className="kg-secondary" onClick={onExpand} disabled={busy}>Expand neighbours</button>
      {isPaper && <button className="kg-secondary" onClick={onCitations} disabled={busy}>Citation network</button>}
      {isPaper && <button className="kg-secondary" onClick={onRelated} disabled={busy}>Related papers</button>}
      {isPaper && <button className="kg-secondary" onClick={onFetchCitations} disabled={busy}>Fetch citations from providers</button>}
    </div>

    {isPaper && details.citations_in_graph && <div className="kg-metrics">
      <div><span>CITED BY (IN GRAPH)</span><strong>{details.citations_in_graph.cited_by}</strong><em>calculated</em></div>
      <div><span>REFERENCES (IN GRAPH)</span><strong>{details.citations_in_graph.references}</strong><em>calculated</em></div>
      {(details.external_citation_counts || []).map(c => <div key={c.source}><span>CITED BY · {c.source.toUpperCase()}</span><strong>{c.count}</strong><em>external, reported by provider</em></div>)}
    </div>}

    {citationFetch && <div className="kg-fetch">
      {citationFetch.providers.map(p => <p key={p.provider}><b>{p.provider}</b>: {p.status === 'ok'
        ? `${p.references ?? 0} references${p.citing != null ? `, ${p.citing} citing papers` : ''}${p.note ? ` (${p.note})` : ''}`
        : p.status === 'unavailable' ? `unavailable (${p.error})` : `not applicable: ${p.reason}`}</p>)}
      <p>{citationFetch.new_edges} new citation links; {citationFetch.skipped_without_identifier} entries skipped because they carried no identifier.</p>
      <p className="kg-muted">{citationFetch.note}</p>
    </div>}

    {related && <div className="kg-section">
      <div className="kg-panel-head"><span>RELATED PAPERS · COMPUTED FROM SHARED NEIGHBOURS</span></div>
      {related.length === 0 && <p className="kg-muted">No other paper shares a concept, method, dataset, author or reference with this one yet.</p>}
      {related.map(r => <button key={r.paper.id} className="kg-result" onClick={() => onFocus(r.paper.id)}>
        <span>{r.paper.label}</span><em>{Object.entries(r.signals).map(([k, v]) => `${v} ${SIGNAL_LABEL[k] || k}`).join(' · ')}</em></button>)}
    </div>}

    {(details.identifiers ?? []).length > 0 && <div className="kg-section">
      <div className="kg-panel-head"><span>IDENTIFIERS</span></div>
      <dl className="kg-ids">{(details.identifiers ?? []).map(i => <div key={`${i.scheme}:${i.value}`}><dt>{i.scheme}</dt><dd>{
        i.scheme === 'doi' ? <a href={`https://doi.org/${i.value}`} target="_blank" rel="noreferrer">{i.value} ↗</a>
          : i.scheme === 'url' ? <a href={i.value} target="_blank" rel="noreferrer">{i.value} ↗</a> : i.value}</dd></div>)}</dl>
    </div>}

    {details.provenance && details.provenance.length > 0 && <div className="kg-section">
      <div className="kg-panel-head"><span>PROVENANCE</span></div>
      {details.provenance.slice(0, 8).map((p, i) => <p className="kg-prov" key={i}>
        <b>{String(p.source)}</b>{p.raw_name ? ` as “${p.raw_name}”` : ''} · matched by {String(p.matched_by).replace(/_/g, ' ')}
        {p.affiliation ? ` · ${p.affiliation}` : ''}</p>)}
    </div>}

    <div className="kg-section">
      <div className="kg-panel-head"><span>RELATIONSHIPS · {relations?.total ?? '…'}</span></div>
      {relations && relations.total === 0 && <p className="kg-muted">No relationships recorded.</p>}
      {[...groups.entries()].map(([key, edges]) => {
        const [type, dir] = key.split(':') as [EdgeType, string];
        return <details key={key} className="kg-rel" open={edges.length <= 6}>
          <summary>{dir === 'out' ? `→ ${EDGE_LABEL[type]}` : `← ${EDGE_LABEL[type]} (incoming)`} <em>{edges.length}</em></summary>
          {edges.map(e => {
            const other = dir === 'out' ? e.target : e.source;
            const node = labels.get(other);
            return <div key={e.id} className="kg-rel-item">
              <button className="kg-link" onClick={() => onFocus(other)}>{node?.label || other}</button>
              {e.context_paper_id && <span className="kg-muted"> · as printed on {labels.get(`paper:${e.context_paper_id}`)?.label ? `“${labels.get(`paper:${e.context_paper_id}`)!.label}”` : 'one paper'}</span>}
              <div className="kg-evidence">{e.evidence.map((v, i) => <span key={i} className={v.evidence_type === 'text_mention' ? 'kg-warn' : ''}>
                {v.source} · {EVIDENCE_LABEL[v.evidence_type] || v.evidence_type}{v.confidence != null ? ` · confidence ${v.confidence}` : ''}
                {v.evidence_text && v.evidence_text !== node?.label ? <q>{v.evidence_text}</q> : null}</span>)}</div>
            </div>;
          })}
        </details>;
      })}
    </div>
  </div>;
}
