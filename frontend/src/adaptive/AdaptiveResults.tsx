import type { AdaptiveResponse, ResultPaper, Retrieval } from './types';
import { INTENT_LABEL, SCORE_TYPE_LABEL, STAGE_LABEL, formatScore, rerankMove, runSummary, sourceBadges, stageSummary, strategyLabel } from './format';
import './adaptive.css';

interface Props {
  data: AdaptiveResponse;
  isSaved: (id: string) => boolean;
  onToggleSave: (paper: ResultPaper, retrieval: Retrieval) => void;
}

const SIGNAL_LABEL: Record<string, string> = {
  citation: 'citation link', concept: 'shared concept', entity_anchor: 'named entity', author: 'author',
};

export function QueryUnderstanding({ data }: { data: AdaptiveResponse }) {
  const i = data.interpretation, s = data.strategy, x = data.expansion;
  const facts: [string, string][] = [];
  if (i.methodologies.length) facts.push(['Methods', i.methodologies.join(', ')]);
  if (i.datasets.length) facts.push(['Datasets', i.datasets.join(', ')]);
  if (i.authors.length) facts.push(['Authors', i.authors.join(', ')]);
  if (i.institutions.length) facts.push(['Institutions', i.institutions.join(', ')]);
  if (i.temporal) facts.push(['Years', `${i.temporal.year_from ?? '…'}–${i.temporal.year_to ?? '…'}${i.temporal.recency ? ' (recent)' : ''}`]);
  if (Object.keys(i.identifiers).length) facts.push(['Identifiers', Object.entries(i.identifiers).map(([k, v]) => `${k}: ${v}`).join(', ')]);
  if (i.comparison_targets.length) facts.push(['Comparing', i.comparison_targets.join(' ↔ ')]);
  return <div className="ad-understanding" aria-label="Query interpretation">
    <div className="ad-row">
      <div className="ad-cell"><span className="ad-label">INTENT</span><strong>{INTENT_LABEL[i.intent]}</strong>
        {i.secondary_intents.length > 0 && <small>also {i.secondary_intents.map(t => INTENT_LABEL[t].toLowerCase()).join(', ')}</small>}</div>
      <div className="ad-cell ad-strategy"><span className="ad-label">STRATEGY</span>
        <strong><span className="ad-badge">{strategyLabel(s.name)}</span></strong>
        <small title={s.description}>{s.rule}</small></div>
      <div className="ad-cell ad-grow"><span className="ad-label">TOPIC</span><strong className="ad-topic">{i.topic || i.retrieval_text}</strong>
        <small>specificity {Math.round(i.specificity * 100)}%{i.is_question ? ' · question' : ''}</small></div>
    </div>
    {facts.length > 0 && <dl className="ad-facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>}
    <div className="ad-terms" aria-label="Query terms">
      <span className="ad-label">TERMS</span>
      {(x.display_terms?.length ? x.display_terms : x.original_terms).map(t => <span key={`o-${t}`} className="ad-chip original" title="From your query (weight 1.0)">{t}</span>)}
      {x.expansions.map(e => <span key={`e-${e.term}`} className="ad-chip expanded"
        title={`${e.kind.replace(/_/g, ' ')} of “${e.source_term}”, weight ${e.weight} (${e.provenance})`}>+ {e.term}</span>)}
      {!s.expansion && <span className="ad-note">expansion off for this strategy</span>}
      {s.expansion && x.expansions.length === 0 && <span className="ad-note">no safe expansion found</span>}
    </div>
    {i.ambiguity.length > 0 && <p className="ad-ambiguity">Note: {i.ambiguity.map(a => a.replace(/_/g, ' ').replace(':', ' ')).join('; ')}.</p>}
  </div>;
}

/** One line a non-specialist can read: what ran, what did not, how long it took, what degraded. */
export function RunSummaryBar({ data }: { data: AdaptiveResponse }) {
  const s = runSummary(data);
  return <div className="ad-summary" role="status" aria-label="How this search ran">
    <span><b>Strategy</b> {s.strategy}</span>
    <span className={s.reranked.applied ? 'on' : 'off'} title={s.reranked.detail}><b>Reranking</b> {s.reranked.applied ? 'applied' : 'off'}<small>{s.reranked.detail}</small></span>
    <span className={s.graph.used ? 'on' : 'off'} title={s.graph.detail}><b>Knowledge graph</b> {s.graph.used ? 'used' : 'not used'}<small>{s.graph.detail}</small></span>
    <span><b>Time</b> {s.latencyMs >= 1000 ? `${(s.latencyMs / 1000).toFixed(1)} s` : `${Math.round(s.latencyMs)} ms`}</span>
    {s.degraded.length > 0 && <span className="ad-degraded"><b>Degraded</b> {s.degraded.join('; ')}</span>}
  </div>;
}

function Pipeline({ data }: { data: AdaptiveResponse }) {
  return <ol className="ad-pipeline" aria-label="Retrieval stages">
    {data.stages.map(st => <li key={st.name} className={st.executed ? 'on' : 'off'} title={JSON.stringify(st.detail)}>
      <span>{STAGE_LABEL[st.name] ?? st.name}</span><small>{stageSummary(st)}</small></li>)}
  </ol>;
}

function TechnicalDetails({ data }: { data: AdaptiveResponse }) {
  const s = data.strategy;
  return <details className="ad-tech">
    <summary>Technical details: stages, weights, models and timings</summary>
    <Pipeline data={data} />
    <div className="ad-tech-grid">
      <div><span className="ad-label">FUSION WEIGHTS</span><p>{Object.entries(s.weights).map(([k, v]) => `${k} ${v}`).join(' · ')} (RRF k = 60)</p></div>
      <div><span className="ad-label">DEPTHS</span><p>candidates {s.candidate_depth} per list · rerank top {s.rerank ? s.rerank_depth : 'off'}</p></div>
      <div><span className="ad-label">DENSE MODEL</span><p>{data.models.dense?.model_id ?? data.models.dense?.status ?? '—'}{data.models.dense?.dimension ? ` · ${data.models.dense.dimension}-d` : ''}</p></div>
      <div><span className="ad-label">CROSS-ENCODER</span><p>{data.models.cross_encoder?.model ?? data.models.cross_encoder?.status ?? '—'}</p></div>
      <div><span className="ad-label">GRAPH MODES</span><p>{s.graph_modes.length ? s.graph_modes.join(', ') : 'none'}</p></div>
      <div><span className="ad-label">CORPUS</span><p>{String(data.corpus.corpus ?? '—')} documents · {String(data.corpus.live ?? 0)} live · {String(data.corpus.local ?? 0)} from graph · {String(data.corpus.live_duplicates ?? 0)} duplicates merged</p></div>
    </div>
    <table className="ad-stage-table"><thead><tr><th>Stage</th><th>Ran</th><th>Candidates</th><th>ms</th><th>Detail</th></tr></thead>
      <tbody>{data.stages.map(st => <tr key={st.name}><td>{STAGE_LABEL[st.name] ?? st.name}</td><td>{st.executed ? 'yes' : 'no'}</td>
        <td>{st.candidates}</td><td>{st.ms.toFixed(1)}</td><td><code>{st.reason ?? JSON.stringify(st.detail)}</code></td></tr>)}</tbody></table>
    {data.expansion.rejected.length > 0 && <p className="ad-rejected"><span className="ad-label">REJECTED EXPANSIONS</span>
      {data.expansion.rejected.map(r => `${r.term} (${r.reason.replace(/_/g, ' ')})`).join(' · ')}</p>}
    <p className="ad-note">{data.scoring_note}</p>
  </details>;
}

function ResultCard({ paper, r, saved, onToggle }: { paper: ResultPaper; r: Retrieval; saved: boolean; onToggle: () => void }) {
  const move = rerankMove(r);
  const sourceClass = paper.source === 'arXiv' ? 'source-arxiv' : paper.source === 'Europe PMC' ? 'source-pmc' : 'source-crossref';
  const link = paper.url ?? (paper.doi ? `https://doi.org/${paper.doi}` : null);
  return <article className={`paper ad-paper${r.graph_only ? ' graph-only' : ''}`}>
    <div className="paper-index">{String(r.rank).padStart(2, '0')}</div>
    <div className="paper-content">
      <div className="paper-meta">
        <span className={sourceClass}>{paper.source}</span><span>{paper.year || 'Year unavailable'}</span>{paper.venue && <span>{paper.venue}</span>}
        {paper.origin !== 'live' && <span className="ad-origin">{paper.origin === 'local_graph' ? 'from knowledge graph' : 'also in knowledge graph'}</span>}
      </div>
      <h3>{link ? <a href={link} target="_blank" rel="noreferrer">{paper.title}</a> : paper.title}</h3>
      {paper.authors.length > 0 && <p className="authors">{paper.authors.slice(0, 5).join(', ')}{paper.authors.length > 5 ? ' et al.' : ''}</p>}
      <div className="ad-signals">
        {sourceBadges(r).map(b => <span key={b} className={`ad-src ad-src-${b.replace(' ', '-')}`}>{b}</span>)}
        {r.graph_reasons.slice(0, 2).map((g, k) => <span key={k} className="ad-graph-signal" title={JSON.stringify(g)}>
          ⟡ {SIGNAL_LABEL[g.signal] ?? g.signal}{g.via ? `: ${g.via}` : g.relation ? `: ${g.relation.replace(/_/g, ' ')}` : ''}</span>)}
        {move && <span className="ad-move" title="Change caused by the cross-encoder">{move}</span>}
      </div>
      <div className="evidence"><span>RELEVANT PASSAGE</span><p>{paper.evidence || 'No abstract was supplied by the source.'}</p></div>
      <details className="score-details"><summary>Why this rank</summary>
        <ul className="ad-explain">{r.explanation.map((e, k) => <li key={k}>{e}</li>)}</ul>
        <div className="score-grid">
          <div><span>FINAL ({SCORE_TYPE_LABEL[r.score_type]})</span><strong>{formatScore(r.score, 4)}</strong></div>
          <div><span>LEXICAL BM25F</span><strong>{r.sparse ? `#${r.sparse.rank ?? '—'} · ${formatScore(r.sparse.score, 2)}` : 'not run'}</strong></div>
          <div><span>SEMANTIC COSINE</span><strong>{r.dense ? `#${r.dense.rank ?? '—'} · ${formatScore(r.dense.score)}` : 'unavailable'}</strong></div>
          <div><span>GRAPH SIGNAL</span><strong>{r.graph?.rank ? `#${r.graph.rank} · ${formatScore(r.graph.score, 2)}` : '—'}</strong></div>
          <div><span>FUSION SCORE</span><strong>{formatScore(r.rrf_score, 5)}</strong></div>
          <div><span>CROSS-ENCODER</span><strong>{r.rerank_score == null ? 'not reranked' : `${formatScore(r.rerank_score, 2)} (from #${r.rank_before_rerank})`}</strong></div>
        </div>
        <p className="ad-note">Fusion contributions: {Object.entries(r.rrf_contributions).map(([k, c]) => `${k} #${c.rank} × ${c.weight} → ${c.contribution.toFixed(5)}`).join(' · ') || 'none'}</p>
      </details>
      <div className="paper-footer">{link && <a href={link} target="_blank" rel="noreferrer">Read at source ↗</a>}
        <button className={saved ? 'save-button saved' : 'save-button'} onClick={onToggle}>{saved ? 'Saved' : 'Save paper'}</button>
        <span className="relevance">{r.score_type === 'cross_encoder_logit' ? `CE ${r.score.toFixed(2)}` : `${SCORE_TYPE_LABEL[r.score_type]} ${r.score.toFixed(4)}`}</span></div>
    </div>
  </article>;
}

export default function AdaptiveResults({ data, isSaved, onToggleSave }: Props) {
  return <section className="results-section">
    <div className="results-heading"><div>
      <div className="eyebrow compact"><span>ADAPTIVE RESULTS</span><span className="eyebrow-line"></span><span>{data.elapsed_ms} MS</span></div>
      <h2>Research on “{data.query}”</h2>
      <p>{data.results.length} papers shown · {String(data.corpus.corpus ?? 0)} candidates · strategy {strategyLabel(data.strategy.name)}</p>
    </div></div>
    <RunSummaryBar data={data} />
    <QueryUnderstanding data={data} />
    <TechnicalDetails data={data} />
    {data.results.length === 0 && <div className="empty-state">No papers matched. Try removing a year filter or broadening the query.</div>}
    <div className="paper-list">{data.results.map(({ paper, retrieval }) =>
      <ResultCard key={paper.id} paper={paper} r={retrieval} saved={isSaved(paper.id)} onToggle={() => onToggleSave(paper, retrieval)} />)}</div>
    <div className="results-foot">Ranks combine lexical, semantic and knowledge-graph lists: normalised score fusion (CombSUM) for topical queries, reciprocal rank fusion for identifier, title and author lookups. A cross-encoder reorders the top results only when reranking is requested. Scores are ranking signals, not probabilities.</div>
  </section>;
}
