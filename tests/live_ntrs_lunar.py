"""Opt-in check for NTRS metadata and a separate unsigned archival PDF."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import Request, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ID = "19700000726"
CITATION = "https://ntrs.nasa.gov/citations/" + ID
LPI = "https://www.lpi.usra.edu/lunar/documents/NASA-SP-214.pdf"
CAP = 8_000_000


async def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from core import NoRedirect, UA

    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE",
        "SSL_CERT_DIR", "UNIVERSE_DATA_DIR",
    }}
    proc = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")],
                                 cwd=str(root), env=env)
    async with stdio_client(proc) as (r, w), ClientSession(r, w) as client:
        await client.initialize()

        async def call(tool, args):
            reply = await asyncio.wait_for(client.call_tool(tool, args), timeout=40)
            assert not reply.isError, tool
            return reply.structuredContent

        listed = await call("search_technical_reports", {"query": "NASA-SP-214", "limit": 5})
        found, = [row for row in listed["results"] if row["product_id"] == ID]
        assert found["distribution"] == "PUBLIC" and found["source_url"] == CITATION
        assert found["copyright"]["determinationType"] == "GOV_PUBLIC_USE_PERMITTED"
        detailed = await call("search_technical_reports", {"citation_id": ID})
        assert detailed["status"] == "success", detailed
        record, = detailed["results"]
        assert record["product_id"] == ID and record["title"] == found["title"]
        assert record["source_url"] == CITATION and record["record_id"] == found["record_id"]
        assert record["report_number"] == "NASA-SP-214" and record["pdf_catalogued"] is True
        assert record["copyright_status"] == "GOV_PUBLIC_USE_PERMITTED"
        assert record["published_at"].startswith("1969-01-01")
        assert "did not retrieve PDF bytes" in detailed["warnings"][0]
        saved = await call("get_data_product", {"record_id": record["record_id"]})
        assert saved["record"]["report_number"] == "NASA-SP-214"
        assert saved["record"]["archive_copy"] == record["archive_copy"]
        assert record["archive_copy"]["kind"] == "separate_archive_copy"
        assert record["archive_copy"]["pdf_url"] == LPI

    with build_opener(NoRedirect()).open(Request(LPI, headers={
            "User-Agent": UA, "Accept-Encoding": "identity"}), timeout=25) as response:
        assert response.status == 200 and response.geturl() == LPI
        assert response.headers.get_content_type() == "application/pdf"
        pdf = response.read(CAP + 1)
    assert len(pdf) <= CAP and pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "lpi-sp214.pdf"
        path.write_bytes(pdf)
        info = subprocess.check_output(["pdfinfo", str(path)], text=True, timeout=15)
        for page, anchor in ((1,"NASA SP-214"), (4,"PRELIMINARY EXAMINATION OF LUNAR SAMPLES"),
                             (150, "PASSIVE SEISMIC EXPERIMENT"), (191,"APPENDIX A")):
            text = subprocess.check_output(["pdftotext", "-f", str(page), "-l", str(page), str(path), "-"],
                                           text=True, timeout=15)
            assert anchor in text.upper(), page
    fields = dict(line.split(":", 1) for line in info.splitlines() if ":" in line)
    assert fields["Title"].strip() == "Apollo 11 Preliminary Science Report" and int(fields["Pages"]) == 193
    print(json.dumps({"status": "verified_metadata", "citation_id": ID, "source_url": CITATION,
                      "report_number": record["report_number"], "pdf_catalogued": True,
                      "ntrs_original_pdf_bytes_verified": False, "lpi_scan_verified": True,
                      "lpi_copy_url": LPI, "lpi_pages": int(fields["Pages"]),
                      "lpi_bytes": len(pdf), "lpi_sha256": hashlib.sha256(pdf).hexdigest()}))


if __name__ == "__main__":
    asyncio.run(main())
