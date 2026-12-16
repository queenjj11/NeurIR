# Routing suite (before)

385 cases: 334 generated from real SciFact + Semantic Scholar metadata (`cases_metadata.jsonl`) and 51 hand-written (`cases_hand.jsonl`). These are routing and known-item labels, not relevance judgments. Generated 2026-12-17T00:17:26.

**Intent accuracy** 0.810 (n=195) · **Routing accuracy** 0.809 (n=183) · SciFact claims given spurious author/date/identifier structure: 9/150

| Category | n | Intent acc. | Strategy acc. |
|---|---|---|---|
| ambiguous | 6 | 1.000 | — |
| arxiv | 9 | 1.000 | 1.000 |
| arxiv_parse | 3 | 1.000 | 1.000 |
| author | 30 | 1.000 | 1.000 |
| author_topic | 15 | 1.000 | 1.000 |
| citation | 3 | 1.000 | 1.000 |
| claim_negative | 150 | — | — |
| comparative | 4 | 1.000 | 1.000 |
| concept | 4 | 1.000 | — |
| dataset | 4 | — | 1.000 |
| definition | 5 | 1.000 | 1.000 |
| doi | 30 | 1.000 | 1.000 |
| exact_title | 40 | 0.150 | 0.150 |
| institution | 4 | 1.000 | 1.000 |
| methodology | 6 | — | 0.833 |
| natural_language | 8 | 0.750 | — |
| pmid | 15 | 1.000 | 1.000 |
| quoted_title | 15 | 1.000 | 1.000 |
| recent | 4 | 0.750 | — |
| year | 30 | — | — |

| Entity type | Precision | Recall | F1 | TP / FP / FN |
|---|---|---|---|---|
| identifiers | 1.000 | 1.000 | 1.000 | 57 / 0 / 0 |
| authors | 0.900 | 1.000 | 0.947 | 45 / 5 / 0 |
| institutions | 1.000 | 1.000 | 1.000 | 4 / 0 / 0 |
| years | 0.926 | 1.000 | 0.962 | 50 / 4 / 0 |
| methodologies | 1.000 | 0.833 | 0.909 | 5 / 0 / 1 |
| datasets | 0.667 | 0.500 | 0.571 | 2 / 1 / 2 |
| recency | 0.444 | 1.000 | 0.615 | 4 / 5 / 0 |

## Retrieval success (SciFact corpus with metadata, graph, real models, CPU)

rank1 = target ranked first; author = recall of the author's papers in the top 10 (capped at 10); author_topic/year = target in top 10.

| Category | n | Hybrid control | Adaptive |
|---|---|---|---|
| arxiv | 9 | 0.000 | 1.000 |
| author | 30 | 0.000 | 0.008 |
| author_topic | 15 | 1.000 | 1.000 |
| doi | 30 | 0.000 | 1.000 |
| exact_title | 40 | 1.000 | 1.000 |
| pmid | 15 | 0.000 | 1.000 |
| quoted_title | 15 | 1.000 | 1.000 |
| year | 30 | 1.000 | 1.000 (top-10 in range: hybrid 0.37, adaptive 1.00) |

Adaptive latency by strategy (ms): author p50 4481.2 / p95 5346.0 (n=45); hybrid_default p50 4688.8 / p95 5765.8 (n=31); hybrid_technical p50 5110.8 / p95 5828.0 (n=28); identifier_lookup p50 288.5 / p95 336.2 (n=54); known_item p50 289.8 / p95 351.9 (n=21); semantic p50 5546.4 / p95 5546.4 (n=1); structured p50 4774.1 / p95 4813.3 (n=4)

## Misrouted cases (first 25)

- `exact_title-001` 'Birth weight and mammographic density among postmenopausal women in Sweden.': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `exact_title-002` 'Dynamic capsule restructuring by the main pneumococcal autolysin LytA in response to the epithelium': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `exact_title-003` 'The inflammasome component NLRP3 impairs antitumor vaccine by enhancing the accumulation of tumor-associated myeloid-der': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `exact_title-005` 'Apolipoprotein E genotype and concussion in college athletes.': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `exact_title-007` "Young adolescents' nutrition assessment on computer (YANA-C)": expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `exact_title-008` 'The effects of genetic and pharmacological blockade of the CB1 cannabinoid receptor on anxiety.': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `exact_title-009` 'Defective tryptophan catabolism underlies inflammation in mouse chronic granulomatous disease': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `exact_title-010` 'Aire deficiency promotes TRP-1-specific immune rejection of melanoma.': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `exact_title-011` 'Selective elimination of high constitutive activity or chemokine binding in the human herpesvirus 8 encoded seven transm': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `exact_title-012` 'Aptamer-functionalized lipid nanoparticles targeting osteoblasts as a novel RNA interference–based bone anabolic strateg': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (entity:acronym)
- `exact_title-013` 'Modulation of the proteoglycan receptor PTPσ promotes recovery after spinal cord injury': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `exact_title-014` 'The relation between dietary flavonol intake and coronary heart disease mortality: a meta-analysis of prospective cohort': expected ['known_item', 'known_item'], got ['dataset_discovery', 'structured'] (entity:methodology, intent:dataset_discovery)
- `exact_title-015` 'Identification of bone and liver metastases from breast cancer by measurement of plasma alkaline phosphatase isoenzyme a': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `exact_title-016` 'Altered microRNA expression in bovine skeletal muscle with age.': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `exact_title-018` 'Prevalence of late-life depression and gap in mental health service use across European regions.': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `exact_title-020` 'Nicotinic receptor-mediated neuroprotection in neurodegenerative disease models.': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `exact_title-021` 'Patent ductus arteriosus: are current neonatal treatment options better or worse than no treatment at all?': expected ['known_item', 'known_item'], got ['recent', 'semantic'] (temporal:recent_word, intent:recent)
- `exact_title-022` 'Multiple-dose activated charcoal in acute self-poisoning: a randomised controlled trial': expected ['known_item', 'known_item'], got ['exploratory', 'structured'] (entity:methodology)
- `exact_title-023` 'Drug induced refractory headache--clinical features and management.': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `exact_title-024` 'NCBI GEO: archive for functional genomics data sets—update': expected ['known_item', 'known_item'], got ['dataset_discovery', 'structured'] (intent:dataset_discovery)
- `exact_title-025` 'Long-term outcome of patients with asystole induced by head-up tilt test.': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `exact_title-026` 'the Development of Autoimmune Myocarditis in Mice by an': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
- `exact_title-027` 'Effect of sample quality on the sensitivity of endoscopic biopsy for detecting gastric and duodenal lesions in dogs and ': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `exact_title-030` 'STING and the innate immune response to nucleic acids in the cytosol': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_default'] (no rule)
- `exact_title-031` 'Direct sensing of systemic and nutritional signals by hematopoietic progenitors in Drosophila': expected ['known_item', 'known_item'], got ['exploratory', 'hybrid_technical'] (no rule)
