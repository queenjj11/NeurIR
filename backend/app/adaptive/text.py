"""Tokenisation shared by the sparse index and query understanding."""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

import snowballstemmer

ANALYZER_VERSION = "neurir-analyzer:v1 (nfkd-fold, lowercase, stopwords, snowball-english)"
_TOKEN = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")
_STEMMER = snowballstemmer.stemmer("english")

# A standard English stop list (Lucene/Anserini's default plus question words).
# Scientific function words such as "effect" or "role" are kept: they can matter.
STOPWORDS = frozenset("""
a an and are as at be but by for if in into is it no not of on or such that the their then there
these they this to was will with what which who whom whose when where why how does do did can could
should would may might i me my we our you your he she his her its them those am been being have has
had having from about above after again against all any both each few more most other some only own
same so than too very s t just don now also via vs versus between within without upon onto
""".split())


def fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def raw_tokens(text: str) -> list[str]:
    """Lower-cased, accent-folded word tokens; hyphenated words are also split."""
    out: list[str] = []
    for tok in _TOKEN.findall(fold(text)):
        tok = tok.replace("'", "")
        if "-" in tok:
            parts = [p for p in tok.split("-") if p]
            out.extend(parts)
            out.append(tok.replace("-", ""))  # "single-cell" also matches "singlecell"
        else:
            out.append(tok)
    return out


@lru_cache(maxsize=200_000)
def stem(token: str) -> str:
    return _STEMMER.stemWord(token)


def analyze(text: str) -> list[str]:
    """Index/query terms: tokens minus stop words, Snowball-stemmed."""
    return [stem(t) for t in raw_tokens(text) if t not in STOPWORDS and len(t) > 1 or t.isdigit()]


def content_words(text: str) -> list[str]:
    """Unstemmed tokens without stop words, in order (for display and phrase rules)."""
    return [t for t in _TOKEN.findall(fold(text)) if t not in STOPWORDS]
