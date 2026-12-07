"""Opt-in NASA public CKAN catalogue and metadata-only rights check."""
import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

RECORDS = {
    "ladee-lunar-dust-experiment": ("be53c6ac-bd9f-4215-b1eb-bd538e3afea3", "us-pd", 0),
    "meteorite-landings": ("b2dd98a1-4489-4e04-8618-25908cd5face", "notspecified", 4),
    "pyrocumulonimbus-events-over-british-columbia-in-august-2017-results-from-the-nasa-geos-ea":
        ("cd05a161-3172-4e80-9654-a9e11fbbd3c6", "cc-zero", 1),
}


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE",
        "SSL_CERT_DIR", "UNIVERSE_DATA_DIR",
    }}
    p = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")], cwd=str(root), env=env)
    async with stdio_client(p) as (r, w), ClientSession(r, w) as client:
        await client.initialize()

        async def call(tool, args):
            response = await asyncio.wait_for(client.call_tool(tool, args), timeout=25)
            assert not response.isError, tool
            return response.structuredContent

        found = await call("search_nasa_datasets", {"query": "LADEE Lunar Dust Experiment", "limit": 8})
        assert found["status"] == "success" and RECORDS["ladee-lunar-dust-experiment"][0] in {
            row["product_id"] for row in found["results"]
        }, found
        for idx, (slug, (native_id, license, assets)) in enumerate(RECORDS.items()):
            item_id = native_id if idx == 0 else slug
            result = await call("search_nasa_datasets", {"dataset_id": item_id})
            assert result["status"] == "success", result
            row, = result["results"]
            assert row["product_id"] == native_id and row["license_id"] == license
            assert row["source_url"] == "https://data.nasa.gov/dataset/" + slug
            assert (row["catalog_asset_count"] >= assets if assets else row["catalog_asset_count"] == 0)
            assert set(row).isdisjoint({"assets", "resources", "download_url"})
            assert row["catalogue_rights"] == ("not_specified_by_catalogue" if license == "notspecified"
                                                else "public_domain_labelled_by_catalogue")
            saved = await call("get_data_product", {"record_id": row["record_id"]})
            assert saved["record"]["license_id"] == license
            print(json.dumps({"dataset": slug, "catalogue_license_id": license,
                              "catalog_asset_count": row["catalog_asset_count"], "metadata_only": True}))


if __name__ == "__main__":
    asyncio.run(main())
