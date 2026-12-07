"""Opt-in ASF metadata and anonymous download-boundary check; no credentials or bytes."""
import asyncio
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SCENE = "S1A_IW_GRDH_1SDV_20241027T055038_20241027T055103_056284_06E482_ACEB"
PRODUCT = SCENE + "-GRD_HD"
FILE = "https://datapool.asf.alaska.edu/GRD_HD/SA/" + SCENE + ".zip"


async def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from core import NoRedirect, UA

    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    proc = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")], cwd=str(root), env=env)
    async with stdio_client(proc) as (r, w), ClientSession(r, w) as c:
        await c.initialize()

        async def call(tool, args):
            reply = await asyncio.wait_for(c.call_tool(tool, args), timeout=24)
            assert not reply.isError
            return reply.structuredContent

        # Historical wetland/agricultural research area in the Dutch Flevoland polder.
        searched = await call("search_earth_observations", {
            "source": "asf", "collection": "Sentinel-1A", "start": "2024-10-27",
            "end": "2024-10-28", "west": 5.44, "south": 52.46, "east": 5.46,
            "north": 52.48, "limit": 10,
        })
        hit, = [row for row in searched["results"] if row["product_id"] == PRODUCT]
        out = await call("get_earth_imagery", {"source": "asf", "product_id": PRODUCT})
        assert out["status"] == "success", out
        row = out["product"]
        for key in ("record_id", "scene_id", "footprint", "polarization", "orbit_direction", "observed_at"):
            assert row[key] == hit[key], key
        assert row["scene_id"] == SCENE and row["footprint"]["type"] in ("Polygon", "MultiPolygon")
        assert row["polarization"] == "VV+VH" and row["orbit_direction"] == "DESCENDING"
        assert row["observed_at"] == "2024-10-27T05:50:38Z" and row["cloud_cover_percent"] is None
        assert row["attribution"] == "Copernicus Sentinel data 2024"
        assert row["assets"] == [{"asset_id": "product", "url": FILE, "access": "earthdata_login"}]
        access = await call("get_source_access", {"source": "asf", "operation": "download"})
        assert access["status"] == "sign_in_required", access

    request = Request(FILE, headers={"User-Agent": UA}, method="HEAD")
    try:
        with build_opener(NoRedirect()).open(request, timeout=20):
            raise AssertionError("Anonymous request unexpectedly succeeded; recheck restriction scope")
    except HTTPError as err:
        with err:
            status = err.code
            loc = urlsplit(err.headers.get("Location") or "")
            login_redirect = loc.scheme == "https" and loc.hostname == "urs.earthdata.nasa.gov"
            assert status in (401, 403) or (300 <= status < 400 and login_redirect), status
    print(json.dumps({"native_id": PRODUCT, "scene_id": SCENE, "polarisation": row["polarization"],
                      "anonymous_head_status": status, "earthdata_redirect": login_redirect,
                      "original_bytes_read": 0}))


if __name__=="__main__":
    asyncio.run(main())
