# Independent routing set: label verification (Phase 3.2)

Checked by the assistant on 2026-12-17, before the system was run on this set. These checks were not
performed by a human reviewer.

**Automated checks (all cases)**
- No query text is shared with the development suite (0 of 410 metadata cases, 0 of 48 hand-written cases).
- No development paper is the sole target of an independent case. 13 documents appear in both suites, only
  inside the paper lists of new authors.
- No author name or surname used in the development suite appears in the independent author cases.
- Identifier cases: the Semantic Scholar title was compared with the BEIR corpus title for every DOI and PMID
  case. One fell below 0.8 similarity (`ind-doi-019`). On inspection the corpus title only adds a
  study-group subtitle, so the label is kept.

**Manual sample (32 metadata cases, stratified, seed 7)**

The sample covered 4 exact titles, 3 quoted titles, 4 DOIs, 3 PMIDs, 4 author, 4 author+topic and 5 year
cases, plus 3 SciFact claims and 3 NFCorpus queries.

For each case the query, the expected entities and the target paper's corpus title, year, DOI, PMID and
author list were read side by side:
- Every identifier matched its target's metadata.
- Every author appeared in each target's author list.
- Every year range contained the target's year.
- Every title query reproduced its target's title.
- No negative control asked for an author, date or identifier.

Notes:
- `ind-doi-012` gives a *Psychoneuroendocrinology* DOI for a paper titled "The Mouse Brain in Stereotaxic
  Coordinates" (J. Konsman, 2003). This is consistent with a journal review of the atlas, so the label is
  consistent with its metadata and is kept.
- Topic words are produced by an ASCII regular expression, so non-ASCII words are clipped (for example
  "Krüppel" becomes "ppel"). This makes some author+topic queries slightly harder; it is not a label error.

**Hand-written cases (48):** labels were written before the system was run and follow the development
suite's conventions. Institution queries expect intent `author` with an institution entity, and methodology
and dataset queries expect strategy `structured`.
