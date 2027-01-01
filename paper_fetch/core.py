"""Conservative identity and access checks. All functions are offline."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from xml.etree import ElementTree as ET

from . import bib_export, identifiers, manifestation
from .evidence import FieldAssertion, reconcile_field


def clean(value, size=500):
    if not isinstance(value, str):
        raise ValueError("Expected text.")
    value = " ".join(value.split())
    if not value or len(value) > size or any(unicodedata.category(c).startswith("C") for c in value):
        raise ValueError("Missing, oversized or non-printable field.")
    return value


def doi(value):
    """Subset suitable for transport. Do not send arbitrary resolver paths."""
    raw = clean(value, 260)
    if not raw.isascii() or "%" in raw or "?" in raw or "#" in raw:
        raise ValueError("Use a plain DOI without tracking parameters.")
    norm = identifiers.normalize_doi(raw)
    if not norm or not re.fullmatch(r"10\.[0-9]{4,9}/[a-z0-9._();:/+-]{1,220}", norm):
        raise ValueError("Unsupported DOI. Review the identifier manually.")
    if "//" in norm or re.search(r"(?:session|token|password|ticket|auth)[:;/]", norm):
        raise ValueError("Unclear identifier. No request made.")
    return norm


def identify(value):
    raw = clean(value, 260)
    arxiv = identifiers.parse_arxiv(raw)
    if arxiv:
        return {"arxiv": str(arxiv)}
    isbn = identifiers.normalize_isbn(raw)
    if isbn:
        return {"isbn": isbn}
    return {"doi": doi(raw)}


def plan(items):
    """Preserve order and all line numbers. Never merge by title or drop versions."""
    results = {}
    for number, item in enumerate(items, 1):
        try:
            identifier = identify(item)
            key = next(iter(identifier.items()))
            results.setdefault(key, {**identifier, "lines": []})["lines"].append(number)
        except ValueError:
            results[("review", number)] = {"review": "Check manually", "lines": [number]}
    return list(results.values())


def compare(request, candidate):
    """Return conflicts, missing evidence and field provenance for human review."""
    key = identify(request["id"])
    other = identify(candidate["id"])
    ok, conflicts, missing = manifestation.check(manifestation.constraints(request), candidate)
    fields = {}
    for name in ("title", "year"):
        assertions = [FieldAssertion(name, clean(str(row[name])), source, "local", lineage=row.get("lineage"))
                      for source, row in (("requested", request), ("candidate", candidate)) if row.get(name)]
        fields[name] = reconcile_field(assertions)
    if key != other:
        conflicts.append("identifier")
    for name, result in fields.items():
        if result["conflicts"]:
            conflicts.append(name)
        elif request.get(name) and not candidate.get(name):
            missing.append(name)
    return {"match": ok and key == other and not conflicts and not missing,
            "conflicts": conflicts, "unconfirmed": missing, "fields": fields}


def parse_crossref(wanted, payload):
    item = payload["message"]
    if str(item["DOI"]).lower() != doi(wanted):
        raise ValueError("Crossref returned a different identifier.")
    fields = {"doi": doi(wanted), "title": clean(item["title"][0], 1500),
              "work_type": {"journal-article": "article", "book-chapter": "chapter",
                            "book": "book", "posted-content": "preprint"}.get(item.get("type"), "misc")}
    year = (item.get("issued", {}).get("date-parts") or [[None]])[0][0]
    if re.fullmatch(r"\d{4}", str(year)):
        fields["year"] = str(year)
    if item.get("container-title"):
        fields["container"] = clean(item["container-title"][0])
    authors = []
    for person in item.get("author", [])[:200]:
        if person.get("family"):
            authors.append({k: clean(person[k]) for k in ("family", "given") if person.get(k)})
        elif person.get("name"):
            authors.append({"literal": clean(person["name"])})
    fields["authors"] = authors
    return fields


def export(records, fmt):
    return {"bibtex": bib_export.to_bibtex, "ris": bib_export.to_ris,
            "csl": bib_export.to_csl_json}[fmt](records)


LICENCES = {"cc by": "by", "cc by 4.0": "by", "cc-by": "by", "cc-by-4.0": "by",
            "cc0": "zero", "cc0 1.0": "zero", "cc0-1.0": "zero"}


def candidate(wanted, payload):
    """Only one exact, eligible record can be submitted for human confirmation."""
    rows = payload["resultList"]["result"]
    if payload["hitCount"] != 1 or len(rows) != 1:
        raise ValueError("No unique open record. Check the citation manually.")
    row = rows[0]
    if str(row.get("doi")).lower() != doi(wanted) or not re.fullmatch(r"PMC[1-9]\d{0,11}", str(row.get("pmcid"))):
        raise ValueError("DOI or repository identifier mismatch.")
    if any(row.get(k) != "Y" for k in ("isOpenAccess", "inEPMC")):
        raise ValueError("No confirmed open article in Europe PMC.")
    if row.get("isRetracted", "N") != "N" or re.search("retract", str(row.get("pubTypeList", "")), re.I):
        raise ValueError("Retraction signal. Review the publication manually.")
    licence = clean(row.get("license")).lower()
    if licence not in LICENCES:
        raise ValueError("Missing or unsupported licence. No full text requested.")
    return {"doi": doi(wanted), "pmcid": row["pmcid"], "title": clean(row["title"], 1500),
            "licence": licence, "source": "Europe PMC"}


def validate_article(record, data):
    """Inspect one bounded JATS article. No DTD resolution, processing or rendering."""
    if len(data) > 8_000_000 or b"\0" in data or re.search(br"<!ENTITY|<!DOCTYPE[^>]*\[", data, re.I):
        raise ValueError("Unexpected XML or declaration.")
    xml = data.decode("utf-8-sig")
    xml = re.sub(r"<!DOCTYPE\s+article\s+(?:PUBLIC|SYSTEM)\s+[^<>\[\]]+>", "", xml, count=1)
    if "<!DOCTYPE" in xml or "<?xml-stylesheet" in xml.lower():
        raise ValueError("Unsupported external declaration.")
    root = ET.fromstring(xml)
    meta = root.find("./front/article-meta")
    if root.tag != "article" or meta is None or root.find("./body") is None:
        raise ValueError("Expected a complete JATS article.")
    if "retract" in root.get("article-type", "").casefold():
        raise ValueError("Retraction signal in article.")
    ids = {clean(e.text).lower() for e in meta.findall("article-id") if e.get("pub-id-type") == "doi"}
    if ids != {record["doi"]}:
        raise ValueError("Article DOI mismatch.")
    for el in meta.findall("article-id"):
        if el.get("pub-id-type") in {"pmc", "pmcid"} and clean(el.text).upper().removeprefix("PMC") != record["pmcid"][3:]:
            raise ValueError("Article repository identifier mismatch.")
    licences = meta.findall("./permissions/license")
    links = {e.get("{http://www.w3.org/1999/xlink}href", "").strip() for e in licences}
    if len(links) != 1:
        raise ValueError("Missing or conflicting article licence links.")
    link = links.pop()
    allowed = "licenses/by/4.0" if LICENCES[record["licence"]] == "by" else "publicdomain/zero/1.0"
    if link.rstrip("/") not in {scheme + "://creativecommons.org/" + allowed for scheme in ("http", "https")}:
        raise ValueError("Article licence differs from the accepted scope.")
    return {**record, "licence_url": link, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "retrieved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "format": "JATS XML", "reading_verified": False}
