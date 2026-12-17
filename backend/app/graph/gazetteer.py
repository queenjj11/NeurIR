"""Curated method and dataset names detected in abstracts.

A match records that a name is *mentioned* (evidence_type "text_mention"),
not that the paper uses it; the API and UI label these as unverified.
Patterns are deliberately conservative: ambiguous short acronyms (CNN, GAN,
RAG, COCO) are matched only in their spelled-out or unambiguous forms.
"""

import re

GAZETTEER_VERSION = "gazetteer:v1"

METHODOLOGIES: dict[str, list[str]] = {
    "Transformer": [r"\btransformer(?:-based)? (?:architecture|model|encoder|decoder|network)s?\b"],
    "BERT": [r"\bBERT\b"],
    "Graph neural network": [r"\bgraph neural networks?\b", r"\bGNNs?\b"],
    "Convolutional neural network": [r"\bconvolutional neural networks?\b"],
    "Recurrent neural network": [r"\brecurrent neural networks?\b"],
    "Long short-term memory": [r"\blong short-term memory\b", r"\bLSTMs?\b"],
    "Generative adversarial network": [r"\bgenerative adversarial networks?\b"],
    "Variational autoencoder": [r"\bvariational auto-?encoders?\b"],
    "Diffusion model": [r"\b(?:denoising )?diffusion (?:probabilistic )?models?\b"],
    "Reinforcement learning": [r"\breinforcement learning\b"],
    "Contrastive learning": [r"\bcontrastive learning\b"],
    "Retrieval-augmented generation": [r"\bretrieval-augmented generation\b"],
    "Random forest": [r"\brandom forests?\b"],
    "Support vector machine": [r"\bsupport vector machines?\b", r"\bSVMs?\b"],
    "Logistic regression": [r"\blogistic regression\b"],
    "Monte Carlo simulation": [r"\bMonte Carlo (?:simulations?|methods?|sampling)\b"],
    "Molecular dynamics simulation": [r"\bmolecular dynamics simulations?\b"],
    "Meta-analysis": [r"\bmeta-analys[ie]s\b"],
    "Systematic review": [r"\bsystematic reviews?\b"],
    "Randomized controlled trial": [r"\brandomi[sz]ed controlled trials?\b"],
    "Cohort study": [r"\b(?:prospective|retrospective) cohort stud(?:y|ies)\b"],
    "Mendelian randomization": [r"\bMendelian randomi[sz]ation\b"],
    "CRISPR-Cas9 gene editing": [r"\bCRISPR(?:/|-)Cas9\b"],
    "Single-cell RNA sequencing": [r"\bsingle-cell RNA sequencing\b", r"\bscRNA-seq\b"],
    "Mass spectrometry": [r"\bmass spectrometry\b"],
    "BM25": [r"\bBM25\b"],
}

DATASETS: dict[str, list[str]] = {
    "ImageNet": [r"\bImageNet\b"],
    "MNIST": [r"\bMNIST\b"],
    "CIFAR-10": [r"\bCIFAR-10\b"],
    "CIFAR-100": [r"\bCIFAR-100\b"],
    "MS COCO": [r"\bMS[- ]COCO\b"],
    "SQuAD": [r"\bSQuAD\b"],
    "GLUE": [r"\bGLUE benchmark\b"],
    "SuperGLUE": [r"\bSuperGLUE\b"],
    "MS MARCO": [r"\bMS[- ]MARCO\b"],
    "BEIR": [r"\bBEIR\b"],
    "Natural Questions": [r"\bNatural Questions\b"],
    "HotpotQA": [r"\bHotpotQA\b"],
    "PubMedQA": [r"\bPubMedQA\b"],
    "WikiText-103": [r"\bWikiText-103\b"],
    "Penn Treebank": [r"\bPenn Treebank\b"],
    "LibriSpeech": [r"\bLibriSpeech\b"],
    "KITTI": [r"\bKITTI\b"],
    "Cityscapes": [r"\bCityscapes\b"],
    "UK Biobank": [r"\bUK Biobank\b"],
    "The Cancer Genome Atlas": [r"\bThe Cancer Genome Atlas\b", r"\bTCGA\b"],
    "MIMIC-III": [r"\bMIMIC-III\b"],
    "MIMIC-IV": [r"\bMIMIC-IV\b"],
    "ADNI": [r"\bADNI\b", r"\bAlzheimer's Disease Neuroimaging Initiative\b"],
    "Human Connectome Project": [r"\bHuman Connectome Project\b"],
}

_COMPILED = {
    kind: {name: [re.compile(p) for p in patterns] for name, patterns in table.items()}
    for kind, table in (("methodology", METHODOLOGIES), ("dataset", DATASETS))
}
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def find_mentions(text: str, kind: str) -> list[tuple[str, str]]:
    """(canonical name, the sentence it appears in) for each gazetteer entry mentioned."""
    if not text:
        return []
    sentences = _SENTENCE.split(text)
    found = []
    for name, patterns in _COMPILED[kind].items():
        for sentence in sentences:
            if any(p.search(sentence) for p in patterns):
                found.append((name, sentence.strip()[:500]))
                break
    return found
