"""Rule-based query understanding.

``interpret`` turns a free-text research query into a validated
``QueryInterpretation``. It needs no language model: every field comes from an
explicit pattern, the curated vocabulary or the Phase 2 gazetteer, and the
names of the rules that fired are returned so the routing decision can be
inspected and tested.
"""
from __future__ import annotations

import datetime as _dt
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..database.identity import normalize_arxiv_id, normalize_doi
from ..graph.gazetteer import find_mentions
from .text import STOPWORDS, fold
from .vocabulary import ACRONYMS, DATASET_CUES, DATASET_NAMES, METHOD_ALIASES, METHOD_CUES, SYNONYM_SETS

Intent = Literal["known_item", "definition", "methodology", "comparative", "dataset_discovery",
                 "author", "recent", "citation", "exploratory"]
EntityKind = Literal["doi", "arxiv", "pmid", "quoted_phrase", "acronym", "methodology", "dataset",
                     "author", "institution", "year"]
UNDERSTANDING_VERSION = "neurir-understanding:v2"  # v2 (Phase 3.1): author, recency, year and intent precision fixes
RECENT_WINDOW_YEARS = 3  # "recent" = the reference year and the two before it


class Entity(BaseModel):
    text: str
    kind: EntityKind
    normalized: Optional[str] = None


class TemporalConstraint(BaseModel):
    year_from: Optional[int] = None
    year_to: Optional[int] = None
    recency: bool = False
    expression: str


class QueryInterpretation(BaseModel):
    original: str
    normalized: str
    intent: Intent
    secondary_intents: list[Intent] = Field(default_factory=list)
    rules_fired: list[str] = Field(default_factory=list)
    topic: str
    concepts: list[str] = Field(default_factory=list)
    entities: list[Entity] = Field(default_factory=list)
    methodologies: list[str] = Field(default_factory=list)
    datasets: list[str] = Field(default_factory=list)
    acronyms: list[str] = Field(default_factory=list)
    temporal: Optional[TemporalConstraint] = None
    authors: list[str] = Field(default_factory=list)
    institutions: list[str] = Field(default_factory=list)
    identifiers: dict[str, str] = Field(default_factory=dict)
    comparison_targets: list[str] = Field(default_factory=list)
    is_question: bool = False
    title_like: bool = False
    specificity: float = Field(ge=0.0, le=1.0, description="Share of content words that are technical terms")
    ambiguity: list[str] = Field(default_factory=list)
    retrieval_text: str = Field(description="Query text with routing cues, dates and author clauses removed")


# --- patterns ----------------------------------------------------------------

_DOI = re.compile(r"\b(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/[^\s\"'<>]+)", re.I)
_ARXIV = re.compile(r"\b(?:arxiv:\s*|arxiv\.org/(?:abs|pdf)/)?(\d{4}\.\d{4,5}(?:v\d+)?)\b", re.I)
_ARXIV_OLD = re.compile(r"\barxiv:\s*([a-z\-]+(?:\.[A-Z]{2})?/\d{7})\b", re.I)
_PMID = re.compile(r"\bpmid:?\s*(\d{1,9})\b", re.I)
_QUOTED = re.compile(r"[\"“”]([^\"“”]{3,200})[\"“”]")
_NAME = r"(?:[A-Z][a-zA-Z'’\-]+|[A-Z]\.)(?:\s+(?:[A-Z][a-zA-Z'’\-]+|[A-Z]\.|van|von|de|der|da|di|le|la)){0,3}"
# A person's name without a request cue: 2–4 tokens, each an initial or a Capitalised word (no all-caps,
# digits or lower-case hyphen parts, which are gene, protein or chemical names), followed by the end of
# the query, punctuation or a function word, never by a lower-case noun ("by West Nile virus").
_NAME_TOKEN = r"[A-Z][a-z]+(?:[A-Z][a-z]+|['’][A-Z][a-z]+|-[A-Z][a-z]+)?"  # Hinton, LeCun, O'Brien, Smith-Jones
_PERSON = (rf"(?:[A-Z]\.\s?)*(?:{_NAME_TOKEN}|[A-Z]\.)(?:\s+(?:van|von|de|der|da|di|le|la))?"
           rf"(?:\s+(?:[A-Z]\.|{_NAME_TOKEN})){{1,3}}")
_AFTER_NAME = r"(?=\s*$|\s*[,.;:?!)]|\s+(?:on|in|about|from|at|and|for|since|published|with|during|between|before|after|et)\b)"
_AUTHOR_PATTERNS = [
    ("author:by", re.compile(rf"\b(?:(?:papers?|work|research|articles?|studies|publications?)\s+(?:written\s+|authored\s+|published\s+)?|written\s+|authored\s+)by\s+({_NAME}){_AFTER_NAME}")),
    ("author:by_name", re.compile(rf"\bby\s+({_PERSON}){_AFTER_NAME}")),
    ("author:field", re.compile(r"\bauthor\s*[:=]\s*([^,;]+)", re.I)),
    ("author:et_al", re.compile(rf"\b({_NAME})\s+et\s+al\b")),
    ("author:possessive", re.compile(rf"\b({_NAME})['’]s\s+(?:papers?|work|research|publications?|lab|group)\b")),
]
_INST_WORDS = r"(?:University|Institute|Institut|Laboratory|Lab|College|Hospital|Center|Centre|School|Foundation|Academy)"
_INSTITUTION_PATTERNS = [
    re.compile(rf"\b((?:[A-Z][\w&\-]+\s+)*{_INST_WORDS}(?:\s+(?:of|for)\s+[A-Z][\w\-]+(?:\s+[A-Z][\w\-]+)*)?)"),
    re.compile(r"\b(?:at|from)\s+(MIT|CMU|UCL|ETH Zurich|EPFL|Stanford|Harvard|Oxford|Cambridge|Berkeley|Caltech|Princeton|Yale|DeepMind|Google|Microsoft|Meta|OpenAI|Anthropic|NIH|CERN|EMBL|EBI)\b"),
]
_YEAR = r"(19[5-9]\d|20[0-4]\d)"
_TEMPORAL = [
    ("temporal:range", re.compile(rf"\b(?:from|between)\s+{_YEAR}\s+(?:to|and|until|-|–)\s+{_YEAR}\b", re.I), "range"),
    ("temporal:span", re.compile(rf"\b{_YEAR}\s*(?:-|–|to)\s*{_YEAR}\b"), "range"),
    ("temporal:since", re.compile(rf"\b(?:since|after|from|post)\s+{_YEAR}\b", re.I), "since"),
    ("temporal:before", re.compile(rf"\b(?:before|until|prior to|pre)\s+{_YEAR}\b", re.I), "before"),
    ("temporal:in", re.compile(rf"\b(?:in|during|published in)\s+{_YEAR}\b", re.I), "in"),
    ("temporal:last_n", re.compile(r"\b(?:(?:in|over|during)\s+the\s+)?(?:last|past|previous)\s+(\d{1,2}|two|three|four|five|ten)\s+years?\b", re.I), "last_n"),
]
# Bare "new", "current" and "emerging" are ordinary words in scientific statements ("new mutations",
# "current users"), so only unambiguous recency words count.
_RECENT = re.compile(r"\b(recent|recently|latest|newest|state[- ]of[- ]the[- ]art|sota|this year|nowadays|up[- ]to[- ]date)\b", re.I)
# A bare year inside a long statement ("… required in 2001") describes the finding, not the publication date.
_PUB_CUE = re.compile(r"\b(?:papers?|articles?|studies|publications?|published|literature|research|work|reviews?)\b", re.I)
LONG_STATEMENT_TOKENS = 12
_NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "ten": 10}

_DEFINITION = re.compile(r"^\s*(?:what\s+(?:is|are|does)|what's|define|definition\s+of|meaning\s+of|explain|"
                         r"introduction\s+to|overview\s+of|tutorial\s+on|basics\s+of)\b", re.I)
_METHOD_Q = re.compile(r"\b(?:how\s+to|how\s+can\s+(?:i|we|one|you)|methods?\s+(?:for|to|of)|approach(?:es)?\s+(?:for|to)|"
                       r"techniques?\s+(?:for|to)|algorithms?\s+(?:for|to)|ways?\s+to|protocols?\s+for|pipeline\s+for)\b", re.I)
_DATASET_Q = re.compile(r"\b(?:datasets?|benchmarks?|corpus|corpora|databases?|data\s+sets?|cohorts?)\b", re.I)
_COMPARE = re.compile(r"\b(?:vs\.?|versus|compared\s+(?:to|with)|comparison\s+(?:of|between)|compare|comparing|"
                      r"difference\s+between|differences\s+between|better\s+than|outperform(?:s|ing)?)\b", re.I)
_CITATION = re.compile(r"\b(?:cit(?:es|ing|ed\s+by|ations?\s+(?:of|to))|papers\s+that\s+cite|related\s+work|"
                       r"references?\s+(?:of|in)|follow[- ]up\s+(?:work|studies|papers)|builds?\s+on|"
                       r"extends?|similar\s+(?:papers|work|studies)\s+to|influential\s+papers)\b", re.I)
_RELATIONAL = re.compile(r"\b(?:effects?|impacts?|role|roles|relationship|association|associated|influence|"
                         r"causes?|risk|risks|outcomes?|efficacy|difference)\b", re.I)
_QUESTION = re.compile(r"^\s*(?:what|how|why|which|when|where|who|is|are|does|do|can|could|should)\b|\?\s*$", re.I)
_CUE_WORDS = frozenset("""paper papers article articles study studies research work works publication publications
literature find show list give search recent recently latest newest new current emerging survey review overview
using use used based""".split())


def _clean_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


_EDGE_WORDS = frozenset("""paper papers article articles study studies publication publications literature research
work works find show me list give search for on about regarding into from in of the a an and at by with""".split())


def _strip_edges(text: str) -> str:
    """Drop generic request words ("papers on", "in the") left at either end after clause removal."""
    words = text.strip(" ,.;:-").split()
    while words and fold(words[0]).strip(",.;:") in _EDGE_WORDS:
        words.pop(0)
    while words and fold(words[-1]).strip(",.;:") in _EDGE_WORDS:
        words.pop()
    return " ".join(words).strip(" ,.;:-")


def _phrases(text: str) -> list[str]:
    """RAKE-style candidate phrases: runs of content words split at stop/cue words and punctuation."""
    phrases, current = [], []
    for raw in re.findall(r"[A-Za-z0-9][A-Za-z0-9'’\-]*|[^\sA-Za-z0-9]", text):
        word = fold(raw).strip("'’")
        if not re.match(r"[a-z0-9]", word) or word in STOPWORDS or word in _CUE_WORDS:
            if current:
                phrases.append(" ".join(current))
            current = []
        else:
            current.append(raw)
    if current:
        phrases.append(" ".join(current))
    return [p for p in phrases if len(p) > 1]


_SYNONYM_TERMS = {t for s in SYNONYM_SETS for t in s}
_METHOD_TERMS = {fold(a) for aliases in METHOD_ALIASES.values() for a in aliases}


def _is_technical(word: str) -> bool:
    w = fold(word)
    return (w in ACRONYMS or any(ch.isdigit() for ch in w) or "-" in w
            or (len(word) > 1 and word.isupper()) or w in _METHOD_TERMS or len(w) >= 11)


def interpret(query: str, *, reference_year: Optional[int] = None) -> QueryInterpretation:
    """Interpret ``query``. ``reference_year`` defaults to the current year (pass it in tests)."""
    year_now = reference_year or _dt.date.today().year
    original = query
    text = _clean_space(query)
    rules: list[str] = []
    entities: list[Entity] = []
    ambiguity: list[str] = []
    identifiers: dict[str, str] = {}
    residue = text  # text with recognised clauses removed → retrieval text

    # Identifiers ---------------------------------------------------------------
    for m in _DOI.finditer(text):
        try:
            identifiers["doi"] = normalize_doi(m.group(1).rstrip(".,;)"))
            entities.append(Entity(text=m.group(0), kind="doi", normalized=identifiers["doi"]))
            rules.append("identifier:doi")
            residue = residue.replace(m.group(0), " ")
        except ValueError:
            pass
    for pattern in (_ARXIV_OLD, _ARXIV):
        for m in pattern.finditer(residue):
            try:
                identifiers["arxiv"] = normalize_arxiv_id(m.group(1))
                entities.append(Entity(text=m.group(0), kind="arxiv", normalized=identifiers["arxiv"]))
                rules.append("identifier:arxiv")
                residue = residue.replace(m.group(0), " ")
            except ValueError:
                pass
    for m in _PMID.finditer(residue):
        identifiers["pmid"] = str(int(m.group(1)))
        entities.append(Entity(text=m.group(0), kind="pmid", normalized=identifiers["pmid"]))
        rules.append("identifier:pmid")
        residue = residue.replace(m.group(0), " ")

    # Quoted phrases --------------------------------------------------------------
    quoted = [m.group(1).strip() for m in _QUOTED.finditer(text)]
    # Author, date and institution cues are looked for outside quoted phrases: a quoted title is a known item.
    scan = lambda: _QUOTED.sub(" ", residue)
    for q in quoted:
        entities.append(Entity(text=q, kind="quoted_phrase"))
    if quoted:
        rules.append("quoted_phrase")

    # Temporal ------------------------------------------------------------------
    temporal: Optional[TemporalConstraint] = None
    long_statement = len(re.findall(r"\w+", text)) > LONG_STATEMENT_TOKENS and not _PUB_CUE.search(text)
    for name, pattern, kind in _TEMPORAL:
        m = pattern.search(scan())
        if not m:
            continue
        if long_statement and kind in ("in", "since", "before") and "publish" not in fold(m.group(0)):
            ambiguity.append("year_in_statement_not_used_as_filter")
            break
        if kind == "range":
            a, b = sorted((int(m.group(1)), int(m.group(2))))
            temporal = TemporalConstraint(year_from=a, year_to=b, expression=m.group(0))
        elif kind == "since":
            y = int(m.group(1))
            temporal = TemporalConstraint(year_from=y if fold(m.group(0)).startswith(("since", "from")) else y + 1,
                                          expression=m.group(0))
        elif kind == "before":
            y = int(m.group(1))
            temporal = TemporalConstraint(year_to=y - 1 if not fold(m.group(0)).startswith("until") else y,
                                          expression=m.group(0))
        elif kind == "in":
            y = int(m.group(1))
            temporal = TemporalConstraint(year_from=y, year_to=y, expression=m.group(0))
        else:
            raw = fold(m.group(1))
            n = int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]
            temporal = TemporalConstraint(year_from=year_now - n + 1, year_to=year_now, recency=True, expression=m.group(0))
        rules.append(name)
        residue = residue.replace(m.group(0), " ")
        entities.append(Entity(text=m.group(0), kind="year"))
        break
    recent = _RECENT.search(scan())
    if recent:
        rules.append("temporal:recent_word")
        if temporal is None:
            temporal = TemporalConstraint(year_from=year_now - RECENT_WINDOW_YEARS + 1, year_to=year_now,
                                          recency=True, expression=recent.group(0))
        else:
            temporal.recency = True
        residue = residue.replace(recent.group(0), " ", 1)
    if temporal and temporal.year_from and temporal.year_to and temporal.year_from > temporal.year_to:
        ambiguity.append("temporal_constraint_is_empty")

    # Authors and institutions ------------------------------------------------------
    authors: list[str] = []
    for name, pattern in _AUTHOR_PATTERNS:
        for m in pattern.finditer(scan()):
            candidate = _clean_space(m.group(1)).strip(" .,")
            if candidate and fold(candidate) not in STOPWORDS and candidate not in authors \
                    and not re.search(_INST_WORDS, candidate):
                authors.append(candidate)
                rules.append(name)
                entities.append(Entity(text=candidate, kind="author"))
                residue = residue.replace(m.group(0), " ")
    institutions: list[str] = []
    for pattern in _INSTITUTION_PATTERNS:
        for m in pattern.finditer(scan()):
            inst = _clean_space(m.group(1))
            if inst not in institutions and len(inst) > 2:
                institutions.append(inst)
                entities.append(Entity(text=inst, kind="institution"))
                rules.append("institution")
                residue = residue.replace(m.group(0), " ")

    # Methodologies, datasets, acronyms ----------------------------------------------
    methodologies = [n for n, _ in find_mentions(text, "methodology")]
    folded = fold(text)
    for canonical, aliases in METHOD_ALIASES.items():
        if canonical in methodologies:
            continue
        for alias in aliases:
            # Short upper-case aliases (GNN, RCT) must appear in upper case, so ordinary words never match.
            hit = (re.search(rf"\b{re.escape(alias)}s?\b", text) if alias.isupper() and len(alias) <= 5
                   else re.search(rf"\b{re.escape(fold(alias))}s?\b", folded))
            if hit:
                methodologies.append(canonical)
                break
    datasets = [n for n, _ in find_mentions(text, "dataset")]
    for name in DATASET_NAMES:
        if name not in datasets and len(name) > 4 and re.search(rf"\b{re.escape(fold(name))}\b", folded):
            datasets.append(name)
    for m_name in methodologies:
        entities.append(Entity(text=m_name, kind="methodology", normalized=m_name))
    for d_name in datasets:
        entities.append(Entity(text=d_name, kind="dataset", normalized=d_name))
    if methodologies:
        rules.append("entity:methodology")
    if datasets:
        rules.append("entity:dataset")

    acronyms: list[str] = []
    words_folded = set(re.findall(r"[a-z0-9]+", folded))
    for raw in re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{1,9}\b", text):
        entry = ACRONYMS.get(raw.lower())
        # Acronyms must be written with at least two capitals (MRI, scRNA-seq, ViT) to count.
        if entry and sum(ch.isupper() for ch in raw) >= 2 and entry.short not in acronyms:
            acronyms.append(entry.short)
            entities.append(Entity(text=raw, kind="acronym", normalized=entry.long))
            if entry.contexts and not (entry.contexts & words_folded):
                ambiguity.append(f"ambiguous_acronym:{entry.short}")
    if acronyms:
        rules.append("entity:acronym")

    # Comparison -----------------------------------------------------------------
    comparison_targets: list[str] = []
    cmp = _COMPARE.search(residue)
    if cmp:
        rules.append("intent:comparative")
        between = re.search(r"\b(?:between|of)\s+(.+?)\s+and\s+(.+)$", residue[cmp.start():], re.I)
        if between:
            comparison_targets = [between.group(1), between.group(2)]
        else:
            left, right = residue[:cmp.start()], residue[cmp.end():]
            comparison_targets = [left, right]
        comparison_targets = [_clean_space(re.sub(r"^(?:compare|comparing)\s+", "", t, flags=re.I)).strip(" ?.,")
                              for t in comparison_targets]
        comparison_targets = [t for t in comparison_targets if t]
        if len(comparison_targets) < 2:
            ambiguity.append("comparison_with_one_side")

    # Intent cues -------------------------------------------------------------------
    is_question = bool(_QUESTION.search(text))
    flags = {
        # "What is X" is a definition only when X is a short term; "what are the effects of …" is a question.
        "definition": bool(_DEFINITION.search(text)) and len(_DEFINITION.sub(" ", text).split()) <= 6
                      and not _RELATIONAL.search(text),
        "methodology": bool(_METHOD_Q.search(text)) or (bool(methodologies) and bool(set(fold(text).split()) & METHOD_CUES)),
        "dataset_discovery": bool(_DATASET_Q.search(text)),
        "citation": bool(_CITATION.search(text)),
        "comparative": bool(cmp),
        "author": bool(authors or institutions),
        "recent": bool(temporal and temporal.recency),
    }
    for name, on in flags.items():
        if on and f"intent:{name}" not in rules:
            rules.append(f"intent:{name}")

    content = [w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9'’\-]*", text) if fold(w) not in STOPWORDS]
    words = re.findall(r"[A-Za-z][A-Za-z'’\-]*", text)
    capitalised = [w for w in words if w[0].isupper()]
    title_like = (len(words) >= 4 and not is_question and len(capitalised) / max(1, len(words)) >= 0.6
                  and not any(flags[k] for k in ("definition", "citation", "comparative")))
    whole_quoted = bool(quoted) and len(quoted[0]) >= len(text) - 4
    if title_like:
        rules.append("known_item:title_like")

    order = []
    if identifiers:
        order.append("known_item")
    if whole_quoted:
        order.append("known_item")
    order += [k for k in ("citation", "comparative", "author", "dataset_discovery", "methodology", "definition") if flags[k]]
    if title_like:
        order.append("known_item")
    if flags["recent"]:
        order.append("recent")
    order.append("exploratory")
    seen: list[str] = []
    for k in order:
        if k not in seen:
            seen.append(k)
    intent = seen[0]
    secondary = [k for k in seen[1:] if k != "exploratory"]

    # Concepts, topic, retrieval text ----------------------------------------------------
    for pattern in (_DEFINITION, _CITATION, _METHOD_Q):
        residue = pattern.sub(" ", residue)
    residue = re.sub(r"\b(?:papers?|articles?|studies|publications?|literature|research)\s+(?:on|about|regarding|into)\b",
                     " ", residue, flags=re.I)
    retrieval_text = _strip_edges(_clean_space(re.sub(r"[?!]+", " ", residue)))
    if not retrieval_text:
        retrieval_text = text
    concepts = []
    for p in _phrases(retrieval_text):
        if p.lower() not in (c.lower() for c in concepts):
            concepts.append(p)
    topic = " ".join(concepts) if concepts else retrieval_text
    technical = [w for w in content if _is_technical(w)]
    multiword = sum(1 for s in _SYNONYM_TERMS | _METHOD_TERMS if " " in s and s in folded)
    specificity = min(1.0, (len(technical) + multiword) / max(1, len(content)))

    if len(content) == 0:
        ambiguity.append("no_content_words")
    elif len(content) == 1 and not identifiers:
        ambiguity.append("single_word_query")
    if not technical and not methodologies and len(content) <= 3 and intent == "exploratory":
        ambiguity.append("broad_query")

    return QueryInterpretation(
        original=original, normalized=text, intent=intent, secondary_intents=secondary, rules_fired=rules,
        topic=topic, concepts=concepts, entities=entities, methodologies=methodologies, datasets=datasets,
        acronyms=acronyms, temporal=temporal, authors=authors, institutions=institutions,
        identifiers=identifiers, comparison_targets=comparison_targets, is_question=is_question,
        title_like=title_like, specificity=round(specificity, 3), ambiguity=ambiguity,
        retrieval_text=retrieval_text,
    )
