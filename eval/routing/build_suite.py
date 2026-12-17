"""Build the metadata-derived part of the routing suite from REAL SciFact metadata.

    python eval/routing/build_suite.py      # writes eval/routing/cases_metadata.jsonl

Every case is generated deterministically (seed 42) from the BEIR SciFact corpus and the
Semantic Scholar metadata fetched by eval/benchmark/datasets.py. The expected intent,
strategy and entities follow from the template (a DOI query is an identifier lookup);
the target documents come from metadata (the paper with that DOI, the papers listing
that author). These are NOT relevance judgments and are kept apart from BEIR qrels.
Hand-written cases live in cases_hand.jsonl.
"""
from __future__ import annotations

import collections
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "eval" / "data" / "scifact"
OUT = Path(__file__).resolve().parent / "cases_metadata.jsonl"
SEED = 42
STOP = set("a an the of and or in on for to with by from at as is are was were be been this that these those its their "
           "using use via into during after before between among within without vs".split())


def topic_words(title: str, n: int = 4) -> str:
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]+", title) if w.lower() not in STOP and len(w) > 3]
    return " ".join(words[:n]).lower()


def main():
    rng = random.Random(SEED)
    corpus = {}
    for line in (DATA / "corpus.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        corpus[str(r["_id"])] = r
    meta = {}
    for line in (DATA / "s2_metadata.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        if r.get("s2"):
            meta[r["_id"]] = r["s2"]
    ids = sorted(meta, key=int)
    cases = []

    def add(category, query, *, intent=None, strategy=None, entities=None, targets=None, success="rank1", note=""):
        cases.append({"id": f"{category}-{len([c for c in cases if c['category'] == category]) + 1:03d}",
                      "category": category, "query": query, "expected_intent": intent, "expected_strategy": strategy,
                      "expected_entities": entities or {}, "target_doc_ids": targets or [], "success": success,
                      "provenance": "template:scifact+semantic-scholar", "note": note})

    titled = [d for d in ids if len((corpus[d].get("title") or "").split()) >= 6]
    for d in rng.sample(titled, 40):
        add("exact_title", corpus[d]["title"], intent="known_item", strategy="known_item", targets=[d])
    for d in rng.sample(titled, 15):
        add("quoted_title", f"\"{corpus[d]['title']}\"", intent="known_item", strategy="known_item", targets=[d])

    with_doi = [d for d in ids if (meta[d].get("externalIds") or {}).get("DOI")]
    for n, d in enumerate(rng.sample(with_doi, 30)):
        doi = meta[d]["externalIds"]["DOI"]
        q = doi if n < 10 else (f"https://doi.org/{doi}" if n < 20 else f"doi:{doi}")
        add("doi", q, intent="known_item", strategy="identifier_lookup", entities={"doi": [doi.lower()]}, targets=[d])
    with_pmid = [d for d in ids if (meta[d].get("externalIds") or {}).get("PubMed")]
    for d in rng.sample(with_pmid, 15):
        pmid = meta[d]["externalIds"]["PubMed"]
        add("pmid", f"PMID {pmid}", intent="known_item", strategy="identifier_lookup", entities={"pmid": [pmid]}, targets=[d])
    for d in [d for d in ids if (meta[d].get("externalIds") or {}).get("ArXiv")]:
        ax = meta[d]["externalIds"]["ArXiv"]
        add("arxiv", f"arXiv:{ax}", intent="known_item", strategy="identifier_lookup", entities={"arxiv": [ax.lower()]},
            targets=[d])

    # Authors: distinctive names (surname shared by no other author) with 3-10 papers in the corpus.
    papers_by = collections.defaultdict(list)
    for d in ids:
        for a in meta[d].get("authors") or []:
            if a.get("name"):
                papers_by[a["name"]].append(d)
    surnames = collections.Counter(n.split()[-1] for n in papers_by)
    pool = sorted(n for n, ps in papers_by.items() if 3 <= len(set(ps)) <= 10 and surnames[n.split()[-1]] == 1
                  and re.fullmatch(r"[A-Z]\.(?: [A-Z]\.)* [A-Z][a-z]+(?:[- ][A-Z][a-z]+)?", n))
    chosen = rng.sample(pool, 30)
    for n, name in enumerate(chosen):
        papers = sorted(set(papers_by[name]), key=int)
        q = f"papers by {name}" if n < 15 else f"{name} et al."
        add("author", q, intent="author", strategy="author", entities={"authors": [name]}, targets=papers,
            success="recall@10")
    for name in rng.sample([n for n in pool if n not in chosen], 15):
        d = rng.choice(sorted(set(papers_by[name]), key=int))
        add("author_topic", f"{name.split()[-1]} et al. {topic_words(corpus[d]['title'])}", intent="author",
            strategy="author", entities={"authors": [name.split()[-1]]}, targets=[d], success="rank<=10",
            note="surname only, as users often type it")

    dated = [d for d in titled if meta[d].get("year") and 1990 <= meta[d]["year"] <= 2020]
    for n, d in enumerate(rng.sample(dated, 30)):
        y = meta[d]["year"]
        t = topic_words(corpus[d]["title"], 5)
        if n < 10:
            q, ent = f"{t} published in {y}", {"year_from": y, "year_to": y}
        elif n < 20:
            q, ent = f"{t} since {y - 2}", {"year_from": y - 2, "year_to": None}
        else:
            q, ent = f"{t} between {y - 3} and {y + 1}", {"year_from": y - 3, "year_to": y + 1}
        add("year", q, entities=ent, targets=[d], success="rank<=10+in_range")

    # Negative controls: BEIR SciFact claims are scientific claims by construction; none asks
    # for an author, a publication date or an identifier.
    claims = [json.loads(l) for l in (DATA / "queries.jsonl").open(encoding="utf-8")]
    for c in rng.sample(claims, 150):
        add("claim_negative", c["text"], entities={"authors": [], "year_from": None, "year_to": None, "institutions": []},
            success="none", note="BEIR SciFact claim; must not trigger author, date or identifier routing")
    for c in cases:
        if c["category"] == "claim_negative":
            c["provenance"] = "beir:scifact-claims"
    OUT.write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in cases) + "\n", encoding="utf-8")
    print(f"wrote {len(cases)} cases to {OUT.relative_to(ROOT)}: {dict(collections.Counter(c['category'] for c in cases))}")


if __name__ == "__main__":
    main()
