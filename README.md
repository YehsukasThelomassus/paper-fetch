# Paper Fetch

**Find the right edition before you start reading.** Paper Fetch checks identifiers, compares conflicting records and retrieves individually approved open articles. Use it alone or inside [Null Search](https://github.com/YehsukasThelomassus/null-search).

[Guide](https://yehsukasthelomassus.github.io/paper-fetch/) · [Contribute](CONTRIBUTING.md) · [Security](SECURITY.md) · [Apache-2.0](LICENSE)

## Try it offline

Use Python 3.11 or newer. From this checkout, run the following command. No packages, accounts or network access are needed.

```sh
python -m paper_fetch plan 10.1234/fixture https://doi.org/10.1234/fixture arXiv:2001.00001v2
```

The example is synthetic. The first two entries collapse into one lead with both line numbers. Explicit arXiv versions remain separate. ISBN checksums are verified. Ambiguity stays in the review queue.

For edition comparison, create two JSON files with an `id` and any known `title`, `year`, `version`, `edition`, `translator`, `language` or `pages`. Run `python -m paper_fetch compare wanted.json candidate.json`. A missing field and a contradiction deserve different follow-up. Source comparison counts independent data lineages and preserves conflicts.

## Look up one publication

Replace DOI below with a public identifier, after checking the relevant access conditions.

```sh
python -m paper_fetch lookup DOI
python -m paper_fetch lookup DOI --online --format bibtex
python -m paper_fetch fetch DOI --out ../reading --online
```

1. The first command shows the normalized request offline. Review any stripped punctuation or ambiguous suffix. The transport deliberately accepts a conservative DOI subset.
2. With `--online`, lookup sends that DOI to [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/). Choose JSON, BibTeX, RIS or CSL JSON with `json`, `bibtex`, `ris` or `csl`. Always check the citation against the work.
3. Fetch queries [Europe PMC](https://europepmc.org/RestfulWebService) for one exact record. This collection is strongest in life sciences. The review requires open access, a matching DOI, a repository identifier and an eligible licence. Confirm the edition and permission by typing the displayed PMC identifier. Only then is a second request made. Checked JATS XML and a receipt are saved to a new folder. There is no PDF scraper.

### What gets held back

A missing or inconsistent identifier, ambiguous record, unrecognized licence, restrictive licence, rate limit, redirect, access challenge or unexpected content type stops the operation. Article XML must carry a matching DOI and an explicit CC BY 4.0 or CC0 1.0 link consistent with the metadata. These checks cannot decide your rights, authenticate an edition or clear every illustration. Institutional licences and applicable terms still govern. No access to library logins, browser profiles, cookies or credentials. No automatic retries or provider hopping. Never use redirected output to overwrite a file you need.

Online services see the requested identifier and normal connection information. Keep receipts and documents outside this repository. A successful retrieval records acquisition only. Reading, analysis, model use, sharing and publication require separate human decisions.

## Help improve the algorithm

The most useful contribution is a difficult **invented pair** of records. Show where a plausible match should be held for review. Suggested areas include translations, corrections, preprint revisions, duplicate evidence from the same upstream record, better coverage outside life sciences, and provider-specific tests.

- [Identifiers](paper_fetch/identifiers.py) and [edition constraints](paper_fetch/manifestation.py)
- [Evidence reconciliation](paper_fetch/evidence.py) and [citation export](paper_fetch/bib_export.py)
- [Access decisions](paper_fetch/core.py), [transport](paper_fetch/__main__.py) and [offline tests](tests/test_fetch.py)

This repository is the source of truth for the public retrieval engine. Null Search includes a reviewed snapshot and runs its tests. The public edition is independent of private research configurations and unrelated similarly named tools. It has no published PyPI dependency under the generic name.

Copyright 2026–2027 YehsukasThelomassus and contributors. Retain the licence, applicable notices and attribution. Identify changes when redistributing modified files.
