"""Opt-in native B04 window check; the metadata adapter never issues asset URLs."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from unittest.mock import patch

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from rasterio.warp import transform
from rasterio.windows import Window

ROOT = "https://planetarycomputer.microsoft.com"
SOURCE = "planetary_computer"
COLLECTION = ROOT + "/api/stac/v1/collections/sentinel-2-l2a"
ID = "S2C_MSIL2A_20251025T052921_R105_T43RGM_20251025T084612"
HOST = "sentinel2l2a01.blob.core.windows.net"
OPAQUE = "private-fixture-b04"
LON, LAT = 77.111, 28.672
BUDGET = 4 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(url, headers=None):
    return build_opener(NoRedirect()).open(Request(url, headers={
        "User-Agent": "UniverseMCP/0.3", "Accept-Encoding": "identity", **(headers or {})}), timeout=20)


def api_json(url, cap):
    with request(url, {"Accept": "application/json"}) as f:
        raw = f.read(cap + 1)
    assert len(raw) <= cap
    return json.loads(raw)


def verify_original(rights_url):
    from core import UpstreamError
    from cog_access import open_bounded_cog

    collection = api_json(COLLECTION, 500_000)
    assert collection["id"] == "sentinel-2-l2a"
    assert any(r.get("title") == "Copernicus Sentinel data terms" for r in collection["links"] if r.get("rel") == "license")
    assert "Sentinel_Data_Legal_Notice" in rights_url
    scene = api_json(COLLECTION + "/items/" + ID, 900_000)
    assert scene["id"] == ID and scene["collection"] == "sentinel-2-l2a"
    asset = scene["assets"]["B04"]
    assert asset["type"] == "image/tiff; application=geotiff; profile=cloud-optimized"
    bare = asset["href"]
    base = urlsplit(bare)
    assert base.scheme == "https" and base.netloc == HOST and not (base.query or base.fragment)
    assert base.path.startswith("/sentinel2-l2/") and base.path.endswith("_B04_10m.tif")
    assert ".." not in base.path and not any(c in base.path for c in "%\\")
    doc = api_json(ROOT + "/api/sas/v1/sign?" + urlencode({"href": bare}), 5000)
    signed = doc["href"]
    uri = urlsplit(signed)
    assert (uri.scheme, uri.netloc, uri.path, uri.fragment) == (base.scheme, base.netloc, base.path, "")
    permission, = parse_qs(uri.query)["sp"]
    assert "r" in permission and set(permission) <= set("rl")
    count = 0

    def signed_range(handle, start, length, **_):
        nonlocal count
        assert handle == OPAQUE and 0 <= start and 1 <= length <= 262144 and count + length <= BUDGET
        try:
            with request(signed, {"Range": f"bytes={start}-{start + length - 1}"}) as response:
                assert response.status == 206
                cr = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
                assert cr is not None
                first, last, total = map(int, cr.groups())
                assert first == start and last == min(start + length, total) - 1
                data = response.read(length + 1)
            assert len(data) == last - first + 1
            count += len(data)
            return data, total
        except (URLError, TimeoutError, ValueError, AssertionError) as exc:
            # Native GDAL callbacks and CI output receive no signed URI.
            raise UpstreamError("range_unavailable", getattr(exc, "code", None)) from None

    with patch("cog_access.public_byte_range", signed_range), open_bounded_cog(OPAQUE, BUDGET) as (raster, reader):
        assert raster.driver == "GTiff" and raster.crs.to_epsg() == 32643 and raster.res == (10.0, 10.0)
        assert raster.count == 1 and raster.dtypes == ("uint16",)
        x, y = transform("EPSG:4326", raster.crs, [LON], [LAT])
        row, col = raster.index(x[0], y[0])
        assert 2 <= row < raster.height - 2 and 2 <= col < raster.width - 2
        arr = raster.read(1, window=Window(col - 2, row - 2, 5, 5))
        center = raster.read(1, window=Window(col, row, 1, 1))
        assert arr.shape == (5, 5) and arr.min() > 0 and arr.max() > arr.min() and arr[2, 2] == center[0, 0]
        assert reader.total > 200_000_000 and count <= BUDGET
        print(json.dumps({"product": ID, "band": "B04", "grid_m": raster.res,
                          "window": [5, 5], "dtype": "uint16", "epsg": 32643,
                          "stored_dn_min": int(arr.min()), "stored_dn_max": int(arr.max()),
                          "center_stored_dn": int(center[0, 0]), "bytes_transferred": count,
                          "sha256_little_endian_dn": hashlib.sha256(np.asarray(arr, dtype="<u2").tobytes()).hexdigest()}))


async def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    server = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")], cwd=str(root), env=env)
    async with stdio_client(server) as (read, write), ClientSession(read, write) as mcp:
        await mcp.initialize()

        async def call(name, args):
            out = await asyncio.wait_for(mcp.call_tool(name, args), timeout=30)
            assert not out.isError
            return out.structuredContent

        hits = await call("search_earth_observations", {"source": SOURCE, "start": "2025-10-25", "end": "2025-10-25",
                          "west": 77.109, "south": 28.670, "east": 77.113, "north": 28.674, "max_cloud_percent": 100, "limit": 5})
        found, = [r for r in hits["results"] if r["product_id"] == ID]
        exact = await call("get_earth_imagery", {"source": SOURCE, "dataset_id": "sentinel-2-l2a", "product_id": ID})
        assert exact["status"] == "success"
        row = exact["product"]
        assert row["record_id"] == found["record_id"] and row["provider_route"] == "planetary_computer_sentinel2_stac"
        assert row["attribution"] == "Copernicus Sentinel data 2025"
        bands, = [a for a in row["assets"] if a["asset_id"] == "B04"]
        assert "cloud-optimized" in bands["media_type"]
        assert all(a["url"] is None for a in row["assets"]) and not exact["preview_urls"]

    verify_original(row["rights_reference"])


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as error:
        trace = error.__traceback__
        while trace and trace.tb_next:
            trace = trace.tb_next
        print(f"Planetary Computer check failed: {type(error).__name__}, line {trace.tb_lineno if trace else 'unknown'}", flush=True)
        raise SystemExit(1) from None
