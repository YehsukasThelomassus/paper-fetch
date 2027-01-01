"""Edition, language and version checks for a requested publication.

Constraint semantics
  * A constraint the request states must be CONFIRMED by the document or candidate. A conflicting
    value rejects; an unknown value is "unconfirmed" and is never counted as a match.
  * An explicitly accepted substitute (the user chose a candidate that differs) replaces the
    requested value for that field; the substitution is recorded with the work, never inferred.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from typing import Any, Dict, List, Mapping, Optional, Tuple

# Fields that select a manifestation of a work (not the work itself).
CONSTRAINT_FIELDS = ("version", "edition", "translator", "language", "pages")

_VERSION_SYNONYMS = {
    "preprint": "preprint", "submittedversion": "preprint", "submitted": "preprint", "submitted version": "preprint",
    "eprint": "preprint", "e-print": "preprint", "working paper": "preprint",
    "accepted": "accepted", "acceptedversion": "accepted", "accepted manuscript": "accepted", "aam": "accepted",
    "postprint": "accepted", "author accepted manuscript": "accepted",
    "published": "published", "publishedversion": "published", "version_of_record": "published",
    "version of record": "published", "vor": "published", "publisher version": "published",
}


def normalize_version(value: Any) -> Optional[str]:
    """Canonical version: preprint | accepted | published | None (unknown)."""
    if value in (None, ""):
        return None
    text = " ".join(str(value).replace("_", " ").split()).casefold()
    return _VERSION_SYNONYMS.get(text) or _VERSION_SYNONYMS.get(text.replace(" ", "")) or \
        _VERSION_SYNONYMS.get(text.replace(" ", "_"))


def _fold(value: Any) -> Optional[str]:
    if value in (None, "", []):
        return None
    if isinstance(value, (list, tuple)):
        parts = [_fold(v) for v in value]
        parts = [p for p in parts if p]
        return "; ".join(sorted(parts)) if parts else None
    text = unicodedata.normalize("NFKC", str(value))
    return " ".join(text.split()).casefold() or None


def _pages(value: Any) -> Optional[str]:
    text = _fold(value)
    if text is None:
        return None
    return re.sub(r"\s*[-‐-―]+\s*", "-", text)


def _edition(value: Any) -> Optional[str]:
    text = _fold(value)
    if text is None:
        return None
    m = re.match(r"^(\d+)(?:st|nd|rd|th|\.)?(?:\s*(?:ed\.?|edition|aufl\.?|auflage))?$", text)
    return m.group(1) if m else text


# Language names and ISO 639-1/-2 codes -> one ISO 639-1 code. Anything not in the table is kept
# whole (never truncated), so an unknown spelling can only fail to match, never match another language.
_LANGUAGES = {
    "en": ("en", "eng", "english", "englisch", "anglais", "inglés", "ingles", "inglese"),
    "de": ("de", "deu", "ger", "german", "deutsch", "allemand", "alemán", "aleman", "tedesco"),
    "fr": ("fr", "fra", "fre", "french", "français", "francais", "französisch", "franzosisch", "francés", "frances"),
    "es": ("es", "spa", "spanish", "español", "espanol", "castellano", "spanisch", "espagnol"),
    "it": ("it", "ita", "italian", "italiano", "italienisch", "italien"),
    "pt": ("pt", "por", "portuguese", "português", "portugues", "portugiesisch"),
    "pl": ("pl", "pol", "polish", "polski", "polnisch"),
    "nl": ("nl", "nld", "dut", "dutch", "nederlands", "niederländisch"),
    "sv": ("sv", "swe", "swedish", "svenska", "schwedisch"),
    "sw": ("sw", "swa", "swahili", "kiswahili"),
    "da": ("da", "dan", "danish", "dansk", "dänisch"),
    "no": ("no", "nor", "nb", "nob", "nn", "nno", "norwegian", "norsk", "norwegisch"),
    "fi": ("fi", "fin", "finnish", "suomi"),
    "et": ("et", "est", "estonian", "eesti"),
    "lv": ("lv", "lav", "latvian", "latviešu", "lettisch"),
    "la": ("la", "lat", "latin", "latina", "latein"),
    "el": ("el", "ell", "gre", "greek", "modern greek", "griechisch"),
    "grc": ("grc", "ancient greek", "altgriechisch"),
    "ru": ("ru", "rus", "russian", "русский", "russisch"),
    "ar": ("ar", "ara", "arabic", "arabisch", "العربية"),
    "hy": ("hy", "hye", "arm", "armenian", "armenisch"),
    "he": ("he", "heb", "hebrew", "hebräisch"),
    "zh": ("zh", "zho", "chi", "chinese", "chinesisch", "中文"),
    "ja": ("ja", "jpn", "japanese", "japanisch", "日本語"),
    "ko": ("ko", "kor", "korean", "koreanisch"),
    "tr": ("tr", "tur", "turkish", "türkçe", "türkisch"),
    "cs": ("cs", "ces", "cze", "czech", "čeština", "tschechisch"),
    "hu": ("hu", "hun", "hungarian", "magyar", "ungarisch"),
}
_LANGUAGE_INDEX = {name: code for code, names in _LANGUAGES.items() for name in names}


def _language(value: Any) -> Optional[str]:
    text = _fold(value)
    if text is None:
        return None
    base = re.split(r"[-_]", text, maxsplit=1)[0] if re.fullmatch(r"[a-z]{2,3}[-_][a-z0-9]{2,8}", text) else text
    return _LANGUAGE_INDEX.get(text) or _LANGUAGE_INDEX.get(base) or text


_NORMALIZERS = {"version": normalize_version, "edition": _edition, "translator": _fold,
                "language": _language, "pages": _pages}


def constraints(fields: Mapping[str, Any]) -> Dict[str, str]:
    """Normalized manifestation constraints stated by a request (empty when none)."""
    out: Dict[str, str] = {}
    for name in CONSTRAINT_FIELDS:
        raw = fields.get(name)
        if name == "translator" and raw in (None, "", []):
            raw = fields.get("editor_translator")
        value = _NORMALIZERS[name](raw)
        if value:
            out[name] = value
    # An unrecognised version string is still a constraint: it can never be confirmed automatically.
    if fields.get("version") not in (None, "") and "version" not in out:
        out["version"] = "unrecognised:" + (_fold(fields.get("version")) or "")
    return out


def digest(cons: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(dict(cons), sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def effective(requested: Mapping[str, Any], chosen: Optional[Mapping[str, Any]] = None) -> Dict[str, str]:
    """The constraints in force: the request's, overridden field by field ONLY by a substitute the
    user explicitly accepted (chosen["accepted_substitute"] is True)."""
    cons = constraints(requested)
    if chosen and chosen.get("accepted_substitute") is True:
        accepted = constraints(chosen)
        for name in CONSTRAINT_FIELDS:
            if name in accepted:
                cons[name] = accepted[name]
            elif name in (chosen.get("accepted_fields") or ()):
                cons.pop(name, None)   # the user accepted "whatever the candidate has" for this field
    return cons


# Fields an exact manifestation identifier pins. A DOI or arXiv id is registered per manifestation
# (edition, translation, chapter), but preprint and version-of-record copies are routinely offered
# for one DOI, so `version` is never pinned by a DOI. An ISBN pins an edition, not a page range.
PINNED_BY = {"doi": frozenset({"edition", "translator", "language", "pages"}),
             "arxiv": frozenset({"edition", "translator", "language", "pages"}),
             "isbn": frozenset({"edition", "translator", "language"})}


def pinned_fields(requested: Mapping[str, Any], matched_identifiers: Mapping[str, Any]) -> frozenset:
    """Constraint fields confirmed because the document carries the request's exact identifier."""
    out: set = set()
    for kind, fields in PINNED_BY.items():
        want, have = requested.get(kind), matched_identifiers.get(kind)
        if want and have and str(want).strip().casefold() == str(have).strip().casefold():
            out |= fields
    if is_part_of_volume(requested):
        # A chapter/section request with a DOI may carry the VOLUME's DOI: the whole-book file would
        # match it, so the requested page range must be confirmed by metadata or operator assertion.
        out.discard("pages")
    return frozenset(out)


_PART_TYPES = frozenset({"chapter", "book-chapter", "book_chapter", "book-section", "section", "incollection",
                         "inbook", "book-part", "entry", "reference-entry", "encyclopedia-entry"})


def is_part_of_volume(requested: Mapping[str, Any]) -> bool:
    work_type = _fold(requested.get("work_type")) or ""
    return work_type.replace(" ", "-") in _PART_TYPES


def check(cons: Mapping[str, str], have: Mapping[str, Any],
          pinned: frozenset = frozenset()) -> Tuple[bool, List[str], List[str]]:
    """Compare constraints with a document's or candidate's metadata.

    Returns (confirmed, conflicts, unconfirmed). A constraint is confirmed when `have` states an
    equal normalized value, or when it is pinned by an exact identifier match and `have` states no
    conflicting value. `confirmed` is True only when every constraint is confirmed."""
    stated = constraints(have)
    conflicts, unconfirmed = [], []
    for name, want in cons.items():
        got = stated.get(name)
        if got is None:
            if name not in pinned:
                unconfirmed.append(name)
        elif got != want:
            conflicts.append(name)
    return (not conflicts and not unconfirmed), conflicts, unconfirmed


def compatible(cons: Mapping[str, str], have: Mapping[str, Any]) -> bool:
    """A candidate may be tried: no stated conflict, and a version constraint is confirmed
    (versions are the one field discovery sources reliably state)."""
    confirmed, conflicts, unconfirmed = check(cons, have)
    return not conflicts and "version" not in unconfirmed
