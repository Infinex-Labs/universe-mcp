"""Opt-in historical Mars release fixture: local MCP vs official text transport."""
import asyncio
import csv
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ENDPOINT = "https://ssd.jpl.nasa.gov/api/horizons.api"
TEXT = {
    "format":"text", "COMMAND":"'499'", "OBJ_DATA":"NO", "MAKE_EPHEM":"YES",
    "EPHEM_TYPE":"OBSERVER", "CENTER":"'500@399'", "START_TIME":"2024-05-10",
    "STOP_TIME":"2024-05-13", "STEP_SIZE":"'1 d'", "QUANTITIES":"'2'",
    "ANG_FORMAT":"DEG", "CSV_FORMAT":"YES", "CAL_TYPE":"GREGORIAN", "TIME_DIGITS":"MINUTES",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE",
        "SSL_CERT_DIR", "UNIVERSE_DATA_DIR",
    }}
    p = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")], cwd=str(root), env=env)
    async with stdio_client(p) as (r, w), ClientSession(r, w) as client:
        await client.initialize()
        out = await asyncio.wait_for(client.call_tool("get_ephemeris", {
            "body":"Mars","start":"2024-05-10","end":"2024-05-12"
        }), timeout=35)
        assert not out.isError
        answer = out.structuredContent
        assert answer["status"] == "success", answer
        assert answer["upstream_signature"]["source"] == "NASA/JPL Horizons API"
        assert (answer["frame"], answer["calendar"], answer["angle_units"]) == (
            "geocentric apparent", "Gregorian", "deg")
        mcp_rows = [(row["valid_at"], row["ra_deg"], row["dec_deg"]) for row in answer["results"]]

    # Serial only. The same engine serves two documented formats, not two science models.
    url = ENDPOINT + "?" + urlencode(TEXT)
    with build_opener(NoRedirect()).open(url, timeout=20) as res:
        assert res.status == 200 and res.geturl() == url
        body = res.read(130_001)
    assert 0 < len(body) <= 130_000
    whole = body.decode("utf-8")
    assert "Mars (499)" in whole and "Center-site name: GEOCENTRIC" in whole
    block = whole.split("$$SOE",1)[1].split("$$EOE",1)[0]
    text_rows = [(x[0].strip(), float(x[3]), float(x[4])) for x in csv.reader(block.strip().splitlines())]
    assert len(text_rows) == 4 and text_rows[-1][0] == "2024-May-13 00:00"
    assert mcp_rows == text_rows[:-1]
    assert mcp_rows[0] == ("2024-May-10 00:00", 7.09591, 1.70224)
    print(json.dumps({"target":"Mars", "native_text_match":True, "rows":mcp_rows,
                      "outside_boundary_excluded":True}))


if __name__ == "__main__":
    asyncio.run(main())
