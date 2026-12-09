"""Opt-in arXiv exact-version metadata, CC BY landing page and native PDF check."""
import asyncio
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import Request, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ARXIV_ID = "2104.11816v1"
BASE_ID = "2104.11816"
DOI = "10.21105/joss.03022"
LANDING = "https://arxiv.org/abs/" + ARXIV_ID
PDF = "https://arxiv.org/pdf/" + ARXIV_ID
LICENSES = {"http://creativecommons.org/licenses/by/4.0/", "https://creativecommons.org/licenses/by/4.0/"}


class Landing(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta = {}
        self.licenses = []

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "meta" and fields.get("name") in ("citation_title", "citation_arxiv_id", "citation_pdf_url"):
            self.meta[fields["name"]] = fields.get("content")
        if tag == "a" and fields.get("title") == "Rights to this article":
            self.licenses.append(fields.get("href"))


async def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from core import NoRedirect, UA

    def fetch(url, cap):
        assert url in (LANDING, PDF)
        with build_opener(NoRedirect()).open(Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"}),
                                             timeout=25) as response:
            assert response.status == 200 and response.geturl() == url
            data = response.read(cap+1)
            assert len(data) <= cap
            return data

    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    proc = StdioServerParameters(command=sys.executable, args=[str(root/"server.py")], cwd=str(root), env=env)
    async with stdio_client(proc) as (r, w), ClientSession(r, w) as c:
        await c.initialize()
        reply = await asyncio.wait_for(c.call_tool("search_research_papers", {"arxiv_id": ARXIV_ID}), timeout=25)
        assert not reply.isError
        out = reply.structuredContent
        assert out["status"] == "success", out
        rec, = out["results"]
        assert rec["citation"]["arxiv_id"] == ARXIV_ID and rec["source_url"] == LANDING
        assert rec["rights"] == "check_version_landing_page"
    await asyncio.sleep(3.2)
    landing = Landing()
    landing.feed(fetch(LANDING, 160_000).decode("utf-8"))
    assert len(landing.licenses) == 1 and landing.licenses[0] in LICENSES
    assert landing.meta.get("citation_title") == rec["title"]
    assert landing.meta.get("citation_arxiv_id") == BASE_ID
    assert landing.meta.get("citation_pdf_url") in (PDF, "https://arxiv.org/pdf/" + BASE_ID)
    await asyncio.sleep(3.2)
    pdf = fetch(PDF, 12_000_000)
    assert pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"fixture.pdf"
        path.write_bytes(pdf)
        info = subprocess.check_output(["pdfinfo", str(path)], text=True, timeout=15)
        front = subprocess.check_output(["pdftotext", "-f", "1", "-l", "1", str(path), "-"], text=True, timeout=15)
    fields = dict(line.split(":", 1) for line in info.splitlines() if ":" in line)
    assert fields["Title"].strip() == rec["title"]
    assert int(fields["Pages"]) == 6 and ARXIV_ID in front
    assert "CC BY 4.0" in front and DOI in front and DOI == rec["doi"]
    print(json.dumps({"arxiv_id": ARXIV_ID, "license": "CC BY 4.0", "pdf_bytes": len(pdf),
                      "pdf_pages": int(fields["Pages"]), "sha256": hashlib.sha256(pdf).hexdigest(),
                      "confirmed_doi": DOI}))


if __name__ == "__main__":
    asyncio.run(main())
