"""Opt-in ESASky native source check through actual MCP stdio."""
import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


async def main():
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE",
        "SSL_CERT_DIR", "UNIVERSE_DATA_DIR"}}
    proc = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")],
                                cwd=str(ROOT), env=env)
    async with stdio_client(proc) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        tool = await asyncio.wait_for(client.call_tool("get_esasky_cheops_sample", {}), 48)
        data = tool.structuredContent or {}
        assert not tool.isError and data.get("status") == "success", data
        row, = data["results"]
        assert (row["observation_id"], row["target"], row["lightcurve_rows"]) == ("1546059", "HD_209458", 830)
        assert row["asset_bytes"] == 135360
        assert row["asset_sha256"] == "4c3b6f1c34fddbfc5b4aa7a68cf37424005d75500ad7e5f7e8b22880a4e4dbae"
        print(json.dumps(data))


if __name__ == "__main__":
    asyncio.run(main())
