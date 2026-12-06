"""Real official Andromeda core science data, two instruments, three bands, one ICRS pointing."""
import asyncio
import json
import os
from pathlib import Path
import re
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR",
        "UNIVERSE_DATA_DIR", "UNIVERSE_UPSTREAM_CONTACT"
    }}
    params = StdioServerParameters(command=sys.executable, args=[str(root/"server.py")], cwd=str(root), env=env)
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        target = (await asyncio.wait_for(client.call_tool("search_astronomical_objects", {
            "name": "M31", "limit": 1,
        }), timeout=35)).structuredContent
        if not target or target.get("status") != "success" or not target.get("results"):
            print(json.dumps({"scenario": "andromeda_multiwave", "status": "pending", "resolution": target}), flush=True)
            return 1
        target = target["results"][0]
        ra, dec = target["ra_deg"], target["dec_deg"]
        assert 10.6 < ra < 10.8 and 41.2 < dec < 41.4
        verified = []
        for band, source, key, data_kind in (
            ("ps1_r", "mast", "FPA.ZP", "archive_generated_science_cutout"),
            ("2mass_j", "irsa", "MAGZP", "original_atlas"),
            ("2mass_ks", "irsa", "MAGZP", "original_atlas"),
        ):
            response = (await asyncio.wait_for(client.call_tool("get_calibrated_sky_image", {
                "ra_deg": ra, "dec_deg": dec, "band": band,
            }), timeout=45)).structuredContent or {}
            rows = response.get("results") or []
            if response.get("status") != "success" or len(rows) != 1:
                print(json.dumps({"band": band, "status": "pending", "archive_response": response}), flush=True)
                continue
            image = rows[0]
            assert image["band"] == band and image["source"] == source and image["data_kind"] == data_kind
            assert image["zero_point_keyword"] == key and image["finite_pixels_local_5x5"] >= 20
            assert image["icrs_deg"] == [ra, dec] and image["roundtrip_error_arcsec"] < .01
            assert 15 < image["magnitude_zero_point"] < 30 and re.fullmatch("[0-9a-f]{64}", image["fits_sha256"])
            assert re.fullmatch("[0-9a-f]{64}", image["asset_sha256"])
            assert image["wire_bytes"] > 20_000
            for val in image["native_pixel_scale_arcsec_xy"]:
                assert abs(val - (.25 if source == "mast" else 1)) < .025
            assert response["warnings"] and image["record_id"].startswith(source + ":")
            verified.append(image)
            print(json.dumps({"band": band, "status": "verified", **image}), flush=True)
        ok = len(verified) == 3
        if ok:
            assert len({row["fits_sha256"] for row in verified}) == 3
        print(json.dumps({"scenario": "andromeda_multiwave", "status": "verified" if ok else "pending",
                          "target": "M31", "icrs_deg": [ra, dec], "bands": [x["band"] for x in verified],
                          "observed_coverage": "shared nuclear pointing; individual native sky grids",
                          "scope": "not a whole-galaxy mosaic, matched photometry or additional wavelength regimes"}),
              flush=True)
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
