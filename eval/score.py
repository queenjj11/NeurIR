"""Evaluate a saved NeurIR run against relevance judgments (qrels).

Qrels TSV: qid<TAB>docid<TAB>relevance (integer, 0 = not relevant).
Run JSONL format is documented in run_queries.py. Reports nDCG@10, Recall@100,
MRR@10 and MAP@100. Metrics are only meaningful when qrels are credible.
"""
import argparse, json, math
from collections import defaultdict

def dcg(rels):
    return sum((2**rel-1)/math.log2(i+2) for i,rel in enumerate(rels))
def load_qrels(path):
    qrels=defaultdict(dict)
    with open(path,encoding="utf-8") as f:
        for line in f:
            line=line.strip()
            if not line or line.startswith("#"): continue
            parts=line.split("\t")
            if len(parts)!=3: raise ValueError(f"Expected qid<TAB>docid<TAB>relevance: {line}")
            qid,docid,rel=parts
            qrels[qid][docid]=int(rel)
    return qrels
def load_run(path):
    runs={}
    with open(path,encoding="utf-8") as f:
        for line in f:
            if line.strip():
                row=json.loads(line); runs[str(row["qid"])]=row["run"]
    return runs
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--qrels",required=True)
    ap.add_argument("--run",required=True)
    args=ap.parse_args()
    qrels=load_qrels(args.qrels); runs=load_run(args.run)
    query_ids=sorted(set(qrels)&set(runs))
    if not query_ids: raise SystemExit("No overlapping qids between qrels and run.")
    ndcg=[]; recall=[]; mrr=[]; aps=[]
    for qid in query_ids:
        rels=qrels[qid]; ranked=runs[qid]
        retrieved=[(row["docid"],rels.get(row["docid"],0)) for row in ranked]
        top10=[r for _,r in retrieved[:10]]
        ideal=sorted(rels.values(),reverse=True)[:10]
        denom=dcg(ideal)
        ndcg.append(dcg(top10)/denom if denom else 0.0)
        relevant={doc for doc,rel in rels.items() if rel>0}
        found=[doc for doc,rel in retrieved[:100] if rel>0]
        recall.append(len(set(found)&relevant)/len(relevant) if relevant else 0.0)
        first=next((i for i,(_,rel) in enumerate(retrieved[:10],1) if rel>0),None)
        mrr.append(1/first if first else 0.0)
        hits=0; precision_sum=0.0
        for i,(_,rel) in enumerate(retrieved[:100],1):
            if rel>0:
                hits+=1; precision_sum+=hits/i
        aps.append(precision_sum/len(relevant) if relevant else 0.0)
    def avg(xs): return sum(xs)/len(xs)
    print(f"Queries evaluated: {len(query_ids)}")
    print(f"nDCG@10:   {avg(ndcg):.4f}")
    print(f"Recall@100:{avg(recall):.4f}")
    print(f"MRR@10:    {avg(mrr):.4f}")
    print(f"MAP@100:   {avg(aps):.4f}")
    print("\\nInterpretation: these scores reflect only the provided queries, qrels, source coverage, and run configuration.")
if __name__=="__main__": main()
