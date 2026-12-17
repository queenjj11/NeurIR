# Routing suite (independent-final)

458 cases: 410 generated from real benchmark metadata and queries (`independent_metadata.jsonl`) and 48 hand-written (`independent_hand.jsonl`); suite: **independent**. These are routing and known-item labels, not relevance judgments. Generated 2026-12-17T15:34:55.

**Intent accuracy** 0.557 (n=167) · **Routing accuracy** 0.490 (n=157) · SciFact claims given spurious author/date/identifier structure: 0/150

| Category | n | Intent acc. | Strategy acc. |
|---|---|---|---|
| ambiguous | 4 | 1.000 | — |
| author | 25 | 0.320 | 0.320 |
| author_topic | 15 | 1.000 | 1.000 |
| citation | 3 | 0.667 | 0.667 |
| claim_negative | 150 | — | — |
| comparative | 4 | 1.000 | 1.000 |
| concept | 5 | 1.000 | — |
| dataset | 5 | — | 0.200 |
| definition | 4 | 1.000 | 1.000 |
| doi | 25 | 1.000 | 1.000 |
| exact_title | 35 | 0.000 | 0.000 |
| institution | 5 | 0.800 | 0.800 |
| methodology | 6 | — | 0.667 |
| natural_language | 8 | 1.000 | — |
| nfcorpus_negative | 100 | — | — |
| pmid | 15 | 0.467 | 0.467 |
| quoted_title | 15 | 0.200 | 0.200 |
| recent | 4 | 1.000 | — |
| year | 30 | — | — |

| Entity type | Precision | Recall | F1 | TP / FP / FN |
|---|---|---|---|---|
| identifiers | 1.000 | 0.800 | 0.889 | 32 / 0 / 8 |
| authors | 1.000 | 0.575 | 0.730 | 23 / 0 / 17 |
| institutions | 1.000 | 0.800 | 0.889 | 4 / 0 / 1 |
| years | 1.000 | 0.822 | 0.902 | 37 / 0 / 8 |
| methodologies | 1.000 | 0.667 | 0.800 | 4 / 0 / 2 |
| datasets | 1.000 | 0.200 | 0.333 | 1 / 0 / 4 |
| recency | 1.000 | 1.000 | 1.000 | 4 / 0 / 0 |

## Retrieval success (SciFact corpus with metadata, graph, real models, CPU)

rank1 = target ranked first; author = recall of the author's papers in the top 10 (capped at 10); author_topic/year = target in top 10.

| Category | n | Hybrid control | Adaptive |
|---|---|---|---|
| author | 25 | 0.000 | 0.320 |
| author_topic | 15 | 0.933 | 1.000 |
| doi | 25 | 0.000 | 1.000 |
| exact_title | 35 | 1.000 | 1.000 |
| pmid | 15 | 0.000 | 0.467 |
| quoted_title | 15 | 1.000 | 1.000 |
| year | 30 | 1.000 | 1.000 (top-10 in range: hybrid 0.42, adaptive 0.79) |

End-to-end strategy accuracy (the engine's chosen strategy, including the exact-title and author metadata lookups that the parse-only table above cannot see): author 0.320 (n=25); author_topic 1.000 (n=15); doi 1.000 (n=25); exact_title 1.000 (n=35); pmid 0.467 (n=15); quoted_title 0.200 (n=15)

Adaptive latency by strategy (ms): author p50 297.3 / p95 394.2 (n=23); hybrid_default p50 266.8 / p95 780.6 (n=18); hybrid_technical p50 257.0 / p95 332.8 (n=43); identifier_lookup p50 285.4 / p95 363.3 (n=32); known_item p50 316.5 / p95 389.1 (n=39); semantic p50 221.0 / p95 221.9 (n=5)

## Misrouted cases (first 25)

- `ind-exact_title-001` 'innate immunity induced by composition-dependent rig-i recognition of hepatitis c virus rna': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `ind-exact_title-002` 'polo kinase and asp are needed to promote the mitotic organizing activity of centrosomes': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `ind-exact_title-003` 'crystal structure of human insulin-regulated aminopeptidase with specificity for cyclic peptides': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `ind-exact_title-004` 'reflecting on 25 years with myc': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `ind-exact_title-005` 'management of patients with sore throats in relation to guidelines: an interview study in sweden': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `ind-exact_title-006` 'htlv-i/ii associated disease in england and wales, 1993-7: retrospective review of serology requests': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `ind-exact_title-007` 'interferon alfa therapy for chronic hepatitis b in children: a multinational randomized controlled trial': expected ['known_item', 'known_item'], got ['exploratory', 'structured'] (entity:methodology)
- `ind-exact_title-008` 'plant nuclear rna polymerase iv mediates sirna and dna methylation-dependent heterochromatin formation': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `ind-exact_title-009` 'fusion proteins for versatile antigen targeting to cell surface receptors reveal differential capacity to prime immune r': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `ind-exact_title-010` 'high-intensity functional exercise program and protein-enriched energy supplement for older persons dependent in activit': expected ['known_item', 'known_item'], got ['exploratory', 'structured'] (entity:methodology)
- `ind-exact_title-011` 'long non-coding rna hottip promotes bcl-2 expression and induces chemoresistance in small cell lung cancer by sponging m': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `ind-exact_title-012` 'characterization of the interaction between retinoic acid receptor/retinoid x receptor (rar/rxr) heterodimers and transc': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `ind-exact_title-013` 'trim and fill: a simple funnel-plot-based method of testing and adjusting for publication bias in meta-analysis': expected ['known_item', 'known_item'], got ['methodology', 'structured'] (entity:methodology, intent:methodology)
- `ind-exact_title-014` 'emerging role of bisphosphonates in the clinic--antitumor activity and prevention of metastasis to bone': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `ind-exact_title-015` 'folate affects apoptosis in human trophoblastic cells': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `ind-exact_title-016` 'innate immunity to a facultative intracellular bacterial pathogen': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `ind-exact_title-017` 'ethnographic study of incidence and severity of intravenous drug errors': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `ind-exact_title-018` 'an antimicrobial protein of the gut symbiont bacteroides fragilis with a macpf domain of host immune proteins': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `ind-exact_title-019` 'major histocompatibility complex associations of ankylosing spondylitis are complex and involve further epistasis with e': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `ind-exact_title-020` 'direct neuronal reprogramming: learning from and for development': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `ind-exact_title-021` 'high cardiovascular mortality in russia cannot be explained by the classical risk factors. the arkhangelsk study 2000': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `ind-exact_title-022` 'pdgfrβ+ mural preadipocytes contribute to adipocyte hyperplasia induced by high-fat-diet feeding and prolonged cold expo': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `ind-exact_title-023` 'mechanisms of renal cell apoptosis induced by cyclosporine a: a systematic review of in vitro studies': expected ['known_item', 'known_item'], got ['exploratory', 'structured'] (entity:methodology)
- `ind-exact_title-024` 'intestinal microbiota metabolism of l-carnitine, a nutrient in red meat, promotes atherosclerosis': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `ind-exact_title-025` 'neural crest cell lineage segregation in the mouse neural tube': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
