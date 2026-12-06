"""Real two-scene, same-band Delhi integration fixture using only public MCP tools/resources."""
import asyncio
import base64
import hashlib
import json
import os
import argparse
from pathlib import Path
import sys
from urllib.request import Request, urlopen

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import numpy as np
from pydantic import AnyUrl
from rasterio.io import MemoryFile
from rasterio.warp import reproject, Resampling

PRODUCTS = ["S2C_T43RFM_20241030T054121_L2A", "S2C_T43RFM_20251025T053434_L2A"]
BOUNDS = [77.109, 28.67, 77.113, 28.674]
COLLECTION_URL = "https://earth-search.aws.element84.com/v1/collections/sentinel-2-c1-l2a"
RIGHTS_URL = "https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice"
LEGACY_RIGHTS = "https://sentinel.esa.int/documents/247904/690755/Sentinel_Data_Legal_Notice"


def verify_collection_rights_link():
    req=Request(COLLECTION_URL,headers={"User-Agent":"UniverseMCP/0.3","Accept":"application/json"})
    with urlopen(req,timeout=18) as f:
        assert f.geturl()==COLLECTION_URL and f.status==200
        data=f.read(350_001)
    assert len(data)<=350_000
    row=json.loads(data)
    assert row["id"]=="sentinel-2-c1-l2a"
    assert any(link.get("rel")=="license" and link.get("href") in {RIGHTS_URL,LEGACY_RIGHTS}
               for link in row["links"])
    return {"collection":row["id"],"reported_license_value":row.get("license"),
            "authoritative_rights_reference":RIGHTS_URL,"stac_collection_reference":COLLECTION_URL}


SCL_DOC = "https://s2.pages.eopf.copernicus.eu/msi/s2msi/main/PDFS_ADFS/L2/PDFS_S2_MSI_L2.html"


async def call(client, name, params, seconds=32):
    reply = await asyncio.wait_for(client.call_tool(name, params), timeout=seconds)
    value = reply.structuredContent or {}
    if reply.isError or value.get("status") != "success":
        raise RuntimeError(f"{name}: {value.get('status')}; {value.get('warnings')}")
    return value


async def load_crop(client, scene, key):
    options = {"record_id": scene["record_id"], "asset_key": key,
               "bounds_wgs84": BOUNDS, "max_side": 128}
    try:
        data = await call(client, "crop_public_cog", options, seconds=65)
    except RuntimeError as exc:
        # A single fixture retry for a transient range or worker timeout only.
        if not any(token in str(exc) for token in ("['range_unavailable']", "Analysis timed out")):
            raise
        await asyncio.sleep(1)
        data = await call(client, "crop_public_cog", options, seconds=65)
    manifest = data["analysis"]
    artifact = manifest["artifact"]
    body = await client.read_resource(AnyUrl(artifact["uri"]))
    raw = base64.b64decode(body.contents[0].blob, validate=True)
    assert hashlib.sha256(raw).hexdigest() == artifact["sha256"]
    inp=manifest["inputs"][0]
    year=scene["observed_at"][:4]
    assert inp["rights_reference"]==RIGHTS_URL and inp["collection_reference"]==COLLECTION_URL
    assert inp["attribution"]==f"Contains modified Copernicus Sentinel data {year}"
    with MemoryFile(raw) as mem, mem.open() as raster:
        tags=raster.tags()
        assert tags["UNIVERSE_SOURCE_ATTRIBUTION"]==inp["attribution"]
        assert tags["UNIVERSE_DATA_POLICY"]==RIGHTS_URL
        assert tags["UNIVERSE_SOURCE_PRODUCT"]==scene["product_id"]
        assert tags["UNIVERSE_SOURCE_ASSET"]==key
        array = raster.read(1, masked=True).astype(np.float32).filled(np.nan)
        return array, raster.transform, raster.crs, inp["raster_bands"], data["results"], {
            "asset_key":key,"artifact_sha256":artifact["sha256"],"rights_reference":inp["rights_reference"],
            "embedded_attribution":tags["UNIVERSE_SOURCE_ATTRIBUTION"]}


async def scene_at(client, product_id):
    scene = (await call(client, "get_earth_imagery", {"source": "earth_search", "product_id": product_id}))["product"]
    assert scene["product_id"] == product_id and scene["dataset_id"] == "sentinel-2-c1-l2a"
    assert scene["rights_reference"]==RIGHTS_URL
    assert scene["attribution"]==f"Copernicus Sentinel data {scene['observed_at'][:4]}"
    red, t, crs, bands, red_meta, red_prov = await load_crop(client, scene, "red")
    scl, ts, cs, _, scl_meta, scl_prov = await load_crop(client, scene, "scl")
    assert red_meta["native_pixel_size"] == [10.0, 10.0]
    assert scl_meta["native_pixel_size"] == [20.0, 20.0]
    assert len(bands) == 1 and bands[0]["scale"] > 0
    scale, offset = bands[0]["scale"], bands[0]["offset"]
    resampled = np.zeros_like(red)
    reproject(scl, resampled, src_transform=ts, src_crs=cs, src_nodata=np.nan,
              dst_transform=t, dst_crs=crs, dst_nodata=0, resampling=Resampling.nearest)
    # Conservative clear-surface classes only; unclassified/shadow/water/cloud
    # boundaries remain reasons for caution, not ground truth.
    valid = np.isfinite(red) & np.isin(resampled, [4, 5, 6])
    info = {"product_id": product_id, "observed_at": scene["observed_at"], "source_url": scene["source_url"],
            "scene_cloud_percent": scene["cloud_cover_percent"], "red_native_pixel_m": red_meta["native_pixel_size"],
            "scl_native_pixel_m": scl_meta["native_pixel_size"], "stac_scale": scale, "stac_offset": offset,
            "clear_samples": int(valid.sum()), "mask_classes_kept": [4, 5, 6],
            "individually_verified_artifacts":[red_prov,scl_prov]}
    return red * scale + offset, valid, t, crs, info


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR",
        "UNIVERSE_DATA_DIR", "UNIVERSE_UPSTREAM_CONTACT"
    }}
    server = StdioServerParameters(command=sys.executable, args=[str(root/"server.py")], cwd=str(root), env=env)
    parser=argparse.ArgumentParser()
    parser.add_argument("--narrow-attribution",action="store_true",help="Recheck the same products on a smaller window around the same pointing.")
    parser.add_argument("--single-attribution",action="store_true",help="Verify attribution round trip for the 2025 scene only, not the two-date science comparison.")
    args=parser.parse_args()
    global BOUNDS
    if args.narrow_attribution or args.single_attribution:
        BOUNDS=[77.1107,28.6717,77.1113,28.6723]
    evidence = {"scenario": "earth_history", "status": "pending", "area_wgs84": BOUNDS,
                "band": "Sentinel-2 MSI B04", "quality_mask_reference": SCL_DOC, "scenes": []}
    if args.single_attribution:
        evidence["scenario"]="e84_single_scene_attribution"
    try:
        evidence["collection_policy"]=await asyncio.to_thread(verify_collection_rights_link)
        async with stdio_client(server) as (reader, writer):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                inputs = []
                for product in (PRODUCTS[1:] if args.single_attribution else PRODUCTS):
                    data = await scene_at(client, product)
                    evidence["scenes"].append(data[-1])
                    inputs.append(data)
                if args.single_attribution:
                    evidence.update(status="verified",note="Exact 2025 B04 and SCL tags verified only; no two-date comparison.")
                    print(json.dumps(evidence,ensure_ascii=False))
                    return 0
                a, valid_a, t_a, crs_a, _ = inputs[0]
                b, valid_b, t_b, crs_b, _ = inputs[1]
                assert a.shape == b.shape and t_a.almost_equals(t_b) and crs_a == crs_b
                overlap = valid_a & valid_b
                assert int(overlap.sum()) > 10, "Insufficient common clear samples"
                difference = b[overlap] - a[overlap]
                evidence.update(status="verified", common_clear_samples=int(overlap.sum()), grid_crs=str(crs_a),
                                median_reflectance_delta=float(np.median(difference)),
                                note="B04 detail comparison only, not a causal land-change inference. SCL quality masks resampled independently with nearest neighbor. No cross-sensor comparison.")
    except Exception as exc:
        if isinstance(exc, ExceptionGroup):
            exc = exc.exceptions[0]
            while isinstance(exc, ExceptionGroup):
                exc = exc.exceptions[0]
        evidence["failure"] = str(exc) or type(exc).__name__
    print(json.dumps(evidence, ensure_ascii=False))
    return 0 if evidence["status"] == "verified" else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
