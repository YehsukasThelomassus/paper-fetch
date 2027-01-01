"""Read one identifier at a time. No cookies, proxies, arbitrary URLs or redirects."""
import argparse
import http.client
import json
from pathlib import Path
import ssl
import sys
import re
from urllib.parse import quote, urlencode
from xml.etree import ElementTree

from . import core, __version__

EBI = "www.ebi.ac.uk"
CROSSREF = "api.crossref.org"
BASE = "/europepmc/webservices/rest/"


def request(host, path, *, xml=False):
    if host not in {CROSSREF, EBI}:
        raise ValueError("Unsupported service.")
    limit = 8_000_000 if xml else 2_000_000
    conn = http.client.HTTPSConnection(host, timeout=15, context=ssl.create_default_context())
    try:
        conn.request("GET", path, headers={"Accept": "application/xml" if xml else "application/json",
                     "Accept-Encoding": "identity", "User-Agent": "PaperFetch/"+__version__+" (+https://github.com/YehsukasThelomassus/paper-fetch)"})
        res = conn.getresponse()
        if res.status != 200:
            raise ValueError(f"{host} returned HTTP {res.status}. Stop and review access and rate limits.")
        mime = res.headers.get_content_type()
        if mime not in ({"application/xml", "text/xml", "application/jats+xml"} if xml else {"application/json"}):
            raise ValueError("Unexpected response type.")
        if res.headers.get("Content-Encoding","identity") != "identity":
            raise ValueError("Unexpected encoding.")
        blob = res.read(limit+1)
        if len(blob)>limit:
            raise ValueError("Response too large.")
        return blob if xml else json.loads(blob)
    finally:
        conn.close()


def lookup(raw, get=request):
    doi = core.doi(raw)
    return core.parse_crossref(doi, get(CROSSREF, "/works/"+quote(doi,safe="")))


def review(raw, get=request):
    doi = core.doi(raw)
    query = urlencode({"query":f'DOI:"{doi}"', "format":"json", "resultType":"core", "pageSize":"2"})
    return core.candidate(doi,get(EBI,BASE+"search?"+query))


def retrieve(record, directory, *, confirm, get=request):
    identifier = record["pmcid"]
    if not confirm(record):
        return None
    if not re.fullmatch(r"PMC[1-9]\d{0,11}", identifier):
        raise ValueError("Invalid repository identifier.")
    target = Path(directory).expanduser() / identifier
    if target.exists() or target.is_symlink():
        raise ValueError("Output already exists. Choose a different folder.")
    data = get(EBI, BASE+identifier+"/fullTextXML", xml=True)
    receipt = core.validate_article(record, data)
    target.mkdir(mode=0o700,parents=True,exist_ok=False)
    with (target/"receipt.json").open("x", encoding="utf-8") as dst:
        json.dump(receipt,dst,ensure_ascii=False,indent=2)
    with (target/"article.xml").open("xb") as dst:
        dst.write(data)
    return receipt


def main(args=None):
    cli = argparse.ArgumentParser(prog="paper-fetch",description="Review one publication or check a local list.")
    cli.add_argument("--version",action="version",version=__version__)
    sub=cli.add_subparsers(dest="action",required=True)
    sub.add_parser("plan",help="offline identifier checks").add_argument("ids",nargs="+")
    cmp=sub.add_parser("compare",help="compare two JSON records offline")
    cmp.add_argument("request",type=Path)
    cmp.add_argument("candidate",type=Path)
    for name in ("lookup","fetch"):
        cmd=sub.add_parser(name,help="Crossref citation" if name=="lookup" else "Europe PMC open JATS article")
        cmd.add_argument("doi")
        cmd.add_argument("--online",action="store_true",help="Send this DOI to the named service")
        if name=="lookup":
            cmd.add_argument("--format",choices=("json","bibtex","ris","csl"),default="json")
        else:
            cmd.add_argument("--out",required=True,type=Path,help="Your own private output directory")
    a=cli.parse_args(args)
    if a.action=="plan":
        result=core.plan(a.ids)
    elif a.action=="compare":
        result=core.compare(*(json.loads(p.read_text(encoding="utf-8-sig")) for p in (a.request,a.candidate)))
    elif not a.online:
        result={"identifier":core.doi(a.doi),"offline":True,"next":"Review the DOI and add --online to query "+(CROSSREF if a.action=="lookup" else EBI)}
    elif a.action=="lookup":
        result=lookup(a.doi)
        if a.format!="json":
            print(core.export([result],a.format))
            return
    else:
        def approve(item):
            print(json.dumps(item,indent=2,ensure_ascii=False))
            if not sys.stdin.isatty():
                return False
            print("Confirm the edition, your access terms and permission to save this article. Figures may have separate rights.")
            return input("Type the displayed PMC identifier to retrieve JATS XML, or press Enter to cancel. ").strip()==item["pmcid"]
        record=review(a.doi)
        result=retrieve(record,a.out,confirm=approve)
        if not result:
            print("Cancelled. No full text requested.")
            return
    print(json.dumps(result,ensure_ascii=False,indent=2))


def run():
    try:
        main()
    except (ValueError, KeyError, TypeError, RecursionError, IndexError, AttributeError,
            OSError, http.client.HTTPException, ElementTree.ParseError, EOFError) as exc:
        msg=str(exc) if type(exc) is ValueError else "Could not verify the input, response or output directory."
        raise SystemExit("Stopped. "+msg) from None


if __name__=="__main__":
    run()
