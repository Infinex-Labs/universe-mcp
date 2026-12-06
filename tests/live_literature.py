"""Live stdio acceptance: identify a paper in Crossref and verify cited dataset DOI edges."""
import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

DOI = "10.1103/PhysRevLett.116.061102"


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR",
        "UNIVERSE_DATA_DIR", "UNIVERSE_UPSTREAM_CONTACT"
    }}
    proc = StdioServerParameters(command=sys.executable, args=[str(root/"server.py")], cwd=str(root), env=env)
    async with stdio_client(proc) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            publication = await asyncio.wait_for(client.call_tool("search_research_papers", {
                "provider": "crossref", "doi": DOI, "limit": 1
            }), timeout=35)
            pub = publication.structuredContent or {}
            assert pub.get("status") == "success", pub.get("status")
            paper = pub["results"][0]
            assert paper["doi"].casefold() == DOI.casefold(), paper["doi"]
            data = await asyncio.wait_for(client.call_tool("find_paper_datasets", {
                "paper_doi": paper["doi"], "limit": 5
            }), timeout=35)
            links = data.structuredContent or {}
            assert not data.isError and links.get("status") == "success", links.get("status")
            assert links["results"]
            for row in links["results"]:
                assert row["doi"].casefold() != paper["doi"].casefold()
                assert row["paper_doi"] == paper["doi"].casefold()
                assert row["relations"] and row["relation_direction"] == "dataset_to_paper"
                assert row["asset_access"] == "not_verified"
            print(json.dumps({"scenario": "literature_linkage", "status": "verified",
                              "paper_doi": paper["doi"], "paper_title": paper["title"],
                              "evidence": [{"dataset_doi": row["doi"], "declaration": row["relations"],
                                            "metadata_evidence": row["metadata_evidence"]}
                                           for row in links["results"]]},
                             ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
