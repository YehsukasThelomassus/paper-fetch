"""Export library records to BibTeX, RIS and CSL-JSON; preview duplicates. Pure functions, no I/O.

Record keys: title, authors [{family, given, literal}], year, doi, isbn, arxiv, container,
editors, translator, edition, volume, issue, pages, publisher, url, work_type, collections,
item_key. Bibliographic text is untrusted: control characters are collapsed and output is escaped
for the target format.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Sequence

from . import identifiers

_BIB_TYPES = {"article": "article", "book": "book", "chapter": "incollection",
              "preprint": "misc", "thesis": "thesis"}
_RIS_TYPES = {"article": "JOUR", "book": "BOOK", "chapter": "CHAP", "preprint": "UNPB", "thesis": "THES"}
_CSL_TYPES = {"article": "article-journal", "book": "book", "chapter": "chapter",
              "preprint": "article", "thesis": "thesis"}


def _clean(v: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", str(v))).strip() if v is not None else ""


def stable_item_key(work_id: str) -> str:
    """Deterministic 8-character key (A-Z, 2-7) derived from a work id."""
    if not isinstance(work_id, str) or not work_id.strip():
        raise ValueError("work_id must be a non-empty string")
    norm = unicodedata.normalize("NFC", work_id.strip())
    return base64.b32encode(hashlib.sha256(norm.encode("utf-8")).digest()).decode("ascii")[:8]


def _key(rec: Dict[str, Any]) -> str:
    return _clean(rec.get("item_key")) or stable_item_key(
        rec.get("doi") or rec.get("arxiv") or rec.get("isbn") or _clean(rec.get("title")) or "untitled")


def _names(people: Optional[Sequence[Any]]) -> List[Dict[str, str]]:
    out = []
    for p in people or []:
        if isinstance(p, str):
            p = {"literal": p}
        d = {k: _clean(p.get(k)) for k in ("family", "given", "literal") if p.get(k)}
        if d:
            out.append(d)
    return out


# ------------------------------------------------------------------ BibTeX

_TEX = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%", "$": r"\$",
        "#": r"\#", "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def escape_latex(text: str) -> str:
    return "".join(_TEX.get(c, c) for c in _clean(text))


def _bib_url(text: str) -> str:
    return "".join({"{": "%7B", "}": "%7D", "\\": "%5C", " ": "%20"}.get(c, c) for c in _clean(text))


def _bib_names(people) -> str:
    parts = []
    for n in _names(people):
        if "literal" in n and not n.get("family"):
            parts.append("{" + escape_latex(n["literal"]) + "}")
        else:
            fam, giv = escape_latex(n.get("family", "")), escape_latex(n.get("given", ""))
            parts.append(f"{fam}, {giv}" if giv else fam)
    return " and ".join(parts)


def to_bibtex(records: Iterable[Dict[str, Any]]) -> str:
    out = []
    for r in records:
        wt = r.get("work_type") or "article"
        etype = _BIB_TYPES.get(wt, "misc")
        f: List[tuple] = []
        f.append(("title", escape_latex(r.get("title", ""))))
        if r.get("authors"):
            f.append(("author", _bib_names(r["authors"])))
        if r.get("editors"):
            f.append(("editor", _bib_names(r["editors"])))
        if r.get("translator"):
            f.append(("translator", _bib_names([r["translator"]])))
        if r.get("year"):
            f.append(("year", escape_latex(r["year"])))
        if r.get("container"):
            f.append(("booktitle" if etype == "incollection" else "journal", escape_latex(r["container"])))
        for src, dst in (("volume", "volume"), ("issue", "number"), ("edition", "edition"),
                         ("publisher", "publisher")):
            if r.get(src):
                f.append((dst, escape_latex(r[src])))
        if r.get("pages"):
            f.append(("pages", escape_latex(re.sub(r"\s*[-‐-―]+\s*", "--", _clean(r["pages"])))))
        if r.get("doi"):
            f.append(("doi", _bib_url(r["doi"])))
        if r.get("isbn"):
            f.append(("isbn", _bib_url(r["isbn"])))
        if r.get("arxiv"):
            f += [("eprint", _bib_url(r["arxiv"])), ("archiveprefix", "arXiv")]
        if r.get("url"):
            f.append(("url", _bib_url(r["url"])))
        body = ",\n".join(f"  {k} = {{{v}}}" for k, v in f if v)
        out.append(f"@{etype}{{{re.sub(r'[^A-Za-z0-9_:.-]', '', _key(r))},\n{body}\n}}\n")
    return "\n".join(out)


# ------------------------------------------------------------------ RIS

def to_ris(records: Iterable[Dict[str, Any]]) -> str:
    lines: List[str] = []

    def add(tag, val):
        v = _clean(val)
        if v:
            lines.append(f"{tag}  - {v}")

    def person(n):
        return n["literal"] if "literal" in n and not n.get("family") else (
            f"{n.get('family', '')}, {n['given']}" if n.get("given") else n.get("family", ""))

    for r in records:
        wt = r.get("work_type") or "article"
        add("TY", _RIS_TYPES.get(wt, "GEN"))
        add("ID", _key(r))
        add("TI", r.get("title"))
        for n in _names(r.get("authors")):
            add("AU", person(n))
        for n in _names(r.get("editors")):
            add("ED", person(n))
        for n in _names([r["translator"]] if r.get("translator") else []):
            add("TA", person(n))
        add("PY", r.get("year"))
        add("DO", r.get("doi"))
        add("SN", r.get("isbn"))
        add("JO" if wt == "article" else "T2", r.get("container"))
        add("VL", r.get("volume"))
        add("IS", r.get("issue"))
        if r.get("pages"):
            m = re.fullmatch(r"\s*(\S+?)\s*[-‐-―]+\s*(\S+)\s*", _clean(r["pages"]))
            if m:
                add("SP", m.group(1))
                add("EP", m.group(2))
            else:
                add("SP", r["pages"])
        add("PB", r.get("publisher"))
        add("ET", r.get("edition"))
        add("UR", r.get("url"))
        if r.get("arxiv"):
            add("N1", "arXiv:" + _clean(r["arxiv"]))
        lines.append("ER  - ")
        lines.append("")
    return "\r\n".join(lines)


# ------------------------------------------------------------------ CSL-JSON

def to_csl_json(records: Iterable[Dict[str, Any]]) -> str:
    items = []
    for r in records:
        d: Dict[str, Any] = {"id": _key(r), "type": _CSL_TYPES.get(r.get("work_type") or "article", "document"),
                             "title": _clean(r.get("title"))}
        if r.get("authors"):
            d["author"] = _names(r["authors"])
        if r.get("editors"):
            d["editor"] = _names(r["editors"])
        if r.get("translator"):
            d["translator"] = _names([r["translator"]])
        if r.get("year"):
            try:
                d["issued"] = {"date-parts": [[int(r["year"])]]}
            except (TypeError, ValueError):
                d["issued"] = {"literal": _clean(r["year"])}
        for src, dst in (("doi", "DOI"), ("isbn", "ISBN"), ("url", "URL"), ("container", "container-title"),
                         ("edition", "edition"), ("volume", "volume"), ("issue", "issue"), ("pages", "page"),
                         ("publisher", "publisher")):
            if r.get(src):
                d[dst] = _clean(r[src])
        if r.get("arxiv"):
            d["archive"] = "arXiv"
            d["archive_location"] = _clean(r["arxiv"])
        items.append(d)
    return json.dumps(items, ensure_ascii=False, indent=2) + "\n"


# ------------------------------------------------------------------ duplicates

def _doi(v) -> Optional[str]:
    t = _clean(v).lower()
    t = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", t).rstrip(".,;)")
    return t if re.fullmatch(r"10\.\d{4,9}/\S+", t) else None


def _arxiv(v) -> Optional[tuple]:
    t = re.sub(r"^(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:\s*)", "", _clean(v), flags=re.I)
    t = re.sub(r"\.pdf$", "", t)
    m = re.fullmatch(r"(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Za-z]{2})?/\d{7})(?:v(\d+))?", t)
    return (m.group(1).lower(), m.group(2)) if m else None


def _title_key(r) -> Optional[str]:
    t = unicodedata.normalize("NFKD", _clean(r.get("title")))
    t = re.sub(r"[^a-z0-9]+", "", "".join(c for c in t if not unicodedata.combining(c)).casefold())
    first = (_names(r.get("authors")) or [{}])[0]
    sur = first.get("family") or first.get("literal") or ""
    sur = re.sub(r"[^a-z0-9]+", "", "".join(c for c in unicodedata.normalize("NFKD", sur)
                                           if not unicodedata.combining(c)).casefold())
    year = _clean(r.get("year"))
    return f"{t}|{year}|{sur}" if t and year and sur else None


def duplicate_preview(existing: Sequence[Dict[str, Any]], incoming: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Groups of records sharing an identifier or title+year+first surname. Preview only; never merges.

    Each group: {reason, key, members:[{source, index, item_key}]}; only groups containing at least one
    incoming record are returned. reason is doi | isbn | arxiv_same_version | arxiv_other_version |
    title_year_surname.
    """
    allrec = [("existing", i, r) for i, r in enumerate(existing)] + [("incoming", i, r) for i, r in enumerate(incoming)]
    buckets: Dict[tuple, List[tuple]] = {}
    for src, i, r in allrec:
        d = _doi(r.get("doi"))
        if d:
            buckets.setdefault(("doi", d), []).append((src, i, r))
        isbn = identifiers.normalize_isbn(r.get("isbn")) if r.get("isbn") else None
        if isbn:
            buckets.setdefault(("isbn", isbn), []).append((src, i, r))
        a = _arxiv(r.get("arxiv"))
        if a:
            buckets.setdefault(("arxiv_base", a[0]), []).append((src, i, r))
        tk = _title_key(r)
        if tk:
            buckets.setdefault(("title_year_surname", tk), []).append((src, i, r))
    groups = []
    for (reason, key), members in buckets.items():
        if len(members) < 2 or not any(m[0] == "incoming" for m in members):
            continue
        if reason == "arxiv_base":
            versions = {(_arxiv(m[2].get("arxiv")) or (None, None))[1] for m in members}
            reason = "arxiv_same_version" if len(versions) == 1 else "arxiv_other_version"
        groups.append({"reason": reason, "key": key,
                       "members": [{"source": s, "index": i, "item_key": r.get("item_key")} for s, i, r in members]})
    return sorted(groups, key=lambda g: (g["reason"], g["key"]))
