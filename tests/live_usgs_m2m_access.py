"""Opt-in LandsatLook metadata and anonymous M2M boundary check. No credentials."""
import asyncio
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SOURCE = "usgs_earthexplorer"
SCENE = "LC08_L2SP_146040_20251021_20251120_02_T1_SR"
DATE = "2025-10-21"
COLLECTION = "landsat-c2l2-sr"
BOX = {"west": 77.1, "south": 28.55, "east": 77.30, "north": 28.75}
QUERY = dict(BOX, start=DATE, end=DATE, limit=3)


async def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from verify import NoRedirect
    from usgs_m2m import BASE, DATASET, OP_ENV

    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    # Enable only the adapter, not any actual credential, and test its preflight.
    env[OP_ENV] = "1"
    proc = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")], cwd=str(root), env=env)
    async with stdio_client(proc) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()

        async def call(tool, args):
            reply = await asyncio.wait_for(session.call_tool(tool, args), timeout=30)
            assert not reply.isError
            return reply.structuredContent

        for route, expected in (("m2m", "credential_required"), ("landsatlook_stac", "no_user_credential_required")):
            access = await call("get_source_access", {"source": SOURCE, "route": route})
            assert access["status"] == expected
        blocked = await call("search_usgs_m2m_landsat", QUERY)
        assert blocked["status"] == "credential_required" and blocked["results"] == []
        hits = await call("search_earth_observations", dict(QUERY, source=SOURCE, max_cloud_percent=100))
        matched, = [row for row in hits["results"] if row["product_id"] == SCENE]
        exact = await call("get_earth_imagery", {"source": SOURCE, "dataset_id": COLLECTION, "product_id": SCENE})
        assert exact["status"] == "success"
        row = exact["product"]
        assert row["record_id"] == matched["record_id"]
        assert row["provider_route"] == "landsatlook_stac" and row["observed_at"].startswith(DATE)
        assert {"red", "nir08", "qa_pixel"}.issubset(row["asset_ids"])
        assert row["assets"] and all(asset["url"] is None for asset in row["assets"])

    payload = {"datasetName": DATASET, "maxResults": 1, "startingNumber": 1, "metadataType": "summary",
               "sceneFilter": {"acquisitionFilter": {"start": DATE, "end": DATE}, "spatialFilter": {
                   "filterType": "mbr", "lowerLeft": {"latitude": BOX["south"], "longitude": BOX["west"]},
                   "upperRight": {"latitude": BOX["north"], "longitude": BOX["east"]}}}}
    request = Request(BASE + "scene-search", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=20):
            raise AssertionError("Expected an HTTP authentication or access denial from M2M")
    except HTTPError as error:
        with error:
            assert error.code in (401, 403, 500), error.code
            body = json.loads(error.read(4096))
            assert body["errorCode"] in {"UNAUTHORIZED_USER", "AUTH_REQUIRED", "AUTH_INVALID"}
            assert body["data"] is None
        print(f"USGS: exact public LandsatLook scene {SCENE}; anonymous M2M HTTP {error.code} / {body['errorCode']}. No file or authenticated M2M data read.")


if __name__ == "__main__":
    asyncio.run(main())
