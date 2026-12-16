"""Normalisation helpers for author identity resolution."""

import re
import unicodedata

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
