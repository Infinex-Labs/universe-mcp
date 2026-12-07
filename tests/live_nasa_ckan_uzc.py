"""Opt-in CKAN resource-to-native HEASARC science-row check; no payloads bundled."""
import asyncio
import io
import json
import math
import os
from pathlib import Path
import sys

from astropy.io.votable import parse_single_table
from defusedxml.ElementTree import fromstring
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SLUG = "updated-zwicky-catalog"
UUID = "55e3b2cb-44d0-479b-864b-f801adb4f01f"
RESOURCE = "649809c1-2a16-45a9-a420-f5385639daea"
BASE = "https://heasarc.gsfc.nasa.gov/xamin/vo/cone?showoffsets&table=uzc&"
CONE = "https://heasarc.gsfc.nasa.gov/xamin/vo/cone?showoffsets=&table=uzc&RA=10.68458333&DEC=41.26888889&SR=0.005"
TAP = "https://heasarc.gsfc.nasa.gov/xamin/vo/tap/sync"
RIGHTS = "https://www.usa.gov/government-works"


def one_native_row(raw):
    root = fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    assert not any((x.get("name"), x.get("value")) == ("QUERY_STATUS", "ERROR")
                   for x in root.findall(".//{*}INFO"))
    assert not root.findall(".//{*}STREAM[@href]")
    table = parse_single_table(io.BytesIO(raw)).to_table()
    assert table["ra"].unit.to_string() == "deg" and table["dec"].unit.to_string() == "deg"
    for key in ("radial_velocity", "radial_velocity_error"):
        assert table[key].unit.to_string() == "km / s"
    row, = table
    return row


async def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from core import http_bytes

    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    process = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")], cwd=str(root), env=env)
    async with stdio_client(process) as (r, w), ClientSession(r, w) as c:
        await c.initialize()

        async def call(tool, args):
            for attempt in range(2):
                reply = await asyncio.wait_for(c.call_tool(tool, args), timeout=25)
                assert not reply.isError
                out = reply.structuredContent
                if out.get("upstream_status") != 503 or attempt:
                    break
                await asyncio.sleep(3.2)
            assert out["status"] == "success", out
            return out

        out = await call("search_nasa_datasets", {"dataset_id": SLUG})
        row, = out["results"]
        assert row["product_id"] == UUID and row["source_url"] == "https://data.nasa.gov/dataset/" + SLUG
        assert row["catalogue_rights"] == "review_provider_terms"
        route = row["science_route"]
        assert (route["resource_id"], route["source_url"], route["example_url"],
                route["catalogue_rights_reference"]) == (RESOURCE, BASE, CONE, RIGHTS)
        assert route["kind"] == "parameterized_cone_service"

    cone = one_native_row(http_bytes(CONE, cap=48_000, timeout=20))
    query = ("SELECT TOP 2 name,ra,dec,radial_velocity,radial_velocity_error FROM uzc "
             "WHERE name='UZC J004244.3+411608'")
    tap = one_native_row(http_bytes(TAP, params={
        "REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "votable", "QUERY": query,
    }, cap=48_000, timeout=20))
    assert str(cone["name"]) == str(tap["name"]) == "UZC J004244.3+411608"
    assert cone["radial_velocity"] == tap["radial_velocity"] == -297
    assert cone["radial_velocity_error"] == tap["radial_velocity_error"] == 1
    for coordinate in ("ra", "dec"):
        assert math.isclose(cone[coordinate], tap[coordinate], rel_tol=0, abs_tol=0.00005)
    print(json.dumps({"ckan_uuid": UUID, "resource_id": RESOURCE, "native_row": str(cone["name"]),
                      "cz_km_s": int(cone["radial_velocity"]),
                      "cz_uncertainty_km_s": int(cone["radial_velocity_error"])}))


if __name__ == "__main__":
    asyncio.run(main())
