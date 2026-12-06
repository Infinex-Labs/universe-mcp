"""Live MCP checks for distinct public routes; never use stored credentials."""
import asyncio
import json
import os
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    proc = StdioServerParameters(command=sys.executable, args=[str(root/"server.py")], cwd=str(root), env=env)
    async with stdio_client(proc) as (r, w):
        async with ClientSession(r, w) as client:
            await client.initialize()

            async def call(name, args):
                reply = await asyncio.wait_for(client.call_tool(name, args), timeout=35)
                assert not reply.isError, reply
                return reply.structuredContent

            usgs = "usgs_earthexplorer"
            public = await call("get_source_access", {"source":usgs,"route":"landsatlook_stac"})
            m2m = await call("get_source_access", {"source":usgs,"route":"m2m"})
            assert public["status"] == "no_user_credential_required"
            assert m2m["status"] == "credential_required"
            observations = await call("search_earth_observations", {"west":77.1,"south":28.55,
                "east":77.30,"north":28.75,"start":"2025-10-18","end":"2025-10-24",
                "limit":3,"max_cloud_percent":100,"source":usgs})
            assert observations["status"] in {"success","partial"} and observations["results"], observations
            first = observations["results"][0]
            assert first["dataset_id"] == "landsat-c2l2-sr" and first["provider_route"] == "landsatlook_stac"
            assert first["observed_at"].startswith("2025-10-")
            exact = await call("get_earth_imagery", {"product_id":first["product_id"],"source":usgs,
                                                   "dataset_id":first["dataset_id"]})
            assert exact["status"] == "success", exact
            assert exact["product"]["record_id"] == first["record_id"]
            assert exact["product"]["asset_ids"] and all(x["url"] is None for x in exact["product"]["assets"])
            print(json.dumps({"check":"usgs_landsatlook_search_and_exact_metadata","status":"verified",
                              "dataset_id":first["dataset_id"],"product_id":first["product_id"],
                              "observed_at":first["observed_at"],"source_url":first["source_url"],
                              "licence_reference":first["licence"],"asset_ids":exact["product"]["asset_ids"],
                              "not_verified":["downloads","EarthExplorer M2M"]}), flush=True)
            noaa = await call("search_noaa_climate", {"station":"USW00094728","start":"2024-01-01",
                                                     "end":"2024-01-01","limit":1})
            assert noaa["status"] == "success" and noaa["results"], noaa
            print(json.dumps({"check":"noaa_public_daily_still_works_without_token","status":"verified",
                              "source_url":noaa["results"][0]["source_url"],
                              "product_id":noaa["results"][0]["product_id"],"units":noaa["units"],
                              "not_verified":["authenticated CDO with real token"]}), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
