import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from paper_fetch import core, identifiers, bib_export
from paper_fetch.__main__ import main, review, retrieve
from paper_fetch.evidence import FieldAssertion, independent_votes

D="10.1234/fixture"
ROW=dict(doi=D, title="Invented work", isOpenAccess="Y", inEPMC="Y",
         pmcid="PMC1234", license="cc by")
XML=b'''<article xmlns:xlink="http://www.w3.org/1999/xlink"><front><article-meta>
<article-id pub-id-type="doi">10.1234/fixture</article-id>
<article-id pub-id-type="pmc">1234</article-id>
<permissions><license xlink:href="https://creativecommons.org/licenses/by/4.0/"/></permissions>
</article-meta></front><body><p>Synthetic text</p></body></article>'''


def payload(**changes):
    return {"hitCount":1, "resultList":{"result":[{**ROW,**changes}]}}


class PublicTests(unittest.TestCase):
    def test_normalization(self):
        rows=core.plan([D,"https://doi.org/"+D.upper(), "arXiv:2001.00001v2","arXiv:2001.00001v3"])
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[0]["lines"],[1,2])
        self.assertEqual(identifiers.normalize_isbn("0-306-40615-2"),"9780306406157")
        self.assertIsNone(identifiers.normalize_isbn("0-306-40615-3"))

    def test_transport_subset(self):
        for v in ("https://other.invalid/"+D,D+"?x=3",D+"#abc",D+"/../record",D+"%2f",D+"//",D+" token",D+"/token:private"):
            with self.subTest(v=v), self.assertRaises(ValueError):
                core.doi(v)

    def test_edition_conflict(self):
        record={"id":D,"title":"Invented work","version":"published","year":2024}
        self.assertTrue(core.compare(record,record)["match"])
        for change in ({"version":"preprint"},{"year":2023},{"id":D+"2"},{"version":None}):
            self.assertFalse(core.compare(record,{**record,**change})["match"])

    def test_lineages(self):
        self.assertEqual(independent_votes(FieldAssertion("title","X",str(i),"example",lineage="A") for i in range(3)),1)

    def test_exports(self):
        item=core.parse_crossref(D,{"message":{"DOI":D,"title":["A & B"],"type":"journal-article","issued":{"date-parts":[[2024]]}}})
        for fmt in ("bibtex","ris","csl"):
            self.assertIn(D,core.export([item],fmt))
        self.assertIn(r"A \& B",core.export([item],"bibtex"))
        self.assertTrue(bib_export.duplicate_preview([item],[item]))

    def test_review_only_one(self):
        record=review(D,lambda host,path:payload())
        self.assertEqual(record["doi"],D)
        for change in ({"pmcid":"../bad"},{"license":"cc by-nc"},{"doi":D+"2"},{"isOpenAccess":"N"},{"inEPMC":"N"},{"isRetracted":"Y"}):
            with self.assertRaises(ValueError):
                core.candidate(D,payload(**change))
        with self.assertRaises(ValueError):
            core.candidate(D,{**payload(),"hitCount":2})

    def test_validate(self):
        record=core.candidate(D,payload())
        for data in (XML.replace(b"fixture",b"other"),XML.replace(b"/by/",b"/by-nc/"),XML.replace(b"1234",b"9999"),b"<!ENTITY example>"+XML,b"<html/>"):
            with self.assertRaises(ValueError):
                core.validate_article(record,data)
        self.assertFalse(core.validate_article(record,XML)["reading_verified"])

    def test_cancel_and_save_once(self):
        record=core.candidate(D,payload())
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(retrieve(record,d,confirm=lambda r:False,get=lambda *a,**k:self.fail()))
            self.assertFalse(list(Path(d).iterdir()))
            saved=retrieve(record,d,confirm=lambda r:True,get=lambda *a,**k:XML)
            self.assertEqual((Path(d)/record["pmcid"]/"article.xml").read_bytes(),XML)
            self.assertEqual(saved["bytes"],len(XML))
            with self.assertRaises(ValueError):
                retrieve(record,d,confirm=lambda r:True,get=lambda *a,**k:self.fail())

    def test_default_offline(self):
        with patch("http.client.HTTPSConnection",side_effect=AssertionError),patch("builtins.print"):
            main(["lookup",D])
            main(["fetch",D,"--out","unused"])
