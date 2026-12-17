# Phase 3.2: NFCorpus dev candidate recall, adaptive vs hybrid (validation only)

R@100 is the share of relevant documents in the top 100 (the candidate pool). adaptive_rrf = Phase 3.1 adaptive (RRF everywhere); adaptive = Phase 3.2 default. p = paired randomisation test (2,000, seed 42).

- ndcg@10 adaptive vs adaptive_rrf: Δ +0.0017 (p=0.6582); lower on 59 queries, higher on 54
- ndcg@10 adaptive vs hybrid: Δ +0.0015 (p=0.6847); lower on 83 queries, higher on 78
- ndcg@10 adaptive_rrf vs hybrid: Δ -0.0002 (p=0.948); lower on 64 queries, higher on 65
- recall@100 adaptive_rrf vs hybrid: Δ -0.0079 (p=0.001); lower on 62 queries, higher on 38
- recall@100 adaptive vs hybrid: Δ -0.0041 (p=0.049); lower on 44 queries, higher on 38

| Strategy | n | weights | fusion | R@100 hybrid | R@100 adaptive_rrf | R@100 adaptive | nDCG@10 hybrid | nDCG@10 adaptive_rrf | nDCG@10 adaptive |
|---|---|---|---|---|---|---|---|---|---|
| semantic | 193 | {'dense': 1.0, 'sparse': 0.5} | combsum_minmax | 0.3057 | 0.3019 | 0.3080 | 0.3276 | 0.3306 | 0.3353 |
| known_item | 65 | {'sparse': 1.0, 'dense': 0.5} | rrf | 0.2807 | 0.2569 | 0.2569 | 0.3316 | 0.3266 | 0.3266 |
| hybrid_technical | 41 | {'sparse': 1.0, 'dense': 1.0} | combsum_minmax | 0.3838 | 0.3845 | 0.3847 | 0.4257 | 0.4274 | 0.4156 |
| comparative | 9 | {'sparse': 1.0, 'dense': 1.0} | combsum_minmax | 0.5469 | 0.5141 | 0.5262 | 0.3611 | 0.3797 | 0.3741 |
| structured | 7 | {'sparse': 1.0, 'dense': 1.0} | combsum_minmax | 0.2886 | 0.2960 | 0.2781 | 0.3078 | 0.2872 | 0.3195 |
| author | 5 | {'sparse': 1.0, 'dense': 1.0} | rrf | 0.4346 | 0.4206 | 0.4206 | 0.2539 | 0.1727 | 0.1727 |
| hybrid_default | 4 | {'sparse': 1.0, 'dense': 1.0} | combsum_minmax | 0.3427 | 0.3427 | 0.3619 | 0.3109 | 0.3109 | 0.2937 |
