"""Build the INDEPENDENT routing evaluation set (Phase 3.2).

    python eval/routing/build_independent.py      # writes independent_metadata.jsonl

The development suite (cases_metadata.jsonl + cases_hand.jsonl) was used to fix query
understanding in Phase 3.1, so its results are in-sample. This set is built afterwards and is
never used to change the system:

* papers: SciFact documents that no development case targets;
* authors: names that no development case mentions (full name or surname);
* claims: SciFact claims that are not among the 150 development negatives;
* NFCorpus TRAIN queries as a second, out-of-domain negative control (nutrition and medicine
  topics written by non-specialists); test queries are not used;
* phrasings: templates that differ from the development templates (e.g. "publications of X",
  "pubmed 123", "<topic> after 2012", "<topic> 2005-2008"), so wording is not shared.

arXiv is omitted: the SciFact corpus has 9 papers with arXiv IDs and the development set uses all
of them. Seed 20261217 (the development set used 42). Expected labels follow from the template
and the metadata; they are routing and known-item labels, NOT relevance judgments.
"""
from __future__ import annotations

import collections
import json
import random
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / "eval" / "data"
OUT = HERE / "independent_metadata.jsonl"
SEED = 20261217
STOP = set("a an the of and or in on for to with by from at as is are was were be been this that these those its their "
           "using use via into during after before between among within without vs".split())


def topic_words(title: str, n: int = 4) -> str:
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]+", title) if w.lower() not in STOP and len(w) > 3]
    return " ".join(words[:n]).lower()


def main():
    rng = random.Random(SEED)
    dev = [json.loads(l) for l in (HERE / "cases_metadata.jsonl").open(encoding="utf-8") if l.strip()]
    dev_docs = {d for c in dev for d in c["target_doc_ids"]}
    dev_names = {n for c in dev for n in c["expected_entities"].get("authors", [])}
    dev_surnames = {n.split()[-1].lower() for n in dev_names}
    dev_claims = {c["query"] for c in dev if c["category"] == "claim_negative"}

    corpus = {str(r["_id"]): r for r in map(json.loads, (DATA / "scifact" / "corpus.jsonl").open(encoding="utf-8"))}
    meta = {}
    for line in (DATA / "scifact" / "s2_metadata.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        if r.get("s2"):
            meta[r["_id"]] = r["s2"]
    ids = sorted((d for d in meta if d not in dev_docs), key=int)
    cases = []

    def add(category, query, *, intent=None, strategy=None, entities=None, targets=None, success="rank1", note="",
            provenance="template:scifact+semantic-scholar (independent)"):
        n = sum(1 for c in cases if c["category"] == category) + 1
        cases.append({"id": f"ind-{category}-{n:03d}", "category": category, "query": query, "expected_intent": intent,
                      "expected_strategy": strategy, "expected_entities": entities or {}, "target_doc_ids": targets or [],
                      "success": success, "provenance": provenance, "note": note})

    titled = [d for d in ids if len((corpus[d].get("title") or "").split()) >= 6]
    picks = rng.sample(titled, 70)
    for d in picks[:35]:  # pasted title, lower-cased and without final punctuation
        add("exact_title", corpus[d]["title"].lower().rstrip(" ."), intent="known_item", strategy="known_item", targets=[d])
    for d in picks[35:50]:
        add("quoted_title", f"find \"{corpus[d]['title']}\"", intent="known_item", strategy="known_item", targets=[d])

    with_doi = [d for d in ids if (meta[d].get("externalIds") or {}).get("DOI")]
    for n, d in enumerate(rng.sample(with_doi, 25)):
        doi = meta[d]["externalIds"]["DOI"]
        q = f"DOI {doi}" if n < 10 else (f"paper {doi}" if n < 18 else f"http://dx.doi.org/{doi}")
        add("doi", q, intent="known_item", strategy="identifier_lookup", entities={"doi": [doi.lower()]}, targets=[d])
    with_pmid = [d for d in ids if (meta[d].get("externalIds") or {}).get("PubMed")]
    for n, d in enumerate(rng.sample(with_pmid, 15)):
        pmid = meta[d]["externalIds"]["PubMed"]
        add("pmid", f"pubmed {pmid}" if n < 8 else f"pmid:{pmid}", intent="known_item", strategy="identifier_lookup",
            entities={"pmid": [pmid]}, targets=[d])

    papers_by = collections.defaultdict(set)
    for d in meta:
        for a in meta[d].get("authors") or []:
            if a.get("name"):
                papers_by[a["name"]].add(d)
    surnames = collections.Counter(n.split()[-1] for n in papers_by)
    pool = sorted(n for n, ps in papers_by.items()
                  if 3 <= len(ps) <= 10 and surnames[n.split()[-1]] == 1 and n not in dev_names
                  and n.split()[-1].lower() not in dev_surnames
                  and re.fullmatch(r"(?:[A-Z]\.\s?)+ ?[A-Z][a-z]+(?:-[A-Z][a-z]+)?|[A-Z][a-z]+ (?:[A-Z]\. )?[A-Z][a-z]+", n))
    chosen = rng.sample(pool, min(40, len(pool)))
    for n, name in enumerate(chosen[:25]):
        q = f"publications of {name}" if n < 9 else (f"articles authored by {name}" if n < 17 else f"{name} papers")
        add("author", q, intent="author", strategy="author", entities={"authors": [name]},
            targets=sorted(papers_by[name], key=int), success="recall@10")
    for name in chosen[25:40]:
        d = rng.choice(sorted(papers_by[name], key=int))
        add("author_topic", f"{topic_words(corpus[d]['title'])} by {name}", intent="author", strategy="author",
            entities={"authors": [name]}, targets=[d], success="rank<=10", note="topic, then 'by' and the full name")

    dated = [d for d in titled if d not in picks and meta[d].get("year") and 1990 <= meta[d]["year"] <= 2020]
    for n, d in enumerate(rng.sample(dated, 30)):
        y, t = meta[d]["year"], topic_words(corpus[d]["title"], 5)
        if n < 8:
            q, ent = f"{t} from {y}", {"year_from": y, "year_to": y}
        elif n < 16:
            q, ent = f"{t} after {y - 1}", {"year_from": y, "year_to": None}
        elif n < 23:
            q, ent = f"{t} {y - 2}-{y + 1}", {"year_from": y - 2, "year_to": y + 1}
        else:
            q, ent = f"{t} before {y + 1}", {"year_from": None, "year_to": y}
        add("year", q, entities=ent, targets=[d], success="rank<=10+in_range")

    claims = [c["text"] for c in map(json.loads, (DATA / "scifact" / "queries.jsonl").open(encoding="utf-8"))
              if c["text"] not in dev_claims]
    for c in rng.sample(claims, 150):
        add("claim_negative", c, entities={"authors": [], "year_from": None, "year_to": None, "institutions": []},
            success="none", provenance="beir:scifact-claims (not in dev)",
            note="scientific claim; must not trigger author, date or identifier routing")
    train_q = {l.split("\t")[0] for l in (DATA / "nfcorpus" / "qrels" / "train.tsv").open(encoding="utf-8")}
    nf = sorted(q["text"] for q in map(json.loads, (DATA / "nfcorpus" / "queries.jsonl").open(encoding="utf-8"))
                if q["_id"] in train_q)
    for q in rng.sample(nf, 100):
        add("nfcorpus_negative", q, entities={"authors": [], "year_from": None, "year_to": None, "institutions": []},
            success="none", provenance="beir:nfcorpus-train-queries",
            note="consumer-health query; must not trigger author, date or identifier routing")

    OUT.write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in cases) + "\n", encoding="utf-8")
    overlap = {c["query"] for c in cases} & {c["query"] for c in dev}
    print(f"wrote {len(cases)} cases: {dict(collections.Counter(c['category'] for c in cases))}; "
          f"query overlap with dev: {len(overlap)}; target overlap with dev: "
          f"{len({d for c in cases for d in c['target_doc_ids']} & dev_docs)}; author pool {len(pool)}")


if __name__ == "__main__":
    main()
