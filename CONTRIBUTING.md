# Contributing

Start with a small example that fails today. Name the expected behavior and the evidence for it. Include a regression test with invented records. Explain what data leaves the device, who receives it and how to cancel. A pull request should make the scope of any new permissions obvious.

Changes to acquisition or matching belong in [Paper Fetch](https://github.com/YehsukasThelomassus/paper-fetch). Add tests for ambiguous identifiers, editions, malformed responses, rights conflicts and provider limits. Keep network use opt-in. The public tools do not automate institution logins, bypass refusals or accept private data as fixtures.

Run `python -B -m unittest discover -s tests -v` from the checkout. Submit only material you can share under Apache-2.0. Preserve author credit and third-party notices.
