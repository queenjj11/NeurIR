"""Normalisation helpers for author identity resolution."""

import re
import unicodedata
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

_ORCID_RE = re.compile(r"^(\d{4})-?(\d{4})-?(\d{4})-?(\d{3}[\dX])$")
_SCHEME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def comparison_key(text: str) -> str:
    """Accent-folded, case-folded, punctuation-collapsed key for names and affiliations.

    Equal keys mean "possibly the same entity", never "the same entity".
    """
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^\w]+", " ", ascii_only.casefold()).strip()


def normalize_orcid(value: str) -> str:
    """Return the canonical 0000-0000-0000-000X form, or raise ValueError.

    Accepts bare IDs and https://orcid.org/ URLs and verifies the ISO 7064
    MOD 11-2 check character, so a mistyped ORCID cannot link two people.
    """
    raw = value.strip().upper()
    for prefix in ("HTTPS://ORCID.ORG/", "HTTP://ORCID.ORG/", "ORCID.ORG/"):
        if raw.startswith(prefix):
            raw = raw[len(prefix):]
    match = _ORCID_RE.match(raw)
    if not match:
        raise ValueError(f"not an ORCID iD: {value!r}")
    digits = "".join(match.groups())
    total = 0
    for ch in digits[:-1]:
        total = (total + int(ch)) * 2
    check = (12 - total % 11) % 11
    expected = "X" if check == 10 else str(check)
    if digits[-1] != expected:
        raise ValueError(f"ORCID iD fails checksum: {value!r}")
    return "-".join(match.groups())


def validate_scheme(scheme: str) -> str:
    if not _SCHEME_RE.match(scheme):
        raise ValueError(f"identifier scheme must be lowercase snake_case: {scheme!r}")
    return scheme


# --- Paper identifiers -----------------------------------------------------

PAPER_SINGLE_VALUED = ("doi", "pmid", "pmcid", "arxiv")
_DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
_DOI_PREFIX_RE = re.compile(r"^(?:https?://)?(?:dx\.)?doi\.org/|^doi:\s*", re.IGNORECASE)
_ARXIV_DOI_RE = re.compile(r"^10\.48550/arxiv\.(.+)$")
_ARXIV_NEW_RE = re.compile(r"^(\d{4}\.\d{4,5})(?:v\d+)?$")
_ARXIV_OLD_RE = re.compile(r"^([a-z][a-z\-]*)(?:\.[a-z\-]+)?/(\d{7})(?:v\d+)?$")
_ARXIV_URL_RE = re.compile(r"^(?:https?://)?(?:export\.|www\.)?arxiv\.org/(?:abs|pdf)/(.+?)(?:\.pdf)?/?$", re.IGNORECASE)
_TRACKING_PARAMS = re.compile(r"^(utm_|fbclid$|gclid$)")


def normalize_doi(value: str) -> str:
    """Lower-case bare DOI. DOIs are case-insensitive (DOI Handbook §2.4)."""
    raw = unquote(_DOI_PREFIX_RE.sub("", value.strip())).strip().lower()
    if not _DOI_RE.match(raw):
        raise ValueError(f"not a DOI: {value!r}")
    return raw


def arxiv_id_from_doi(doi: str) -> str | None:
    """arXiv's DataCite DOIs (10.48550/arXiv.NNNN) name the arXiv record itself."""
    match = _ARXIV_DOI_RE.match(doi)
    return normalize_arxiv_id(match.group(1)) if match else None


def normalize_arxiv_id(value: str) -> str:
    """Version-free arXiv ID: 2101.00001 or hep-th/9901001 (subject class dropped)."""
    raw = value.strip()
    url_match = _ARXIV_URL_RE.match(raw)
    if url_match:
        raw = url_match.group(1)
    raw = re.sub(r"^arxiv:\s*", "", raw, flags=re.IGNORECASE)
    new = _ARXIV_NEW_RE.match(raw)
    if new:
        return new.group(1)
    old = _ARXIV_OLD_RE.match(raw.lower())
    if old:
        return f"{old.group(1)}/{old.group(2)}"
    raise ValueError(f"not an arXiv identifier: {value!r}")


def normalize_pmid(value: str) -> str:
    raw = re.sub(r"^pmid:\s*", "", value.strip(), flags=re.IGNORECASE)
    if not re.fullmatch(r"\d{1,9}", raw) or int(raw) == 0:
        raise ValueError(f"not a PMID: {value!r}")
    return str(int(raw))


def normalize_pmcid(value: str) -> str:
    raw = value.strip().upper()
    match = re.fullmatch(r"(?:PMC)?(\d{1,9})", raw)
    if not match or int(match.group(1)) == 0:
        raise ValueError(f"not a PMCID: {value!r}")
    return f"PMC{int(match.group(1))}"


def canonical_url(value: str) -> str:
    """Comparison form of a record URL, or ValueError for non-record URLs.

    A bare host such as https://europepmc.org/ identifies a site, not a paper,
    so it is rejected rather than allowed to link unrelated records.
    """
    parts = urlsplit(value.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"not an http(s) URL: {value!r}")
    host = parts.hostname.lower().removeprefix("www.")
    path = re.sub(r"/+$", "", parts.path)
    if not path:
        raise ValueError(f"URL names a site, not a record: {value!r}")
    query = sorted(
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _TRACKING_PARAMS.match(k)
    )
    return urlunsplit(("https", host, path, urlencode(query), ""))


def identifiers_from_url(value: str) -> list[tuple[str, str]]:
    """Stable identifiers that a well-known landing-page URL encodes."""
    try:
        url = canonical_url(value)
    except ValueError:
        return []
    host_path = url.split("://", 1)[1].split("?", 1)[0]
    found: list[tuple[str, str]] = []
    patterns = [
        (r"^doi\.org/(.+)$", "doi", normalize_doi),
        (r"^dx\.doi\.org/(.+)$", "doi", normalize_doi),
        (r"^(?:export\.)?arxiv\.org/(?:abs|pdf)/(.+?)(?:\.pdf)?$", "arxiv", normalize_arxiv_id),
        (r"^pubmed\.ncbi\.nlm\.nih\.gov/(\d+)$", "pmid", normalize_pmid),
        (r"^europepmc\.org/(?:abstract|article)/med/(\d+)$", "pmid", normalize_pmid),
        (r"^europepmc\.org/(?:articles?|article/pmc)/(pmc\d+)$", "pmcid", normalize_pmcid),
        (r"^(?:www\.)?ncbi\.nlm\.nih\.gov/pmc/articles/(pmc\d+)$", "pmcid", normalize_pmcid),
    ]
    for pattern, scheme, normalize in patterns:
        match = re.match(pattern, host_path, re.IGNORECASE)
        if match:
            try:
                found.append((scheme, normalize(unquote(match.group(1)))))
            except ValueError:
                pass
    return found


def normalize_ror(value: str) -> str:
    raw = re.sub(r"^(?:https?://)?ror\.org/", "", value.strip(), flags=re.IGNORECASE).lower()
    if not re.fullmatch(r"0[a-z0-9]{6}\d{2}", raw):
        raise ValueError(f"not a ROR ID: {value!r}")
    return raw


_PAPER_NORMALIZERS = {"doi": normalize_doi, "arxiv": normalize_arxiv_id, "pmid": normalize_pmid, "pmcid": normalize_pmcid}
_PAPER_PRIORITY = {"doi": 0, "pmid": 1, "pmcid": 2, "arxiv": 3, "url": 5}


def paper_identifier_priority(scheme: str) -> int:
    return _PAPER_PRIORITY.get(scheme, 4)


def collect_paper_identifiers(
    *,
    doi: str | None = None,
    arxiv_id: str | None = None,
    pmid: str | None = None,
    pmcid: str | None = None,
    url: str | None = None,
    extra: dict[str, str] | None = None,
) -> list[tuple[str, str]]:
    """Normalised (scheme, value) pairs, strongest first.

    Raises ValueError for a malformed identifier or a record that carries two
    different values for one single-valued scheme (e.g. two DOIs).
    """
    found: list[tuple[str, str]] = []

    def add_doi(value: str) -> None:
        canonical = normalize_doi(value)
        arxiv = arxiv_id_from_doi(canonical)
        found.append(("arxiv", arxiv) if arxiv else ("doi", canonical))

    if doi:
        add_doi(doi)
    if arxiv_id:
        found.append(("arxiv", normalize_arxiv_id(arxiv_id)))
    if pmid:
        found.append(("pmid", normalize_pmid(pmid)))
    if pmcid:
        found.append(("pmcid", normalize_pmcid(pmcid)))
    for scheme, value in (extra or {}).items():
        validate_scheme(scheme)
        if not value or not str(value).strip():
            continue
        if scheme == "doi":
            add_doi(str(value))
        elif scheme in _PAPER_NORMALIZERS:
            found.append((scheme, _PAPER_NORMALIZERS[scheme](str(value))))
        elif scheme == "url":
            found.append(("url", canonical_url(str(value))))
        else:
            found.append((scheme, str(value).strip()))
    if url:
        found.extend(identifiers_from_url(url))
        try:
            found.append(("url", canonical_url(url)))
        except ValueError:
            pass

    single: dict[str, str] = {}
    out: list[tuple[str, str]] = []
    for scheme, value in found:
        if scheme in PAPER_SINGLE_VALUED:
            if single.setdefault(scheme, value) != value:
                raise ValueError(f"record carries two different {scheme} values: {single[scheme]!r}, {value!r}")
        if (scheme, value) not in out:
            out.append((scheme, value))
    return sorted(out, key=lambda item: paper_identifier_priority(item[0]))
