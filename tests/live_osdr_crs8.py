"""Opt-in stdio test of historical CRS-8 calendar metadata only."""
import asyncio
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR",
        "UNIVERSE_DATA_DIR"}}
    proc = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")], cwd=str(root), env=env)
    async with stdio_client(proc) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        reply = await asyncio.wait_for(session.call_tool("search_space_biology", {"mission": "SpaceX-8"}), 18)
        assert not reply.isError
        data = reply.structuredContent
        assert data.get("status") == "success", f"MCP status: {data.get('status')}"
        row, = data["results"]
        assert (row["product_id"], row["mission_start_date"], row["mission_end_date"]) == (
            "SpaceX-8", "2016-04-08", "2016-05-11")
        assert set(row) == {"source", "product_id", "source_url", "title", "mission_start_date",
                            "mission_end_date", "attribution", "access", "record_id"}
        print("NASA OSDR: exact CRS-8 mission identity and corroborated calendar dates; no other metadata returned.")


if __name__ == "__main__":
    asyncio.run(main())
