"""Download public benchmark data and the real metadata used to build its knowledge graph.

Nothing here creates relevance labels. Queries, documents and qrels come unchanged
from the BEIR distribution (Thakur et al., 2021); metadata comes from Semantic
Scholar (authors, references, fields of study) and Europe PMC (MeSH headings,
keywords). Everything is written under eval/data/, which is git-ignored.

    python eval/benchmark/datasets.py download scifact
    python eval/benchmark/datasets.py metadata scifact      # slow: rate-limited public APIs
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import zipfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1] / "data"
BEIR_URL = "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/{name}.zip"
# SHA-256 of the archives as downloaded on 2026-12-16; a mismatch stops the run so a
# silently changed benchmark can never be compared with earlier results.
CHECKSUMS = {
    "scifact": "536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165",
    "nfcorpus": "efe5be03f8c5b86a5870102d0599d227c8c6e2484328e68c6522560385671b0b",
}
S2_BATCH = "https://api.semanticscholar.org/graph/v1/paper/batch"
S2_FIELDS = "corpusId,externalIds,year,authors,s2FieldsOfStudy,references.corpusId"
EPMC_SEARCH = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
UA = {"User-Agent": "NeurIR-benchmark/1.0 (research prototype)"}


def dataset_dir(name: str) -> Path:
    return ROOT / name


def download(name: str) -> Path:
    if name not in CHECKSUMS:
        raise SystemExit(f"unknown dataset {name!r}; known: {', '.join(CHECKSUMS)}")
    ROOT.mkdir(parents=True, exist_ok=True)
    archive = ROOT / f"{name}.zip"
    if not archive.exists():
        with httpx.stream("GET", BEIR_URL.format(name=name), follow_redirects=True, timeout=120) as r:
            r.raise_for_status()
            with archive.open("wb") as fh:
                for chunk in r.iter_bytes():
                    fh.write(chunk)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != CHECKSUMS[name]:
        raise SystemExit(f"{archive} has sha256 {digest}, expected {CHECKSUMS[name]}")
    with zipfile.ZipFile(archive) as zf:
        for member in zf.namelist():
            if member.startswith("/") or ".." in Path(member).parts:
                raise SystemExit(f"unsafe path in archive: {member}")
        zf.extractall(ROOT)
    print(f"{name}: verified {digest[:12]}… and extracted to {dataset_dir(name)}")
    return dataset_dir(name)


def _post_with_backoff(client: httpx.Client, url: str, **kw) -> httpx.Response:
    for attempt in range(12):
        r = client.post(url, **kw)
        if r.status_code not in (429, 500, 502, 503, 504):
            r.raise_for_status()
            return r
        time.sleep(min(60, 4 * (attempt + 1)))
    r.raise_for_status()
    return r


def _get_with_backoff(client: httpx.Client, url: str, **kw) -> httpx.Response:
    for attempt in range(8):
        r = client.get(url, **kw)
        if r.status_code not in (429, 500, 502, 503, 504):
            r.raise_for_status()
            return r
        time.sleep(min(60, 4 * (attempt + 1)))
    r.raise_for_status()
    return r


def fetch_semantic_scholar(name: str, batch: int = 400) -> Path:
    """Authors, references and fields of study for corpora whose IDs are S2 corpus IDs (SciFact)."""
    base = dataset_dir(name)
    out = base / "s2_metadata.jsonl"
    ids = [json.loads(line)["_id"] for line in (base / "corpus.jsonl").open(encoding="utf-8")]
    done = set()
    if out.exists():
        done = {str(json.loads(line)["_id"]) for line in out.open(encoding="utf-8")}
    todo = [i for i in ids if i not in done]
    with httpx.Client(timeout=120, headers=UA) as client, out.open("a", encoding="utf-8") as fh:
        for start in range(0, len(todo), batch):
            chunk = todo[start:start + batch]
            r = _post_with_backoff(client, S2_BATCH, params={"fields": S2_FIELDS},
                                   json={"ids": [f"CorpusId:{i}" for i in chunk]})
            for doc_id, record in zip(chunk, r.json()):
                fh.write(json.dumps({"_id": doc_id, "s2": record}) + "\n")
            fh.flush()
            print(f"semantic scholar: {min(start + batch, len(todo))}/{len(todo)}", flush=True)
            time.sleep(1.5)
    return out


def fetch_europe_pmc_subjects(name: str, batch: int = 50) -> Path:
    """MeSH headings and author keywords for documents that have a PubMed ID."""
    base = dataset_dir(name)
    out = base / "epmc_subjects.jsonl"
    pmids: dict[str, str] = {}
    for line in (base / "s2_metadata.jsonl").open(encoding="utf-8"):
        row = json.loads(line)
        pmid = ((row.get("s2") or {}).get("externalIds") or {}).get("PubMed")
        if pmid:
            pmids[str(pmid)] = row["_id"]
    done = set()
    if out.exists():
        done = {json.loads(line)["pmid"] for line in out.open(encoding="utf-8")}
    todo = [p for p in pmids if p not in done]
    with httpx.Client(timeout=120, headers=UA) as client, out.open("a", encoding="utf-8") as fh:
        for start in range(0, len(todo), batch):
            chunk = todo[start:start + batch]
            query = "SRC:MED AND (" + " OR ".join(f"EXT_ID:{p}" for p in chunk) + ")"
            r = _get_with_backoff(client, EPMC_SEARCH, params={
                "query": query, "format": "json", "resultType": "core", "pageSize": batch})
            found = {}
            for item in r.json().get("resultList", {}).get("result", []):
                mesh = [h.get("descriptorName") for h in (item.get("meshHeadingList") or {}).get("meshHeading", [])
                        if h.get("descriptorName")]
                keywords = (item.get("keywordList") or {}).get("keyword", [])
                found[str(item.get("pmid"))] = {"mesh": mesh, "keywords": keywords}
            for pmid in chunk:
                fh.write(json.dumps({"pmid": pmid, "_id": pmids[pmid], **found.get(pmid, {"mesh": [], "keywords": []}),
                                     "found": pmid in found}) + "\n")
            fh.flush()
            print(f"europe pmc: {min(start + batch, len(todo))}/{len(todo)}", flush=True)
            time.sleep(0.5)
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["download", "metadata"])
    ap.add_argument("dataset", choices=sorted(CHECKSUMS))
    args = ap.parse_args(argv)
    if args.action == "download":
        download(args.dataset)
    else:
        if args.dataset != "scifact":
            raise SystemExit("metadata is available for scifact only (its document IDs are Semantic Scholar corpus IDs)")
        fetch_semantic_scholar(args.dataset)
        fetch_europe_pmc_subjects(args.dataset)


if __name__ == "__main__":
    main(sys.argv[1:])
