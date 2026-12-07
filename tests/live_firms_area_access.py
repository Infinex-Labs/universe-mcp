"""Opt-in public NASA FIRMS access-boundary check; no real credentials or detection data."""
import asyncio
import os
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ORIGIN = "https://firms.modaps.eosdis.nasa.gov"
AREA_PATH = "/api/area/csv/invalid-placeholder/VIIRS_NOAA20_NRT/-121.5,38.4,-121.3,38.6/1/2024-07-05"
ARGS = {"west": -121.5, "south": 38.4, "east": -121.3, "north": 38.6, "start": "2024-07-05"}


async def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from verify import NoRedirect

    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    proc = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")], cwd=str(root), env=env)
    async with stdio_client(proc) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        for tool, args in (("get_source_access", {"source": "nasa_firms"}), ("search_active_fires", ARGS)):
            reply = await asyncio.wait_for(session.call_tool(tool, args), timeout=12)
            assert not reply.isError
            assert reply.structuredContent["status"] == "credential_required"
            if tool == "search_active_fires":
                assert reply.structuredContent["results"] == []

    opener = build_opener(NoRedirect())
    try:
        with opener.open(Request(ORIGIN + AREA_PATH, headers={"Accept": "text/plain"}), timeout=15):
            raise AssertionError("Intentionally invalid placeholder did not receive an HTTP error")
    except HTTPError as error:
        with error:
            assert error.code == 400
            assert error.read(128).strip() == b"Invalid MAP_KEY."

    with opener.open(Request(ORIGIN + "/map/"), timeout=15) as page:
        assert page.status == 200
        assert page.headers.get_content_type() == "text/html"
    print("FIRMS: keyless MCP preflight, live 400 invalid placeholder, public map page; no detections queried with credentials.")


if __name__ == "__main__":
    asyncio.run(main())
