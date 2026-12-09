"""Opt-in local smoke. At most one upstream request; keep the same state directory."""
import asyncio
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root = Path(__file__).resolve().parents[1]
    state = os.environ.get("UNIVERSE_DATA_DIR")
    if not state:
        raise SystemExit("Set UNIVERSE_DATA_DIR to a persistent local installation directory.")
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR",
        "UNIVERSE_DATA_DIR"}}
    proc = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")],
                                 cwd=str(root), env=env)
    async with stdio_client(proc) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        reply = await asyncio.wait_for(session.call_tool("search_orbital_objects", {"object_name": "iss"}), 20)
        assert not reply.isError
        value = reply.structuredContent
        if value["status"] != "success":
            raise RuntimeError(f'CelesTrak: {value["status"]} HTTP {value.get("upstream_status")}; do not retry.')
        row, = value["results"]
        assert row["catalogue_id"] == "25544" and row["orbital_epoch"].endswith("+00:00")
        assert row["attribution"] == "CelesTrak"
        assert "native" not in row
        print(f'CelesTrak ISS catalogue identity and UTC epoch verified (local cache: {value["cached"]}).')


if __name__ == "__main__":
    asyncio.run(main())
