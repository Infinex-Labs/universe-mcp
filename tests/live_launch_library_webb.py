"""Opt-in production Launch Library and NASA historical Webb cross-check."""
import asyncio
import json
import os
from datetime import datetime
from pathlib import Path
import re
import sys
from urllib.request import Request, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ID = "d0fa4bb2-80ea-4808-af08-7785dde53bf6"
DETAIL = "https://ll.thespacedevs.com/2.3.0/launches/" + ID + "/"
NASA = "https://science.nasa.gov/mission/webb/launch/"


async def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from verify import NoRedirect

    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    proc = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")], cwd=str(root), env=env)
    async with stdio_client(proc) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()

        async def call(tool, args):
            r = await asyncio.wait_for(client.call_tool(tool, args), timeout=25)
            assert not r.isError
            return r.structuredContent

        hits = await call("search_launches", {"name": "James Webb Space Telescope", "period": "past", "limit": 1})
        assert hits["status"] == "success", hits
        row, = hits["results"]
        assert row["product_id"] == ID and row["source_url"] == DETAIL
        assert "James Webb Space Telescope" in row["mission_name"]
        assert set(row) == {"source", "product_id", "source_url", "record_type", "name",
                            "mission_name", "mission_type", "time", "end_time", "time_status", "record_id"}
        stored = await call("get_data_product", {"record_id": row["record_id"]})
        assert stored["record"]["source_url"] == DETAIL

    opener = build_opener(NoRedirect())
    with opener.open(Request(DETAIL + "?mode=list", headers={"Accept": "application/json", "User-Agent": "UniverseMCP/0.3"}), timeout=20) as response:
        assert response.status == 200
        raw = response.read(2_000_001)
    assert len(raw) <= 2_000_000
    detail = json.loads(raw)
    assert detail["id"] == ID and detail["mission"]["name"] == row["mission_name"]
    assert detail["status"]["name"] == row["time_status"] and detail["status"]["abbrev"] == "Success"
    assert detail["net"] == row["time"]
    assert datetime.fromisoformat(row["time"]).strftime("%Y-%m-%dT%H:%M") == "2021-12-25T12:20"

    with opener.open(Request(NASA, headers={"Accept": "text/html"}), timeout=20) as response:
        page = response.read(2_000_001)
    assert len(page) <= 2_000_000
    assert re.search(rb"December\s+25,\s+2021.{0,200}12:20\s+UTC", page, flags=re.I | re.S)
    print("Verified historical Webb native catalogue record and independent NASA date and UTC minute.")


if __name__ == "__main__":
    asyncio.run(main())
