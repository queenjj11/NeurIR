"""Query understanding, expansion and routing (no models, no network)."""

import pytest
from pydantic import ValidationError

from app.adaptive.expansion import ExpansionConfig, expand
from app.adaptive.router import GRAPH_WEIGHT_BACKGROUND, GRAPH_WEIGHT_TARGETED, select_strategy
from app.adaptive.understanding import QueryInterpretation, interpret

Y = 2026


@pytest.mark.parametrize("query,intent", [
    ("What is retrieval-augmented generation?", "definition"),
    ("define contrastive learning", "definition"),
    ("how to train LSTM models for speech recognition", "methodology"),
    ("GNN vs CNN for molecular property prediction", "comparative"),
    ("difference between BM25 and dense retrieval", "comparative"),
    ("datasets for clinical named entity recognition", "dataset_discovery"),
    ("papers by Yoshua Bengio on deep learning", "author"),
    ("Hinton et al. capsule networks", "author"),
    ("recent advances in protein structure prediction", "recent"),
    ("papers citing BERT", "citation"),
    ("related work on dense passage retrieval", "citation"),
    ("10.1038/nature14539", "known_item"),
    ("arXiv:1706.03762", "known_item"),
    ("Attention Is All You Need", "known_item"),
    ('"deep residual learning for image recognition"', "known_item"),
    ("effects of exercise on depression", "exploratory"),
    ("what are the effects of exercise on depression?", "exploratory"),
])
def test_intent_classification(query, intent):
    assert interpret(query, reference_year=Y).intent == intent


def test_structured_fields():
    i = interpret("research from Stanford University on CRISPR in the last 5 years", reference_year=Y)
    assert i.institutions == ["Stanford University"]
    assert (i.temporal.year_from, i.temporal.year_to, i.temporal.recency) == (2022, 2026, True)
    assert "CRISPR-Cas9 gene editing" in i.methodologies
    assert i.retrieval_text == "CRISPR"
    i = interpret("transformer models for protein folding between 2018 and 2021", reference_year=Y)
    assert (i.temporal.year_from, i.temporal.year_to) == (2018, 2021) and i.temporal.recency is False
    assert interpret("deep learning since 2020", reference_year=Y).temporal.year_from == 2020
    assert interpret("deep learning after 2020", reference_year=Y).temporal.year_from == 2021
    assert interpret("deep learning before 2015", reference_year=Y).temporal.year_to == 2014
    i = interpret("latest work on graph neural networks", reference_year=Y)
    assert (i.temporal.year_from, i.temporal.year_to) == (2024, 2026)


def test_identifiers_entities_and_comparison_targets():
    i = interpret("https://doi.org/10.1145/3397271.3401075", reference_year=Y)
    assert i.identifiers == {"doi": "10.1145/3397271.3401075"}
    assert interpret("arxiv:2101.00001v3 results", reference_year=Y).identifiers == {"arxiv": "2101.00001"}
    assert interpret("PMID: 0012345", reference_year=Y).identifiers == {"pmid": "12345"}
    i = interpret("GNN vs CNN for molecular property prediction", reference_year=Y)
    assert i.acronyms == ["GNN", "CNN"] and i.comparison_targets[0] == "GNN"
    assert "ambiguous_acronym:CNN" in i.ambiguity  # no image/network context word
    assert interpret("Experiments on ImageNet and MS COCO", reference_year=Y).datasets == ["ImageNet", "MS COCO"]


def test_poorly_formulated_queries_degrade_gracefully():
    for q in ["cancer", "the of and", "???", "a", "GNN"]:
        i = interpret(q, reference_year=Y)
        assert i.intent == "exploratory" or i.intent == "known_item"
        assert i.retrieval_text
    assert "single_word_query" in interpret("cancer", reference_year=Y).ambiguity
    assert "no_content_words" in interpret("the of and", reference_year=Y).ambiguity
    # Lower-case "rl" is a word, not an acronym; only written acronyms count.
    assert interpret("ctrl rl tips", reference_year=Y).acronyms == []


def test_interpretation_schema_validates():
    data = interpret("papers by Yoshua Bengio since 2019", reference_year=Y).model_dump()
    assert QueryInterpretation.model_validate(data).authors == ["Yoshua Bengio"]
    data["intent"] = "astrology"
    with pytest.raises(ValidationError):
        QueryInterpretation.model_validate(data)


# --- expansion ------------------------------------------------------------------

def _terms(q, **kw):
    return [(e.term, e.kind) for e in expand(interpret(q, reference_year=Y), **kw).expansions]


def test_acronym_expansion_requires_context_for_ambiguous_acronyms():
    assert _terms("IR spectroscopy of polymers") == []
    e = expand(interpret("IR spectroscopy of polymers", reference_year=Y))
    assert e.rejected[0].reason == "ambiguous_acronym_without_context"
    assert ("information retrieval", "acronym_long_form") in _terms("neural IR with dense retrieval")
    assert _terms("fMRI study of depression") == [("functional magnetic resonance imaging", "acronym_long_form")]
    assert ("GNN", "acronym_short_form") in _terms("graph neural network for drug discovery")


def test_expansion_drift_guards():
    # "neural network" inside "graph neural network" is not expanded to generic synonyms.
    e = expand(interpret("graph neural network for drug discovery", reference_year=Y))
    assert all(x.kind != "synonym" for x in e.expansions)
    assert any(r.reason.startswith("part_of_longer_term") for r in e.rejected)
    # A method recognised only through an ambiguous acronym is not expanded either.
    e = expand(interpret("GNN vs CNN for molecular property prediction", reference_year=Y))
    assert "convolutional neural network" not in [x.term for x in e.expansions]
    # Original terms keep weight 1.0; every expansion term is weighted below it.
    e = expand(interpret("tumour growth in kidney", reference_year=Y))
    assert {e.weighted_terms[t] for t in e.original_terms} == {1.0}
    assert all(0 < w < 1 for t, w in e.weighted_terms.items() if t not in e.original_terms)
    assert {x.term for x in e.expansions} == {"tumor", "neoplasm", "renal"}
    # Caps hold.
    e = expand(interpret("cancer tumour kidney liver lung stroke", reference_year=Y), config=ExpansionConfig(max_total=3))
    assert len(e.expansions) == 3 and any(r.reason == "total_cap" for r in e.rejected)
    e = expand(interpret("cancer", reference_year=Y), config=ExpansionConfig(max_per_term=1))
    assert len(e.expansions) == 1


def test_expansion_keeps_original_query_and_dense_text():
    e = expand(interpret("fMRI study of depression", reference_year=Y))
    assert e.original_text == "fMRI study of depression"
    assert e.dense_text == "fMRI study of depression (functional magnetic resonance imaging)"
    off = expand(interpret("fMRI study of depression", reference_year=Y), config=ExpansionConfig(enabled_kinds=[]))
    assert off.expansions == [] and off.dense_text == off.original_text


# --- routing --------------------------------------------------------------------

@pytest.mark.parametrize("query,strategy", [
    ("10.1038/nature14539", "identifier_lookup"),
    ("Attention Is All You Need", "known_item"),
    ("papers citing BERT", "citation"),
    ("GNN vs CNN for molecular property prediction", "comparative"),
    ("papers by Yoshua Bengio on deep learning", "author"),
    ("datasets for clinical named entity recognition", "structured"),
    ("how to train LSTM models for speech", "structured"),
    ("What is retrieval-augmented generation?", "semantic"),
    ("what are the effects of exercise on depression?", "semantic"),
    ("BM25F field weighting with k1 saturation", "hybrid_technical"),
    ("scRNA-seq clustering of T-cells", "structured"),
    ("microglial activation in neurodegeneration", "hybrid_technical"),
    ("children sleep", "semantic"),
])
def test_routing_table(query, strategy):
    assert select_strategy(interpret(query, reference_year=Y)).name == strategy


def test_strategy_details_are_transparent():
    s = select_strategy(interpret("10.1038/nature14539", reference_year=Y))
    assert s.identifier_lookup and not s.rerank and not s.expansion and s.rule
    s = select_strategy(interpret("GNN vs CNN for molecular property prediction", reference_year=Y))
    assert s.subqueries == ["GNN", "CNN for molecular property prediction"] and s.candidate_depth == 150
    s = select_strategy(interpret("papers citing BERT", reference_year=Y), graph_enabled=True)
    assert s.weights["graph"] == GRAPH_WEIGHT_TARGETED and s.graph_modes == ["citation", "concept"]
    s = select_strategy(interpret("microglial activation in neurodegeneration", reference_year=Y), graph_enabled=True)
    assert GRAPH_WEIGHT_BACKGROUND == 0.0 and "graph" not in s.weights and s.graph_modes == []  # off since Phase 3.1
    assert "graph" not in select_strategy(interpret("papers citing BERT", reference_year=Y)).weights
    s = select_strategy(interpret("recent CRISPR screens", reference_year=Y))
    assert (s.year_from, s.year_to) == (2024, 2026)
    # Graph weight is bounded below the direct lists.
    assert GRAPH_WEIGHT_TARGETED < 1.0
