"""Bibliographic evidence, relationships and provenance.

Principles
  * An assertion is a claim by ONE source record about ONE field, with its provenance:
    source record, route, upstream lineage (when known), retrieval time, source version.
  * Relations are directional and typed. Only EXACT and IDENTICAL_TO fulfil a request.
    A version, translation, edition, chapter/container, correction or supplement can be
    related without fulfilling the requested item.
  * Independence is counted by upstream lineage. Assertions whose lineage is unknown
    contribute no extra independent vote: they can supply one vote only when no known
    lineage supports the value, and never add to known lineages.
  * Duplicate locations are merged for transport (one attempt per canonical URL) while every
    supporting and conflicting assertion is retained.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, replace
from enum import Enum
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

EVIDENCE_SCHEMA_VERSION = 1


class Relation(str, Enum):
    """Relation of a record/location to the REQUESTED item, from the requested item's view."""
    EXACT = "exact"                    # the record is the requested identifier (identifier echoed)
    IDENTICAL_TO = "identical_to"      # another identifier of the same manifestation (DataCite IsIdenticalTo)
    VERSION_OF = "version_of"          # a different version of the same work (IsVersionOf/HasVersion)
    PREPRINT = "preprint"              # an earlier (submitted/accepted) version of the requested VoR
    TRANSLATION = "translation"        # a different language expression
    EDITION = "edition"                # a different edition of the same work
    PART = "part"                      # the record is a part (chapter) of the requested container
    CONTAINER = "container"            # the record is the container (book) of the requested part
    CORRECTION = "correction"          # erratum/corrigendum/retraction notice for the requested item
    SUPPLEMENT = "supplement"          # supplementary material
    RELATED = "related"                # any other relation (IsReferencedBy, IsCitedBy, ...)
    CONFLICT = "conflict"              # the record asserts a DIFFERENT identity

    @property
    def fulfils(self) -> bool:
        return self in FULFILLING


FULFILLING = frozenset({Relation.EXACT, Relation.IDENTICAL_TO})

# DataCite relationType (lower-cased) -> relation of the related identifier to the record holding it.
DATACITE_RELATIONS: Mapping[str, Relation] = {
    "isidenticalto": Relation.IDENTICAL_TO,
    "isversionof": Relation.VERSION_OF, "hasversion": Relation.VERSION_OF,
    "ispreviousversionof": Relation.VERSION_OF, "isnewversionof": Relation.VERSION_OF,
    "ispartof": Relation.CONTAINER, "haspart": Relation.PART,
    "istranslationof": Relation.TRANSLATION, "hastranslation": Relation.TRANSLATION,
    "isvariantformof": Relation.VERSION_OF, "isoriginalformof": Relation.VERSION_OF,
    "issupplementto": Relation.SUPPLEMENT, "issupplementedby": Relation.SUPPLEMENT,
    "iscorrectedby": Relation.CORRECTION, "corrects": Relation.CORRECTION,
    "ispublishedin": Relation.CONTAINER,
}

# Crossref "relation" keys -> relation of the related object.
CROSSREF_RELATIONS: Mapping[str, Relation] = {
    "is-identical-to": Relation.IDENTICAL_TO,
    "has-preprint": Relation.PREPRINT, "is-preprint-of": Relation.VERSION_OF,
    "is-version-of": Relation.VERSION_OF, "has-version": Relation.VERSION_OF,
    "has-translation": Relation.TRANSLATION, "is-translation-of": Relation.TRANSLATION,
    "is-part-of": Relation.CONTAINER, "has-part": Relation.PART,
    "is-supplement-to": Relation.SUPPLEMENT, "is-supplemented-by": Relation.SUPPLEMENT,
    "is-correction-of": Relation.CORRECTION, "has-correction": Relation.CORRECTION,
    "has-manifestation": Relation.IDENTICAL_TO, "is-manifestation-of": Relation.IDENTICAL_TO,
}

# Upstream data lineages. Unpaywall and OpenAlex OA *locations* derive from one dataset
# (OurResearch OA data), so they give ONE evidential contribution. Other OpenAlex bibliographic
# fields can come from other upstreams and are labelled separately.
LINEAGE_OA_LOCATIONS = "ourresearch-oa"
LINEAGE_CROSSREF = "crossref-registry"
LINEAGE_DATACITE = "datacite-registry"
LINEAGE_ARXIV = "arxiv-registry"
LINEAGE_ZENODO = "zenodo-record"
LINEAGE_OPENALEX_BIB = "openalex-bibliographic"
LINEAGE_LOCAL = "local-verified"
LINEAGE_USER = "user-confirmed"


class ConflictStatus(str, Enum):
    NONE = "none"
    CONFLICTING = "conflicting"        # another authoritative assertion disagrees; both stay visible
    SUPERSEDED = "superseded"          # replaced by a later version of the same source record


@dataclass(frozen=True)
class FieldAssertion:
    field: str                          # title | authors | year | doi | isbn | arxiv | version | licence | ...
    value: Any
    source: str                         # provider name (crossref, datacite, unpaywall, ...)
    record: str                         # source record id (e.g. the DOI/URL queried; redacted)
    route_id: Optional[str] = None      # route contract that fetched it
    lineage: Optional[str] = None       # upstream dataset; None = unknown
    retrieved_at: Optional[str] = None  # ISO time
    source_version: Optional[str] = None
    relation: Relation = Relation.EXACT
    direction: str = "record->requested"
    scope: str = "record"               # record | location | file  (e.g. licence scope)
    note: str = ""
    conflict: ConflictStatus = ConflictStatus.NONE

    def to_json(self) -> Dict[str, Any]:
        d = asdict(self)
        d["relation"] = self.relation.value
        d["conflict"] = self.conflict.value
        return d

    @staticmethod
    def from_json(d: Mapping[str, Any]) -> "FieldAssertion":
        return FieldAssertion(**{**d, "relation": Relation(d.get("relation", "exact")),
                                 "conflict": ConflictStatus(d.get("conflict", "none"))})


def _norm_value(v: Any) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str).casefold()


def independent_votes(assertions: Iterable[FieldAssertion]) -> int:
    """Number of independent lineages supporting the assertions (all assumed to share a value).
    Unknown lineage never adds to known lineages; alone it supplies at most one vote."""
    assertions = list(assertions)
    known = {a.lineage for a in assertions if a.lineage}
    if known:
        return len(known)
    return 1 if any(True for a in assertions) else 0


def reconcile_field(assertions: Sequence[FieldAssertion]) -> Dict[str, Any]:
    """Group assertions about one field by value. Returns the best-supported value, its votes,
    and every conflicting value (kept visible; nothing is silently discarded)."""
    by_value: Dict[str, List[FieldAssertion]] = {}
    for a in assertions:
        if a.conflict is ConflictStatus.SUPERSEDED:
            continue
        by_value.setdefault(_norm_value(a.value), []).append(a)
    ranked = sorted(by_value.values(), key=lambda g: (-independent_votes(g), _norm_value(g[0].value)))
    if not ranked:
        return {"value": None, "votes": 0, "conflicts": [], "status": "absent"}
    best = ranked[0]
    conflicts = [{"value": g[0].value, "votes": independent_votes(g),
                  "sources": sorted({a.source for a in g})} for g in ranked[1:]]
    tie = len(ranked) > 1 and independent_votes(ranked[1]) == independent_votes(best)
    return {"value": best[0].value, "votes": independent_votes(best),
            "sources": sorted({a.source for a in best}), "conflicts": conflicts,
            "status": "conflicting" if tie else ("contested" if conflicts else "agreed")}


@dataclass
class LocationEvidence:
    """A candidate file location with every assertion that supports or contradicts it."""
    url: str
    canonical: str
    relation: Relation = Relation.EXACT
    version: Optional[str] = None       # publishedVersion | acceptedVersion | submittedVersion | None
    licence: Optional[str] = None
    licence_scope: str = "location"     # location | record | unknown
    file_identity: Dict[str, Any] = field(default_factory=dict)   # name, size, checksum, file_id
    host_type: Optional[str] = None     # repository | publisher | None
    identity_route: Optional[str] = None  # exact_identifier for version-pinned exact routes
    identity: Optional[str] = None
    assertions: List[FieldAssertion] = field(default_factory=list)
    conflicts: List[str] = field(default_factory=list)

    @property
    def sources(self) -> List[str]:
        return sorted({a.source for a in self.assertions})

    @property
    def lineages(self) -> int:
        return independent_votes(self.assertions)

    def as_candidate(self) -> Dict[str, Any]:
        """Candidate record for a downstream adapter (url/source/version/license/host_type)."""
        primary = self.assertions[0].source if self.assertions else "unknown"
        out = {"url": self.url, "source": primary, "version": self.version, "license": self.licence,
               "host_type": self.host_type, "relation": self.relation.value,
               "licence_scope": self.licence_scope, "evidence_sources": self.sources,
               "independent_lineages": self.lineages, "evidence_conflicts": list(self.conflicts),
               "file_identity": dict(self.file_identity)}
        if self.identity_route:
            out["identity_route"] = self.identity_route
            out["identity"] = self.identity
        return out


def merge_locations(locations: Iterable[LocationEvidence],
                    canonical=lambda u: u) -> List[LocationEvidence]:
    """Deduplicate by canonical URL for transport while retaining every assertion.
    Disagreements (version, licence, relation, file identity) are recorded as conflicts and
    resolved conservatively: a non-fulfilling relation wins over a fulfilling one, an unknown or
    disputed licence becomes None, a disputed version becomes None."""
    merged: Dict[str, LocationEvidence] = {}
    order: List[str] = []
    for loc in locations:
        key = canonical(loc.url)
        if key not in merged:
            merged[key] = replace(loc, canonical=key, assertions=list(loc.assertions),
                                  conflicts=list(loc.conflicts), file_identity=dict(loc.file_identity))
            order.append(key)
            continue
        cur = merged[key]
        cur.assertions.extend(loc.assertions)
        if loc.version != cur.version:
            if cur.version is not None or loc.version is not None:
                cur.conflicts.append(f"version: {cur.version!r} vs {loc.version!r}")
            cur.version = None
        if (loc.licence or None) != (cur.licence or None):
            cur.conflicts.append(f"licence: {cur.licence!r} vs {loc.licence!r}")
            cur.licence = None
            cur.licence_scope = "unknown"
        if loc.relation != cur.relation:
            cur.conflicts.append(f"relation: {cur.relation.value} vs {loc.relation.value}")
            if not loc.relation.fulfils:
                cur.relation = loc.relation
        for k, v in loc.file_identity.items():
            if k in cur.file_identity and cur.file_identity[k] != v:
                cur.conflicts.append(f"file {k}: {cur.file_identity[k]!r} vs {v!r}")
            cur.file_identity.setdefault(k, v)
        if loc.identity_route and not cur.identity_route:
            cur.identity_route, cur.identity = loc.identity_route, loc.identity
        cur.host_type = cur.host_type or loc.host_type
    return [merged[k] for k in order]


# ----------------------------------------------------------------------------- requested item

@dataclass(frozen=True)
class RequestedItem:
    """What the user asked for, at the level of detail they specified. None = unspecified."""
    work_type: Optional[str] = None     # article | book | chapter | preprint | thesis | other
    title: Optional[str] = None
    surnames: Tuple[str, ...] = ()
    year: Optional[int] = None
    doi: Optional[str] = None
    arxiv: Optional[str] = None         # versioned when a version was requested
    isbn: Optional[str] = None
    container: Optional[str] = None
    editors: Tuple[str, ...] = ()
    translator: Optional[str] = None
    edition: Optional[str] = None
    language: Optional[str] = None
    version: Optional[str] = None       # requested version label, if any
    pages: Optional[str] = None
    volume: Optional[str] = None

    def to_json(self) -> Dict[str, Any]:
        return {k: (list(v) if isinstance(v, tuple) else v) for k, v in asdict(self).items()
                if v not in (None, (), "")}
