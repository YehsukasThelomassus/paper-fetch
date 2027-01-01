"""Publication identifier normalization. Pure functions: no I/O, no network.

DOIs are case-insensitive (ISO 26324), so they are lower-cased. Normalization is
conservative: it removes only wrapping that cannot be part of the identifier
(resolver prefixes, `doi:` labels, enclosing brackets/quotes, trailing citation
punctuation and unbalanced closing brackets) and decodes percent-encoding only
when the decoded form is still a syntactically valid DOI. Anything ambiguous
returns None rather than a guessed identifier.

arXiv identifiers are parsed exactly (new style YYMM.NNNNN, old style
archive/YYMMNNN) and keep their explicit version, because different versions are
different documents. The DataCite DOI 10.48550/arXiv.<id> is unversioned and
identifies the e-print as a whole.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import unquote, urlsplit

DOI_RE = re.compile(r"^10\.\d{4,9}/[^\s]+$")
_RESOLVER_HOSTS = ("doi.org", "dx.doi.org", "www.doi.org", "hdl.handle.net")
_WRAPPERS = {"<": ">", "(": ")", "[": "]", '"': '"', "'": "'", "“": "”", "‘": "’"}
_TRAILING = ".,;:"
ARXIV_DOI_PREFIX = "10.48550/arxiv."

_ARXIV_NEW = re.compile(r"^(?P<base>\d{4}\.\d{4,5})(?:v(?P<version>[1-9]\d{0,3}))?$")
_ARXIV_OLD = re.compile(r"^(?P<base>[a-z]+(?:-[a-z]+)*(?:\.[a-z]{2})?/\d{7})(?:v(?P<version>[1-9]\d{0,3}))?$", re.I)
_ARXIV_HOSTS = ("arxiv.org", "www.arxiv.org", "export.arxiv.org")


def _unwrap(s: str) -> str:
    s = s.strip()
    while len(s) >= 2 and s[0] in _WRAPPERS and s[-1] == _WRAPPERS[s[0]]:
        s = s[1:-1].strip()
    return s


def _strip_trailing(s: str) -> str:
    """Remove trailing citation punctuation and closing brackets that are not balanced in s."""
    while s:
        if s[-1] in _TRAILING:
            s = s[:-1]
            continue
        closing = {")": "(", "]": "[", ">": "<", "}": "{"}
        if s[-1] in closing and s.count(s[-1]) > s.count(closing[s[-1]]):
            s = s[:-1]
            continue
        if s[-1] in "\"'”’":
            s = s[:-1]
            continue
        break
    return s


def normalize_doi(identifier: Optional[str]) -> Optional[str]:
    """Return the canonical lower-case DOI, or None if identifier is not unambiguously one DOI."""
    if not isinstance(identifier, str) or not identifier.strip() or len(identifier) > 1000:
        return None
    s = _unwrap(_strip_trailing(_unwrap(identifier)))
    low = s.lower()
    if low.startswith(("http://", "https://")) or low.startswith(tuple(h + "/" for h in _RESOLVER_HOSTS)):
        if not low.startswith(("http://", "https://")):
            s = "https://" + s
        try:
            p = urlsplit(s)
        except ValueError:
            return None
        host = (p.hostname or "").lower().rstrip(".")
        if p.query or p.fragment or p.username is not None or p.password is not None or ":" in p.netloc:
            return None
        path = p.path.lstrip("/")
        if host in ("doi.org", "dx.doi.org", "www.doi.org"):
            s = path
        elif host == "doi.acm.org":
            s = path if path.startswith("10.") else "10.1145/" + path
        else:
            return None
    s = s.strip()
    for label in ("doi:", "doi ", "info:doi/", "urn:doi:"):
        if s.lower().startswith(label):
            s = s[len(label):].strip()
            break
    s = _strip_trailing(s)
    if "%" in s:
        decoded = unquote(s)
        if decoded != s and DOI_RE.match(decoded) and "%" not in decoded:
            s = decoded
        elif not DOI_RE.match(s):
            return None
    s = s.lower()
    if not DOI_RE.fullmatch(s) or any(ord(ch) < 33 or ord(ch) == 127 for ch in s):
        return None
    if any(seg in ("", ".", "..") for seg in s.split("/")[1:]):
        return None  # dot segments could be normalized into a different API path
    return s


@dataclass(frozen=True)
class ArxivId:
    base: str               # e.g. 2303.07103 or hep-th/9901001
    version: Optional[int]  # None = not specified (resolve explicitly, never guess)

    def __str__(self) -> str:
        return self.base + (f"v{self.version}" if self.version else "")

    @property
    def doi(self) -> str:
        return ARXIV_DOI_PREFIX + self.base.lower()

    def with_version(self, version: int) -> "ArxivId":
        return ArxivId(self.base, version)


def _arxiv_token(token: str) -> Optional[ArxivId]:
    token = _strip_trailing(token.strip())
    if token.lower().endswith(".pdf"):
        token = token[:-4]
    for rx in (_ARXIV_NEW, _ARXIV_OLD):
        m = rx.match(token)
        if m:
            base = m.group("base")
            if rx is _ARXIV_OLD:
                archive, number = base.split("/")
                base = archive.lower() + "/" + number
            version = int(m.group("version")) if m.group("version") else None
            return ArxivId(base, version)
    return None


def parse_arxiv(identifier: Optional[str]) -> Optional[ArxivId]:
    """Parse arXiv:ID, an arxiv.org abs/pdf URL, or the 10.48550/arXiv DOI. Otherwise None."""
    if not isinstance(identifier, str) or not identifier.strip() or len(identifier) > 300:
        return None
    s = _unwrap(identifier)
    low = s.lower()
    if low.startswith("arxiv:"):
        return _arxiv_token(s[6:])
    if low.startswith(("http://", "https://")) or low.startswith(tuple(h + "/" for h in _ARXIV_HOSTS)):
        if not low.startswith(("http://", "https://")):
            s = "https://" + s
        try:
            p = urlsplit(s)
        except ValueError:
            return None
        host = (p.hostname or "").lower().rstrip(".")
        if host in _ARXIV_HOSTS and not p.query:
            m = re.match(r"^/(?:abs|pdf)/(.+)$", p.path)
            return _arxiv_token(m.group(1)) if m else None
    doi = normalize_doi(s)
    if doi and doi.startswith(ARXIV_DOI_PREFIX):
        found = _arxiv_token(doi[len(ARXIV_DOI_PREFIX):])
        # The DataCite DOI is unversioned; a versioned suffix is not a valid arXiv DOI.
        return found if found and found.version is None else None
    return None


_PARTICLES = {"van", "von", "de", "da", "das", "dos", "del", "della", "di", "du", "le", "la", "der", "den",
              "ter", "ten", "bin", "ibn", "al", "el", "st.", "y"}


def split_display_name(name: str):
    """Conservatively split a display name ("David J. Chalmers", "Ludwig van Beethoven") into
    family/given. Returns None when the order cannot be inferred safely (single token, commas,
    CJK scripts), so callers keep the literal name rather than guessing."""
    if not isinstance(name, str):
        return None
    tokens = name.split()
    if len(tokens) < 2 or "," in name or any("\u3040" <= ch <= "\u9fff" or "\uac00" <= ch <= "\ud7af" for ch in name):
        return None
    i = len(tokens) - 1
    while i > 1 and tokens[i - 1].casefold() in _PARTICLES:
        i -= 1
    family = " ".join(tokens[i:])
    given = " ".join(tokens[:i])
    if tokens[-1].rstrip(".").casefold() in ("jr", "sr", "ii", "iii", "iv"):
        return None
    return {"family": family, "given": given}


# --------------------------------------------------------------------------- ISBN

def _isbn_chars(s: Optional[str]) -> Optional[str]:
    """Strip an optional ISBN label and hyphen/space grouping; None if other characters remain."""
    if not isinstance(s, str) or not s.strip() or len(s) > 40:
        return None
    t = re.sub(r"^\s*isbn(?:-?1[03])?\s*[:=]?\s*", "", s.strip(), flags=re.I)
    t = re.sub(r"[\s\-‐-―]", "", t)
    return t.upper() if re.fullmatch(r"\d{9}[\dXx]|\d{13}", t) else None


def _isbn10_valid(d: str) -> bool:
    if not re.fullmatch(r"\d{9}[\dX]", d):
        return False
    total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(d))
    return total % 11 == 0


def _isbn13_valid(d: str) -> bool:
    if not re.fullmatch(r"\d{13}", d):
        return False
    total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(d[:12]))
    return (10 - total % 10) % 10 == int(d[12])


def isbn10_to_13(s: Optional[str]) -> Optional[str]:
    """Convert a checksum-valid ISBN-10 to its ISBN-13 (978 prefix); None if invalid."""
    d = _isbn_chars(s)
    if d is None or len(d) != 10 or not _isbn10_valid(d):
        return None
    core = "978" + d[:9]
    total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(core))
    return core + str((10 - total % 10) % 10)


def normalize_isbn(s: Optional[str]) -> Optional[str]:
    """Return a checksum-valid ISBN as hyphen-free ISBN-13, or None (never guesses or repairs)."""
    d = _isbn_chars(s)
    if d is None:
        return None
    if len(d) == 10:
        return isbn10_to_13(d)
    return d if d[:3] in ("978", "979") and _isbn13_valid(d) else None
