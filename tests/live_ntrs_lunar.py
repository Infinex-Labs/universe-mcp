"""Opt-in check for the public NASA-SP-214 NTRS catalogue record, not PDF access."""
import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ID = "19700000726"
CITATION = "https://ntrs.nasa.gov/citations/" + ID


async def main():
    root = Path(__file__).resolve().parents[1]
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
    print(json.dumps({"status": "verified_metadata", "citation_id": ID, "source_url": CITATION,
                      "report_number": record["report_number"], "pdf_catalogued": True,
                      "pdf_bytes_verified": False}))


if __name__ == "__main__":
    asyncio.run(main())
