"""Run a fixed query set against a running NeurIR API and save ranked IDs.

Input JSONL: {"qid": "q1", "query": "scientific question"}
Output JSONL: {"qid": "q1", "run": [{"docid": "arxiv:...", "rank": 1, "score": 0.1}, ...]}
"""
import argparse, json, time
from pathlib import Path
import httpx

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", required=True, help="JSONL with qid and query fields")
    ap.add_argument("--out", default="run.jsonl")
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--limit", type=int, default=100)
    args = ap.parse_args()
    client = httpx.Client(timeout=60)
    count = 0
    with open(args.queries, encoding="utf-8") as source, open(args.out, "w", encoding="utf-8") as dest:
        for line in source:
            if not line.strip() or line.lstrip().startswith("#"): continue
            q = json.loads(line)
            response = client.get(f"{args.api}/api/search", params={"q": q["query"], "limit": min(40,args.limit)})
            response.raise_for_status()
            body = response.json()
            run = [{"docid": p["id"], "rank": i, "score": p["score"]} for i,p in enumerate(body["papers"],1)]
            dest.write(json.dumps({"qid": str(q["qid"]), "run": run, "elapsed_ms": body["elapsed_ms"], "mode": body["mode"]})+"\n")
            count += 1
            print(f"{q['qid']}: {len(run)} results in {body['elapsed_ms']:.1f} ms")
            time.sleep(0.2)
    print(f"Wrote {count} query runs to {args.out}")
if __name__ == "__main__": main()
