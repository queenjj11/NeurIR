"""Curated scientific vocabulary for query understanding and expansion.

Every entry is hand-written and reviewable; nothing here is learned or generated.
Ambiguous acronyms carry ``contexts``: they are expanded only if the query also
contains one of those words, so "IR spectroscopy" never becomes "information
retrieval". Methodology and dataset names come from the Phase 2 gazetteer.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..graph.gazetteer import DATASETS, METHODOLOGIES

VOCABULARY_VERSION = "neurir-vocabulary:v1"


@dataclass(frozen=True)
class Acronym:
    short: str
    long: str
    contexts: frozenset[str] = field(default_factory=frozenset)  # empty = unambiguous
    domain: str = "general"


def _a(short: str, long: str, domain: str, contexts: str = "") -> Acronym:
    return Acronym(short, long, frozenset(contexts.split()), domain)


ACRONYMS: dict[str, Acronym] = {a.short.lower(): a for a in [
    # Machine learning and information retrieval
    _a("NLP", "natural language processing", "ml"),
    _a("NLU", "natural language understanding", "ml"),
    _a("LLM", "large language model", "ml"),
    _a("LLMs", "large language models", "ml"),
    _a("GNN", "graph neural network", "ml"),
    _a("GNNs", "graph neural networks", "ml"),
    _a("CNN", "convolutional neural network", "ml", "image images vision neural network deep learning classification segmentation layer layers"),
    _a("RNN", "recurrent neural network", "ml"),
    _a("LSTM", "long short-term memory", "ml"),
    _a("GAN", "generative adversarial network", "ml"),
    _a("GANs", "generative adversarial networks", "ml"),
    _a("VAE", "variational autoencoder", "ml"),
    _a("ViT", "vision transformer", "ml"),
    _a("RL", "reinforcement learning", "ml", "agent agents policy reward learning robot robotics control"),
    _a("RLHF", "reinforcement learning from human feedback", "ml"),
    _a("RAG", "retrieval-augmented generation", "ml", "retrieval language llm llms generation question answering"),
    _a("SVM", "support vector machine", "ml"),
    _a("PCA", "principal component analysis", "stats"),
    _a("MLP", "multilayer perceptron", "ml"),
    _a("BERT", "bidirectional encoder representations from transformers", "ml"),
    _a("IR", "information retrieval", "ml", "retrieval search ranking query queries document documents bm25 neural dense sparse"),
    _a("QA", "question answering", "ml", "language retrieval model models dataset benchmark"),
    _a("NER", "named entity recognition", "ml"),
    _a("ASR", "automatic speech recognition", "ml"),
    _a("OCR", "optical character recognition", "ml"),
    _a("MT", "machine translation", "ml", "neural translation language languages"),
    _a("KG", "knowledge graph", "ml"),
    _a("SGD", "stochastic gradient descent", "ml"),
    _a("LoRA", "low-rank adaptation", "ml"),
    _a("MoE", "mixture of experts", "ml"),
    # Biomedicine
    _a("MRI", "magnetic resonance imaging", "bio"),
    _a("fMRI", "functional magnetic resonance imaging", "bio"),
    _a("DTI", "diffusion tensor imaging", "bio"),
    _a("EEG", "electroencephalography", "bio"),
    _a("PET", "positron emission tomography", "bio", "imaging scan scans tracer brain tumor cancer tomography"),
    _a("CT", "computed tomography", "bio", "scan scans imaging radiology chest lung tomography"),
    _a("PCR", "polymerase chain reaction", "bio"),
    _a("qPCR", "quantitative polymerase chain reaction", "bio"),
    _a("GWAS", "genome-wide association study", "bio"),
    _a("SNP", "single nucleotide polymorphism", "bio"),
    _a("SNPs", "single nucleotide polymorphisms", "bio"),
    _a("RCT", "randomized controlled trial", "bio"),
    _a("RCTs", "randomized controlled trials", "bio"),
    _a("CRISPR", "clustered regularly interspaced short palindromic repeats", "bio"),
    _a("scRNA-seq", "single-cell RNA sequencing", "bio"),
    _a("NGS", "next-generation sequencing", "bio"),
    _a("HIV", "human immunodeficiency virus", "bio"),
    _a("AIDS", "acquired immunodeficiency syndrome", "bio", "hiv virus infection patients treatment antiretroviral"),
    _a("COPD", "chronic obstructive pulmonary disease", "bio"),
    _a("ALS", "amyotrophic lateral sclerosis", "bio"),
    _a("MS", "multiple sclerosis", "bio", "patients disease lesions demyelination relapsing neurological"),
    _a("AD", "Alzheimer's disease", "bio", "dementia amyloid tau cognitive patients neurodegeneration"),
    _a("PD", "Parkinson's disease", "bio", "dopamine dopaminergic motor patients neurodegeneration"),
    _a("T2D", "type 2 diabetes", "bio"),
    _a("CVD", "cardiovascular disease", "bio"),
    _a("BMI", "body mass index", "bio"),
    _a("ICU", "intensive care unit", "bio"),
    _a("TB", "tuberculosis", "bio", "infection patients mycobacterium drug treatment"),
    _a("mRNA", "messenger RNA", "bio"),
    _a("miRNA", "microRNA", "bio"),
    _a("DNA", "deoxyribonucleic acid", "bio"),
    _a("RNA", "ribonucleic acid", "bio"),
    _a("ROS", "reactive oxygen species", "bio"),
    _a("TNF", "tumor necrosis factor", "bio"),
    _a("IL-6", "interleukin 6", "bio"),
    _a("NSAID", "nonsteroidal anti-inflammatory drug", "bio"),
    _a("NSAIDs", "nonsteroidal anti-inflammatory drugs", "bio"),
    _a("SSRI", "selective serotonin reuptake inhibitor", "bio"),
    _a("SSRIs", "selective serotonin reuptake inhibitors", "bio"),
]}

# Synonym sets: each member may expand to the others. Kept small and domain-specific;
# general-English synonyms cause drift in scientific search.
SYNONYM_SETS: list[frozenset[str]] = [frozenset(s) for s in [
    {"tumor", "tumour", "neoplasm"},
    {"cancer", "carcinoma", "malignancy"},
    {"heart attack", "myocardial infarction"},
    {"stroke", "cerebrovascular accident"},
    {"kidney", "renal"},
    {"liver", "hepatic"},
    {"lung", "pulmonary"},
    {"high blood pressure", "hypertension"},
    {"obesity", "adiposity"},
    {"adverse effect", "side effect", "adverse event"},
    {"mortality", "death rate"},
    {"neural network", "artificial neural network"},
    {"deep learning", "deep neural network"},
    {"machine learning", "statistical learning"},
    {"embedding", "vector representation"},
    {"dense retrieval", "neural retrieval", "embedding-based retrieval"},
    {"reranking", "re-ranking"},
    {"fine-tuning", "finetuning"},
    {"pretraining", "pre-training"},
    {"image classification", "image recognition"},
    {"question answering", "reading comprehension"},
    {"summarization", "summarisation"},
    {"optimization", "optimisation"},
    {"randomized", "randomised"},
    {"behavior", "behaviour"},
]]

# Methodology aliases: canonical gazetteer name → spelled-out aliases.
METHOD_ALIASES: dict[str, list[str]] = {
    "Graph neural network": ["graph neural network", "GNN"],
    "Convolutional neural network": ["convolutional neural network", "CNN", "ConvNet"],
    "Recurrent neural network": ["recurrent neural network", "RNN"],
    "Long short-term memory": ["long short-term memory", "LSTM"],
    "Generative adversarial network": ["generative adversarial network", "GAN"],
    "Variational autoencoder": ["variational autoencoder", "VAE"],
    "Transformer": ["transformer", "self-attention"],
    "Reinforcement learning": ["reinforcement learning"],
    "Retrieval-augmented generation": ["retrieval-augmented generation", "RAG"],
    "Support vector machine": ["support vector machine", "SVM"],
    "Randomized controlled trial": ["randomized controlled trial", "RCT"],
    "Meta-analysis": ["meta-analysis", "pooled analysis"],
    "Systematic review": ["systematic review"],
    "Single-cell RNA sequencing": ["single-cell RNA sequencing", "scRNA-seq"],
    "Mendelian randomization": ["Mendelian randomization", "Mendelian randomisation"],
    "Cohort study": ["cohort study", "prospective cohort", "retrospective cohort"],
    "Diffusion model": ["diffusion model", "denoising diffusion"],
    "Contrastive learning": ["contrastive learning"],
    "Random forest": ["random forest"],
    "Logistic regression": ["logistic regression"],
    "Monte Carlo simulation": ["Monte Carlo"],
    "Molecular dynamics simulation": ["molecular dynamics"],
    "Mass spectrometry": ["mass spectrometry"],
    "CRISPR-Cas9 gene editing": ["CRISPR-Cas9", "CRISPR"],
    "BERT": ["BERT"],
    "BM25": ["BM25", "Okapi BM25"],
}
for _name in METHODOLOGIES:
    METHOD_ALIASES.setdefault(_name, [_name])

DATASET_NAMES: list[str] = sorted(DATASETS)

# Words that signal a research methodology or a dataset without naming one.
METHOD_CUES = frozenset("method methods methodology methodologies approach approaches technique techniques "
                        "algorithm algorithms architecture architectures framework frameworks protocol "
                        "model models".split())
DATASET_CUES = frozenset("dataset datasets data corpus corpora benchmark benchmarks cohort cohorts "
                         "database databases".split())
