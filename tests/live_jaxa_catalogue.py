"""Live anonymous JAXA CSW collection fixture over the MCP stdio transport."""
import asyncio
import json
import os
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR"}}
    proc = StdioServerParameters(command=sys.executable, args=[str(root/"server.py")], cwd=str(root), env=env)
    async with stdio_client(proc) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            detail = await asyncio.wait_for(client.call_tool("search_jaxa_collections", {"query":"sst","limit":2}), timeout=30)
            data = detail.structuredContent
            assert not detail.isError and data["status"] == "success" and data["results"], data
            row = data["results"][0]
            cached = await client.call_tool("get_data_product", {"record_id": row["record_id"]})
            assert cached.structuredContent["record"]["product_id"] == row["product_id"]
            download = await client.call_tool("get_archive_access", {"source":"jaxa_gportal", "operation":"download"})
            assert download.structuredContent["status"] == "provider_portal_required"
            print(json.dumps({"check":"jaxa_public_collection_metadata","status":"verified",
                              "sample_collection":row["product_id"],"source_url":row["source_url"],
                              "result_count":len(data["results"]),"reported_total":data["total_matches_reported"],
                              "download_access":download.structuredContent["status"],
                              "not_verified":["granules","assets","reuse permission"]}))


if __name__ == "__main__":
    asyncio.run(main())
