# Exact arXiv version verification

`search_research_papers(arxiv_id="2104.11816v1")` looks up a single exact
arXiv Atom record. The ordinary topic search remains available. An
unversioned ID resolves to the version arXiv currently returns; use a
version suffix when citing or reproducing a result. The tool links to the
versioned landing page, not to a PDF proxy, and reports the DOI given by
arXiv. That can be a related publication DOI, not the arXiv-issued DOI.

The opt-in `python tests/live_arxiv_version.py` test requires network
access and Poppler's `pdfinfo` and `pdftotext`. It checks the original
public PDF for Fabbian and Peloton's **s4cmb** paper, arXiv:2104.11816v1:
the file is a complete six-page PDF, and its title, version and named
journal DOI agree with the exact Atom record. The version's
[arXiv landing page](https://arxiv.org/abs/2104.11816v1) and the
[JOSS publication](https://joss.theoj.org/papers/10.21105/joss.03022)
identify the paper as [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The test records a hash and deletes its temporary file; no PDF,
figures or full text are included in this project.

Respect the [arXiv API terms](https://info.arxiv.org/help/api/tou.html):
one connection and at least three seconds between requests. Rights need
checking for each exact version; accessible metadata does not imply
permission to reuse the full text or any underlying dataset or software.
