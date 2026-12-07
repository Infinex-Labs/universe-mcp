"""Live anonymous JAXA CSW collection fixture over the MCP stdio transport."""
import asyncio
import json
import os
from pathlib import Path
import sys
from html import unescape
import re
from urllib.request import Request, build_opener

ID = "ADEOS_OCTS_L2_RTC_SST"
DOI = "10.57746/EO.01gs73ap5hwekq1tbqc58m3k41"
CITATION = "https://eolp.jaxa.jp/ADEOS_OCTS_L2_RTC_SST.html"
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from verify import NoRedirect

    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR"}}
    proc = StdioServerParameters(command=sys.executable, args=[str(root/"server.py")], cwd=str(root), env=env)
    async with stdio_client(proc) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            detail = await asyncio.wait_for(client.call_tool("search_jaxa_collections", {"query":"sst","limit":2}), timeout=30)
            data = detail.structuredContent
            assert not detail.isError and data["status"] == "success" and data["results"], data
            row, = [row for row in data["results"] if row["product_id"] == ID]
            assert row["doi"] == DOI and row["citation_url"] == CITATION
            cached = await client.call_tool("get_data_product", {"record_id": row["record_id"]})
            assert cached.structuredContent["record"]["product_id"] == ID
            assert cached.structuredContent["record"]["doi"] == DOI
            search = await client.call_tool("get_archive_access", {"source":"jaxa_gportal", "operation":"search"})
            assert search.structuredContent["status"] == "no_user_credential_required"
            download = await client.call_tool("get_archive_access", {"source":"jaxa_gportal", "operation":"download"})
            assert download.structuredContent["status"] == "provider_portal_required"
            print(json.dumps({"check":"jaxa_public_collection_metadata","status":"verified",
                              "sample_collection":ID,"source_url":row["source_url"],"doi":DOI,
                              "result_count":len(data["results"]),"reported_total":data["total_matches_reported"],
                              "download_access":download.structuredContent["status"],
                              "not_verified":["granules","assets","reuse permission"]}))

    with build_opener(NoRedirect()).open(Request(CITATION, headers={"Accept":"text/html"}), timeout=20) as response:
        assert response.status == 200 and response.headers.get_content_type() == "text/html"
        body = response.read(2000001)
    assert len(body) <= 2000000
    plain = " ".join(unescape(re.sub(r"<[^>]+>", " ", body.decode("utf-8"))).split()).casefold()
    for marker in (ID, DOI, "sea surface temperature", "1996-11-01", "1997-06-30", "700 m",
                   "registered", "to download files", "peaceful purposes", "prior notice"):
        assert marker.casefold() in plain, marker
    print("JAXA citation matches the public CSW record; product page documents registration and use conditions.")


if __name__ == "__main__":
    asyncio.run(main())
