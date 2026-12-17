import { lazy, Suspense, useEffect, useState } from 'react';
import AdaptiveResults from './adaptive/AdaptiveResults';
import { adaptiveSearch } from './adaptive/api';
import type { AdaptiveResponse, ResultPaper, Retrieval } from './adaptive/types';
import { apiErrorMessage } from './errors';

// Loaded on first use so the graph library does not slow down the search page.
const KnowledgeGraph = lazy(() => import('./graph/KnowledgeGraph'));

type Paper = {id:string; title:string; abstract:string; authors:string[]; year:number|null; venue:string; source:'arXiv'|'Europe PMC'|'Crossref'; url:string; doi?:string|null; citation_count?:number|null; score:number; lexical_score:number|null; dense_score:number|null; cross_encoder_score?:number|null; rrf_score:number|null; score_components?:any; rank_details?:any; evidence:string};
type Response = {query:string; total:number; papers:Paper[]; elapsed_ms:number; mode:string; note?:string|null; diagnostics?:any};
const API = import.meta.env.VITE_API_BASE || 'http://localhost:8000';
const examples = ['drug resistance in triple-negative breast cancer','retrieval-augmented generation for scientific literature','single-cell transcriptomics and tumor microenvironment'];

export default function App() {
  const [query,setQuery] = useState('');
  const [source,setSource] = useState('all');
  const [yearFrom,setYearFrom] = useState('');
  const [yearTo,setYearTo] = useState('');
  const [data,setData] = useState<Response|null>(null);
  const [loading,setLoading] = useState(false);
  const [error,setError] = useState('');
  const [errorTitle,setErrorTitle] = useState('Search interrupted');
  const [metrics,setMetrics] = useState<any>(null);
  const [tab,setTab] = useState<'search'|'similar'|'lab'|'graph'|'efficiency'|'system'>('search');
  const [labData,setLabData] = useState<any>(null);
  const [labLoading,setLabLoading] = useState(false);
  const [paperText,setPaperText] = useState('');
  const [savedPapers,setSavedPapers] = useState<Paper[]>(()=>{try{return JSON.parse(sessionStorage.getItem('neurir-saved-papers')||'[]') as Paper[]}catch{return [];}});
  const [showSaved,setShowSaved] = useState(false);
  const [retrievalMode,setRetrievalMode] = useState<'adaptive'|'classic'>('adaptive');
  const [rerank,setRerank] = useState(false);
  const [adaptiveData,setAdaptiveData] = useState<AdaptiveResponse|null>(null);

  useEffect(()=>{fetch(`${API}/api/metrics`).then(r=>r.json()).then(setMetrics).catch(()=>{});},[]);
  useEffect(()=>{try{sessionStorage.setItem('neurir-saved-papers',JSON.stringify(savedPapers));}catch{}},[savedPapers]);
  async function runSearch(q=query) {
    if(q.trim().length<2){setError('Enter at least two characters to search.');return;}
    setLoading(true); setError(''); setErrorTitle('Search interrupted'); setData(null); setAdaptiveData(null);
    const params = new URLSearchParams({q:q.trim(),source,limit:'24'});
    if(yearFrom) params.set('year_from',yearFrom);
    if(yearTo) params.set('year_to',yearTo);
    try {
      if(retrievalMode==='adaptive'){
        if(rerank) params.set('rerank','true');
        setAdaptiveData(await adaptiveSearch(API, params));
        fetch(`${API}/api/metrics`).then(x=>x.json()).then(setMetrics).catch(()=>{});
        return;
      }
      const r=await fetch(`${API}/api/search?${params}`);
      const body=await r.json();
      if(!r.ok){ if(r.status===404) setErrorTitle('No results'); throw new Error(body.detail || 'Search could not be completed.'); }
      setData(body);
      fetch(`${API}/api/metrics`).then(x=>x.json()).then(setMetrics).catch(()=>{});
    } catch(e:unknown){if((e as {status?:number})?.status===404)setErrorTitle('No results');setError(apiErrorMessage(e, API, 'Unable to reach NeurIR API. Is the backend running?'));}
    finally{setLoading(false);}
  }
  async function runSimilar(){
    if(paperText.trim().length<10){setError('Paste a title or abstract with at least 10 characters.');return;}
    setLoading(true);setError('');setData(null);
    try {
      const r=await fetch(`${API}/api/similar`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:paperText,limit:20})});
      const body=await r.json(); if(!r.ok)throw new Error(body.detail||'Similarity search failed.');
      setData(body);
    }catch(e:unknown){setError(apiErrorMessage(e, API, 'Unable to reach the API.'));}finally{setLoading(false);}
  }
  async function runLab(q=query) {
    if(q.trim().length<2){setError('Enter a research question of at least two characters for the ranking lab.');return;}
    setLabLoading(true);setError('');setLabData(null);
    const params=new URLSearchParams({q:q.trim(),source,limit:'24'});
    if(yearFrom)params.set('year_from',yearFrom);if(yearTo)params.set('year_to',yearTo);
    try{const r=await fetch(`${API}/api/lab?${params}`);const body=await r.json();if(!r.ok)throw new Error(body.detail||'Ranking lab failed.');setLabData(body);}
    catch(e:unknown){setError(apiErrorMessage(e, API, 'Unable to run the ranking lab.'));}finally{setLabLoading(false);}
  }
  function toggleAdaptiveSave(p:ResultPaper, r:Retrieval){
    toggleSave({id:p.id,title:p.title,abstract:p.abstract,authors:p.authors,year:p.year,venue:p.venue,
      source:p.source as Paper['source'],url:p.url ?? (p.doi?`https://doi.org/${p.doi}`:''),doi:p.doi,
      score:r.score,lexical_score:r.sparse?.score ?? null,dense_score:r.dense?.score ?? null,
      cross_encoder_score:r.rerank_score,rrf_score:r.rrf_score,evidence:p.evidence});
  }
  function toggleSave(paper:Paper){setSavedPapers(prev=>prev.some(p=>p.id===paper.id)?prev.filter(p=>p.id!==paper.id):[paper,...prev]);}
  const papers = showSaved ? savedPapers : data?.papers || [];

  return <div className="app-shell">
    <header className="topbar">
      <a className="brand" href="#" onClick={()=>{setData(null);setAdaptiveData(null);setTab('search');setShowSaved(false)}}><span className="brand-mark">N.</span><span>NeurIR</span></a>
      <div className="topbar-right"><span className="status-dot"></span><span>PUBLIC LITERATURE INDEX</span><button className="saved-link" onClick={()=>{setShowSaved(v=>!v);setTab('search')}}>Saved papers <b>{savedPapers.length.toString().padStart(2,'0')}</b></button></div>
    </header>
    <main>
      <section className="hero">
        <div className="eyebrow"><span>RESEARCH INTELLIGENCE</span><span className="eyebrow-line"></span><span>VOL. 01 / 2026</span></div>
        <h1>Find the paper<br/><em>that moves you forward.</em></h1>
        <p className="hero-copy">A considered search across scientific literature. Combine exact terminology with semantic relevance, inspect the evidence, and follow every result to its source.</p>
        <div className="tab-row" role="tablist">
          <button className={tab==='search'?'active':''} onClick={()=>{setTab('search');setShowSaved(false)}}>Literature search</button>
          <button className={tab==='similar'?'active':''} onClick={()=>setTab('similar')}>Find similar papers</button>
          <button className={tab==='lab'?'active':''} onClick={()=>{setTab('lab');setShowSaved(false)}}>Neural ranking lab</button>
          <button className={tab==='graph'?'active':''} onClick={()=>{setTab('graph');setShowSaved(false)}}>Knowledge graph</button>
          <button className={tab==='efficiency'?'active':''} onClick={()=>setTab('efficiency')}>Efficiency report</button>
          <button className={tab==='system'?'active':''} onClick={()=>setTab('system')}>System & evaluation</button>
        </div>
      </section>

      {tab==='search' && <section className="search-panel">
        <form className="search-form" onSubmit={e=>{e.preventDefault();setShowSaved(false);runSearch()}}>
          <label className="search-label" htmlFor="query">YOUR RESEARCH QUESTION</label>
          <div className="search-input-row"><input id="query" value={query} onChange={e=>setQuery(e.target.value)} placeholder="e.g. mechanisms of CDK4/6 inhibitor resistance" /><button className="search-button" type="submit" disabled={loading}>{loading?'Searching':'Search literature'} <span>↗</span></button></div>
          <div className="filter-row">
            <label>Source <select value={source} onChange={e=>setSource(e.target.value)}><option value="all">All sources</option><option value="arxiv">arXiv</option><option value="europe-pmc">Europe PMC / PubMed</option><option value="crossref">Crossref</option></select></label>
            <label>Year from <input type="number" min="1900" max="2100" placeholder="Any" value={yearFrom} onChange={e=>setYearFrom(e.target.value)}/></label>
            <label>Year to <input type="number" min="1900" max="2100" placeholder="Any" value={yearTo} onChange={e=>setYearTo(e.target.value)}/></label>
            <label className="mode-toggle">Retrieval <select aria-label="Retrieval mode" value={retrievalMode} onChange={e=>setRetrievalMode(e.target.value as 'adaptive'|'classic')}><option value="adaptive">Adaptive (query-aware)</option><option value="classic">Classic hybrid</option></select></label>
            {retrievalMode==='adaptive' && <label className="mode-toggle" title="Reorders the top 50 with a cross-encoder (NEURIR_ADAPTIVE_CROSS_ENCODER_MODEL). Adds seconds per query; reported as unavailable if the model is not installed."><input type="checkbox" checked={rerank} onChange={e=>setRerank(e.target.checked)}/> Rerank top results (slower)</label>}
            <span className="filter-note">{retrievalMode==='adaptive'?'Understanding · BM25F + bi-encoder · CombSUM or RRF fusion · identifier, title and author lookups':'Lexical retrieval · RRF fusion'}</span>
          </div>
        </form>
        {!data && !adaptiveData && !loading && <div className="example-row"><span>TRY A SEARCH</span>{examples.map(x=><button key={x} onClick={()=>{setQuery(x);runSearch(x)}}>{x}</button>)}</div>}
      </section>}

      {tab==='similar' && <section className="search-panel similar-panel"><label className="search-label" htmlFor="papertext">PASTE A PAPER TITLE OR ABSTRACT</label><textarea id="papertext" value={paperText} onChange={e=>setPaperText(e.target.value)} placeholder="Paste a paper title, abstract, or a short description of the research you want to explore..." /><div className="panel-bottom"><span>NeurIR extracts a compact research query and searches three public scholarly sources.</span><button className="search-button" onClick={runSimilar} disabled={loading}>{loading?'Finding papers':'Find similar papers'} <span>↗</span></button></div></section>}

      {tab==='lab' && <RankingLab query={query} setQuery={setQuery} source={source} setSource={setSource} yearFrom={yearFrom} setYearFrom={setYearFrom} yearTo={yearTo} setYearTo={setYearTo} runLab={runLab} loading={labLoading} data={labData} />}
      {tab==='graph' && <Suspense fallback={<div className="loading-line"><span></span>Loading the graph explorer…</div>}><KnowledgeGraph /></Suspense>}
      {tab==='system' && <SystemPanel />}
      {tab==='efficiency' && <section className="metrics-panel"><div><span className="metric-label">RECORDED REQUESTS</span><strong>{metrics?.requests_recorded ?? '—'}</strong><p>Since API process start</p></div><div><span className="metric-label">P95 LATENCY</span><strong>{metrics?`${metrics.latency_ms.p95} ms`:'—'}</strong><p>Observed request wall time</p></div><div><span className="metric-label">ESTIMATED ENERGY</span><strong>{metrics?`${metrics.estimated_wh_total} Wh`:'—'}</strong><p>Configured CPU power model</p></div><div><span className="metric-label">ESTIMATED CARBON</span><strong>{metrics?`${metrics.estimated_gco2_total} g`:'—'}</strong><p>Regional factor assumption</p></div><p className="metric-disclaimer">These are engineering estimates based on a constant CPU-watt assumption, not hardware-metered measurements. Use RAPL or CodeCarbon and a documented protocol before publishing sustainability claims.</p><button className="outline-button" onClick={()=>fetch(`${API}/api/metrics`).then(r=>r.json()).then(setMetrics)}>Refresh report</button></section>}

      {error && <div className="error-banner" role="alert"><strong>{errorTitle}</strong><span>{error}</span></div>}
      {loading && <div className="loading-line"><span></span>{retrievalMode==='adaptive'&&tab==='search'?'Interpreting the query, searching live sources and the knowledge graph, ranking with neural models…':'Contacting public literature sources and ranking results…'}</div>}
      {!showSaved && tab==='search' && adaptiveData && <AdaptiveResults data={adaptiveData} isSaved={id=>savedPapers.some(p=>p.id===id)} onToggleSave={toggleAdaptiveSave} />}
      {(showSaved || (data && (tab==='search'||tab==='similar'))) && <section className="results-section">
        <div className="results-heading"><div><div className="eyebrow compact"><span>RESULTS</span><span className="eyebrow-line"></span><span>{showSaved?'SESSION COLLECTION':`${data?.elapsed_ms ?? '—'} MS`}</span></div><h2>{showSaved?'Saved papers':`Research on “${data?.query ?? ''}”`}</h2><p>{showSaved?`${papers.length} papers saved in this browser session`:`${papers.length} papers shown · ${data?.total ?? 0} candidates retrieved · ${data?.mode ?? ''}`}</p></div><button className="outline-button" onClick={()=>{setShowSaved(v=>!v)}}>{showSaved?'All results':'Show saved'}</button></div>
        {!showSaved && data?.note && <p className="source-note">{data.note}</p>}
        {papers.length===0 && <div className="empty-state">{showSaved?'No saved papers in this result set.':'No papers matched these filters.'}</div>}
        {!showSaved && data?.diagnostics && <div className="run-diagnostics"><div className="diag-heading"><strong>Retrieval run diagnostics</strong><span>LIVE REQUEST</span></div><div className="diag-stats"><div><span>CANDIDATES</span><strong>{data.diagnostics.candidate_count ?? data.total}</strong></div><div><span>ARXIV RECORDS</span><strong>{data.diagnostics.source_records?.['arXiv'] ?? '—'}</strong></div><div><span>EUROPE PMC</span><strong>{data.diagnostics.source_records?.['Europe PMC'] ?? '—'}</strong></div><div><span>CROSSREF</span><strong>{data.diagnostics.source_records?.['Crossref'] ?? '—'}</strong></div><div><span>QUERY TOKENS</span><strong>{data.diagnostics.unique_query_tokens ?? '—'}</strong></div></div><p>Ranking mode: {data.mode}. Fusion: {data.diagnostics.fusion || '—'} with k={data.diagnostics.rrf_constant_k ?? '—'}. Dense model: {data.diagnostics.dense_enabled ? 'active' : data.diagnostics.dense_status || 'unavailable'}. Cross-encoder: {data.diagnostics.cross_encoder_enabled ? 'active' : data.diagnostics.cross_encoder_status || 'unavailable'}. Scoring time: {data.diagnostics.timings?.scoring_ms ?? '—'} ms.</p></div>}
        <div className="paper-list">{papers.map((p,i)=><article className="paper" key={p.id}>
          <div className="paper-index">{String(i+1).padStart(2,'0')}</div><div className="paper-content">
            <div className="paper-meta"><span className={p.source==='arXiv'?'source-arxiv':p.source==='Europe PMC'?'source-pmc':'source-crossref'}>{p.source}</span><span>{p.year||'Year unavailable'}</span><span>{p.venue}</span>{p.citation_count!=null&&<span>{p.citation_count.toLocaleString()} citations</span>}</div>
            <h3><a href={p.url} target="_blank" rel="noreferrer">{p.title}</a></h3>
            <p className="authors">{p.authors.slice(0,5).join(', ')}{p.authors.length>5?' et al.':''}</p>
            <p className="abstract">{p.abstract||'The provider did not supply an abstract for this record.'}</p>
            <div className="evidence"><span>RELEVANT PASSAGE</span><p>{p.evidence||p.abstract.slice(0,280)}</p></div>
            <details className="score-details"><summary>How this paper was ranked</summary><div className="score-grid"><div><span>HYBRID DISPLAY SCORE</span><strong>{p.score.toFixed(4)}</strong></div><div><span>LEXICAL COMPOSITE</span><strong>{p.lexical_score == null ? 'Not run' : p.lexical_score.toFixed(4)}</strong></div><div><span>DENSE COSINE</span><strong>{p.dense_score == null ? 'Model unavailable' : p.dense_score.toFixed(4)}</strong></div><div><span>CROSS-ENCODER LOGIT</span><strong>{p.cross_encoder_score == null ? 'Model unavailable' : p.cross_encoder_score.toFixed(4)}</strong></div><div><span>TITLE BM25 (RAW)</span><strong>{p.score_components?.title_bm25_raw ?? '—'}</strong></div><div><span>ABSTRACT BM25 (RAW)</span><strong>{p.score_components?.abstract_bm25_raw ?? '—'}</strong></div><div><span>QUERY COVERAGE</span><strong>{p.score_components?.query_coverage == null ? '—' : `${(p.score_components.query_coverage*100).toFixed(0)}%`}</strong></div><div><span>RRF CONTRIBUTION</span><strong>{p.rrf_score == null ? '—' : p.rrf_score.toFixed(5)}</strong></div></div><div className="term-audit"><span>RANK POSITIONS</span><p>Lexical #{p.rank_details?.lexical_rank ?? '—'} · Dense #{p.rank_details?.dense_rank ?? 'not run'} · Cross-encoder #{p.rank_details?.cross_encoder_rank ?? 'not run'}</p><span>MATCHED QUERY TERMS</span><p>{p.score_components?.matched_query_terms?.length ? p.score_components.matched_query_terms.join(' · ') : 'No exact query-token overlap in title or abstract.'}</p><span>UNMATCHED QUERY TERMS</span><p>{p.score_components?.unmatched_query_terms?.length ? p.score_components.unmatched_query_terms.join(' · ') : 'Every query term appears in title or abstract.'}</p><p>Lexical composite = 0.55 × scaled title BM25 + 0.30 × scaled abstract BM25 + 0.15 × query-term coverage. BM25 components are scaled within this live candidate set. Dense similarity is cosine similarity between normalized embeddings. Cross-encoder values are model relevance logits. RRF combines ranks, not raw scores; none of these is a calibrated probability.</p></div></details>
            <div className="paper-footer"><a href={p.url} target="_blank" rel="noreferrer">Read at source ↗</a>{p.doi&&<a href={`https://doi.org/${p.doi}`} target="_blank" rel="noreferrer">DOI ↗</a>}{showSaved?<button className="save-button" onClick={()=>toggleSave(p)}>Remove from session</button>:<button className={savedPapers.some(saved=>saved.id===p.id)?'save-button saved':'save-button'} onClick={()=>toggleSave(p)}>{savedPapers.some(saved=>saved.id===p.id)?'Saved':'Save paper'}</button>}<span className="relevance">RRF {p.score.toFixed(3)}</span></div>
          </div>
        </article>)}</div>
        <div className="results-foot">{showSaved?'Saved papers are retained for this browser tab session, including across new searches.':'Results are retrieved live from arXiv, Europe PMC and Crossref. Relevance scores are ranking signals, not calibrated probabilities.'}</div>
      </section>}
      <section className="method-strip"><div><span className="method-no">01</span><div><strong>Search broadly</strong><p>Exact terminology and scientific phrasing.</p></div></div><div><span className="method-no">02</span><div><strong>Rank transparently</strong><p>Independent lexical and semantic lists, fused, with every score shown.</p></div></div><div><span className="method-no">03</span><div><strong>Trace the evidence</strong><p>Abstract snippets and direct source links.</p></div></div></section>
    </main>
    <footer><span>NEURIR © 2026</span><span>BUILT FOR THE SCIENTIFIC RECORD</span><a href={`${API}/docs`} target="_blank" rel="noreferrer">API DOCUMENTATION ↗</a></footer>
  </div>;
}


function RankingLab({query,setQuery,source,setSource,yearFrom,setYearFrom,yearTo,setYearTo,runLab,loading,data}:any){
  return <section className="lab-page">
    <div className="system-intro"><div className="eyebrow compact"><span>MODEL ABLATION</span><span className="eyebrow-line"></span><span>LIVE CANDIDATES</span></div><h2>Inspect how ranking models disagree.</h2><p>Run multiple retrieval strategies over the same source results. Compare rank positions, raw score families, matched query terms and the movement caused by hybrid fusion. This is a per-query diagnostic, not a substitute for benchmark evaluation.</p></div>
    <form className="lab-controls" onSubmit={e=>{e.preventDefault();runLab()}}><label>RESEARCH QUESTION<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="e.g. graph neural networks for drug discovery"/></label><div className="lab-filter-row"><label>Source<select value={source} onChange={e=>setSource(e.target.value)}><option value="all">All sources</option><option value="arxiv">arXiv</option><option value="europe-pmc">Europe PMC</option><option value="crossref">Crossref</option></select></label><label>Year from<input type="number" value={yearFrom} onChange={e=>setYearFrom(e.target.value)} placeholder="Any"/></label><label>Year to<input type="number" value={yearTo} onChange={e=>setYearTo(e.target.value)} placeholder="Any"/></label><button className="search-button" type="submit" disabled={loading}>{loading?'Running models':'Run comparison'} <span>↗</span></button></div></form>
    {loading&&<div className="loading-line">Retrieving one candidate set and evaluating available rankers…</div>}
    {data&&<><div className="lab-summary"><div><span>CANDIDATES</span><strong>{data.candidate_count}</strong></div><div><span>REQUEST TIME</span><strong>{data.request_elapsed_ms ?? data.elapsed_ms} ms</strong></div><div><span>SCORING TIME</span><strong>{data.timings?.scoring_ms ?? '—'} ms</strong></div><div><span>RRF CONSTANT</span><strong>{data.rrf_constant_k}</strong></div></div>
      <div className="model-status-list">{data.variants.map((v:any)=><div key={v.name}><div><strong>{v.name}</strong><span>{v.candidate_count} ranked candidates</span></div><p>{v.name==='Lexical (BM25 + coverage)'?'Title/abstract BM25 plus explicit query-term coverage.':v.name==='Dense bi-encoder'?'Independent query and document embeddings compared with cosine similarity.':v.name==='Cross-encoder reranker'?'The model reads query and document together and emits a relevance logit.':'Reciprocal Rank Fusion combines the available rank lists without mixing raw score scales.'}</p></div>)}{data.unavailable_models?.map((m:any)=><div key={m.name} className="model-unavailable"><div><strong>{m.name}</strong><span>Not active</span></div><p>{m.reason}. To enable neural models, install <code>backend/requirements-neural.txt</code> and restart the API. First use may download model weights.</p></div>)}</div>
      {data.variants.map((v:any)=><div className="lab-variant" key={v.name}><div className="lab-variant-heading"><div><span>RANKER</span><h3>{v.name}</h3></div><span>TOP {v.top_results.length} / {v.candidate_count}</span></div><div className="lab-table-wrap"><table className="lab-table"><thead><tr><th>Rank</th><th>Paper</th><th>Score</th><th>Lexical rank</th><th>Rank movement</th><th>Matched terms</th></tr></thead><tbody>{v.top_results.map((p:any)=><tr key={p.id}><td>{String(p.rank).padStart(2,'0')}</td><td><a href={p.url} target="_blank" rel="noreferrer">{p.title}</a><small>{p.source} · {p.year||'Year unavailable'}</small></td><td>{Number(p.score).toFixed(4)}</td><td>{p.lexical_rank ?? '—'}</td><td className={p.rank_delta_vs_lexical>0?'rank-up':p.rank_delta_vs_lexical<0?'rank-down':''}>{p.rank_delta_vs_lexical>0?`↑ ${p.rank_delta_vs_lexical}`:p.rank_delta_vs_lexical<0?`↓ ${Math.abs(p.rank_delta_vs_lexical)}`:'—'}</td><td>{p.matched_query_terms?.length?p.matched_query_terms.join(', '):'No exact overlap'}</td></tr>)}</tbody></table></div></div>)}
      <p className="lab-method-note">{data.method_note} Positive movement means the paper ranks higher than in the lexical baseline. Cross-encoder logits and cosine similarities have different scales and should not be compared numerically.</p>
    </>}
  </section>
}


function SystemPanel(){
  const [details,setDetails]=useState<any>(null);
  const [err,setErr]=useState('');
  useEffect(()=>{fetch(`${API}/api/diagnostics`).then(r=>{if(!r.ok)throw new Error('Diagnostics endpoint unavailable');return r.json()}).then(setDetails).catch(e=>setErr(e.message));},[]);
  const stages=details?.pipeline||[
    {step:1,name:'Query intake',detail:'Validate and normalize the user query.'},
    {step:2,name:'Candidate retrieval',detail:'Query configured open literature APIs concurrently.'},
    {step:3,name:'Normalization',detail:'Unify provider records and apply filters.'},
    {step:4,name:'Lexical ranking',detail:'Score title and abstract with BM25.'},
    {step:5,name:'Rank fusion',detail:'Combine rankings with Reciprocal Rank Fusion.'},
    {step:6,name:'Evidence extraction',detail:'Select a query-relevant abstract sentence.'},
    {step:7,name:'Response & telemetry',detail:'Return ranked papers and diagnostics.'}
  ];
  const metrics=[
    ['nDCG@10','Ranking quality near the top, with graded relevance labels.'],
    ['Recall@K','Fraction of all known relevant documents found in the first K results.'],
    ['MRR@10','Reciprocal rank of the first relevant result, averaged across queries.'],
    ['MAP','Mean average precision across the ranked relevant documents.']
  ];
  return <section className="system-page">
    <div className="system-intro"><div className="eyebrow compact"><span>METHODS NOTE</span><span className="eyebrow-line"></span><span>NEURIR 0.3</span></div><h2>Make the retrieval process inspectable.</h2><p>Follow a query from public scholarly sources through candidate scoring and rank fusion. The page separates live system telemetry from scientific retrieval-quality evaluation.</p></div>
    <div className="system-section-title"><span>01 / DATA SOURCES</span><h3>Connected scholarly services</h3></div>
    <div className="source-table"><div className="source-row source-head"><span>PROVIDER</span><span>WHAT IT CONTRIBUTES</span><span>CONNECTION</span></div>{(details?.data_sources||[]).map((d:any)=><div className="source-row" key={d.name}><strong>{d.name}</strong><span>{d.coverage}</span><a href={d.url} target="_blank" rel="noreferrer">{d.status} ↗</a></div>)}</div>
    <div className="system-section-title"><span>02 / RETRIEVAL PIPELINE</span><h3>From question to ranked evidence</h3><p>Each stage emits an inspectable artifact. Candidate counts and component scores are returned with each search response.</p></div>
    <div className="pipeline-list">{stages.map((stage:any,i:number)=><div className="pipeline-stage" key={stage.step}><div className="stage-num">{String(stage.step).padStart(2,'0')}</div><div className="stage-body"><strong>{stage.name}</strong><p>{stage.detail}</p></div><div className="stage-output"><span>STAGE {String(stage.step).padStart(2,'0')}</span>{i===0?'Query':i===1?'Candidate set':i===2?'Unified records':i===3?'Lexical scores':i===4?'Ranked list':i===5?'Evidence snippet':i===6?'Scoring diagnostics':'JSON + telemetry'}</div></div>)}</div>
    <div className="system-section-title"><span>03 / HOW RANKING WORKS</span><h3>Reciprocal Rank Fusion</h3><p>When multiple rankers are available, RRF merges their positions without assuming that their raw scores share a scale.</p></div>
    <div className="formula-panel"><div><span>FUSION FORMULA</span><code>RRF(d) = Σ 1 / (k + rankᵢ(d))</code><p>Current constant: k = 60. Each ranker contributes according to the candidate's position in its ranked list.</p></div><div><span>WHAT THE UI EXPOSES</span><ul><li>Lexical score and rank signal</li><li>Optional dense cosine similarity</li><li>Raw RRF contribution and normalized display score</li><li>Evidence sentence selected from the abstract</li></ul></div></div>
    <div className="system-section-title"><span>04 / EVALUATION PROTOCOL</span><h3>Accuracy must be measured against relevance labels.</h3><p>NeurIR intentionally does not display made-up accuracy percentages. The current app is connected to live sources, but live result counts and score values alone cannot establish retrieval accuracy.</p></div>
    <div className="eval-grid">{metrics.map(([name,desc])=><div className="eval-metric" key={name}><span>QUALITY METRIC</span><strong>{name}</strong><p>{desc}</p></div>)}</div>
    <div className="evaluation-status"><div><span className="status-label">CURRENT EVALUATION STATUS</span><strong>Instrumentation ready · benchmark pending</strong><p>To publish quality scores, run fixed queries against a fixed corpus with manually judged qrels, or use a benchmark such as BEIR. Store the dataset version, query set, qrels, model version, top-k, and run date alongside every report.</p></div><a href="https://github.com/beir-cellar/beir" target="_blank" rel="noreferrer">BEIR benchmark ↗</a></div>
    <div className="system-section-title"><span>05 / CURRENT LIMITATIONS</span><h3>What this release does and does not claim</h3></div>
    <div className="limitations-list">{(details?.limitations||['Live API retrieval is not a locally indexed million-paper corpus.','Optional neural models require the neural dependencies and first-run model downloads.','Quality metrics require human relevance judgments and an evaluation run.','Energy and carbon figures are estimates until hardware-metered.']).map((item:string,i:number)=><div key={item}><span>{String(i+1).padStart(2,'0')}</span><p>{item}</p></div>)}</div>
    {err&&<p className="source-note">{err}</p>}
    <p className="system-footnote">Source API documentation: <a href="https://github.com/arXiv/arxiv-docs/blob/develop/source/help/api/user-manual.md" target="_blank" rel="noreferrer">arXiv API manual</a> · <a href="https://europepmc.org/RestfulWebService" target="_blank" rel="noreferrer">Europe PMC REST API</a>.</p>
  </section>
}
