"""Opt-in NASA CCMC historical FLR check against the separately served version page."""
import asyncio
import json
import os
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PAGE = "https://ccmc.gsfc.nasa.gov/DONKI/events/33693/4/"
NATIVE_ID = "2024-10-03T12:08:00-FLR-001"


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE",
        "SSL_CERT_DIR", "UNIVERSE_DATA_DIR",
    }}
    proc = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")],
                                 cwd=str(root), env=env)
    args = {"start": "2024-10-03", "end": "2024-10-03", "kind": "FLR"}
    async with stdio_client(proc) as (r, w), ClientSession(r, w) as client:
        await client.initialize()

        async def call(name, params):
            reply = await asyncio.wait_for(client.call_tool(name, params), timeout=50)
            assert not reply.isError, name
            return reply.structuredContent

        short = await call("get_solar_activity", {**args, "limit": 1})
        assert short["status"] == "partial" and len(short["results"]) == 1, short
        full = await call("get_solar_activity", {**args, "limit": 20})
        assert full["status"] in ("partial", "success"), full
        event, = [e for e in full["results"] if e["product_id"] == NATIVE_ID]
        assert event["source_url"] == PAGE and event["native_version"] == 4, event
        assert event["event_status"] == "historical_research_catalogue"
        assert event["catalog"] == "M2M_CATALOG" and event["class_type"] == "X9.0"
        assert event["active_region_number"] == 13842 and event["source_location"] == "S15W05"
        assert event["credit"] == "NASA CCMC DONKI"
        for field, minute in (("observed_at", "12:08"), ("peak_at", "12:18"), ("end_at", "12:27")):
            assert event[field] == f"2024-10-03T{minute}Z", event
        stored = await call("get_data_product", {"record_id": event["record_id"]})
        assert stored["record"]["source_url"] == PAGE

    with urlopen(Request(PAGE, headers={"Accept": "text/html"}), timeout=24) as response:
        assert response.status == 200 and response.geturl() == PAGE
        wire = response.read(1_000_001)
    assert 0 < len(wire) <= 1_000_000
    page = re.sub(r"<!--.*?-->", "", wire.decode("utf-8"), flags=re.S)
    for term in ("DONKI | FLR | 33693 | 4", "X9.0", "S15W05", "13842", "GOES-P: EXIS 1.0-8.0",
                 "2024-10-03T12:08:00Z", "2024-10-03T12:18:00Z", "2024-10-03T12:27:00Z"):
        assert term in page, term
    print(json.dumps({"status": "verified", "event_id": NATIVE_ID, "version_page": PAGE,
                      "class": event["class_type"], "bounded_listing": True,
                      "original_instrument_file_verified": False}))


if __name__ == "__main__":
    asyncio.run(main())
