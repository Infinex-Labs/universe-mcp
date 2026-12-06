"""Live MCP Andromeda workflow: resolve once; check common-pointing optical and NIR previews."""
import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

BANDS = {"dss2_red": "optical red", "2mass_color": "near-infrared J/H/K composite"}


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR",
        "UNIVERSE_DATA_DIR", "UNIVERSE_UPSTREAM_CONTACT"
    }}
    process = StdioServerParameters(command=sys.executable, args=[str(root/"server.py")], cwd=str(root), env=env)
    async with stdio_client(process) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            lookup = await asyncio.wait_for(client.call_tool("search_astronomical_objects", {
                "name": "M31", "limit": 1
            }), timeout=35)
            value = lookup.structuredContent or {}
            if value.get("status") != "success" or not value.get("results"):
                print(json.dumps({"scenario": "andromeda_multiwave", "status": "pending",
                                  "resolution": value.get("status"), "warnings": value.get("warnings")}))
                return 1
            target = value["results"][0]
            ra, dec = target["ra_deg"], target["dec_deg"]
            assert 10.6 < ra < 10.8 and 41.2 < dec < 41.4, "Andromeda coordinate mismatch"
            output = []
            for survey, expected_band in BANDS.items():
                response = await asyncio.wait_for(client.call_tool("get_sky_imagery", {
                    "ra_deg": ra, "dec_deg": dec, "survey": survey,
                    "angular_size_arcmin": 4, "check_preview": True,
                }), timeout=30)
                data = response.structuredContent or {}
                rows = data.get("results") or []
                record = rows[0] if rows else {}
                if record:
                    assert record["band"] == expected_band
                    assert (record["ra_deg"], record["dec_deg"]) == (ra, dec)
                output.append({"survey": survey, "band": record.get("band"),
                               "status": data.get("status"), "bytes_verified": record.get("preview_verified") is True,
                               "source_url": record.get("source_url"), "warnings": data.get("warnings")})
            verified = all(b["status"] == "success" and b["bytes_verified"] for b in output)
            print(json.dumps({"scenario": "andromeda_multiwave", "status": "verified" if verified else "pending",
                              "target": "M31", "icrs_deg": [ra, dec], "field_arcmin": 4,
                              "data_class": "rendered_previews_not_calibrated_photometry", "bands": output},
                             ensure_ascii=False))
            return 0 if verified else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
