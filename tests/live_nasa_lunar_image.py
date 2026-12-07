"""Opt-in check for one NASA original image and separate asset manifest."""
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from urllib.request import HTTPRedirectHandler, Request, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ID = "as11-40-5903"
ORIGINAL = f"https://images-assets.nasa.gov/image/{ID}/{ID}~orig.jpg"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url, cap):
    req = Request(url, headers={"Accept-Encoding": "identity"})
    with build_opener(NoRedirect()).open(req, timeout=20) as res:
        assert res.status == 200 and res.geturl() == url
        wire = res.read(cap + 1)
    assert 0 < len(wire) <= cap
    return wire


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE",
        "SSL_CERT_DIR", "UNIVERSE_DATA_DIR",
    }}
    p = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")], cwd=str(root), env=env)
    async with stdio_client(p) as (r, w), ClientSession(r, w) as client:
        await client.initialize()

        async def call(n, args):
            out = await asyncio.wait_for(client.call_tool(n, args), timeout=45)
            assert not out.isError, n
            return out.structuredContent

        response = await call("get_nasa_image", {"query": ID.upper(), "verify_original": True})
        assert response["status"] == "success", response
        row, = response["results"]
        assert row["product_id"] == ID and row["original_url"] == ORIGINAL and row["original_verified"]
        assert (row["width"], row["height"], row["mime_type"]) == (5189, 5067, "image/jpeg")
        assert row["product_kind"] == "historical_photo_scan" and row["captured_on"] == "1969-07-20"
        saved = await call("get_data_product", {"record_id": row["record_id"]})
        assert saved["record"]["original_sha256"] == row["original_sha256"]

    manifest = json.loads(fetch("https://images-api.nasa.gov/asset/" + ID, 100_000))
    entries = manifest["collection"]["items"]
    # The official asset API lists historical HTTP links; never request them over HTTP.
    assert ORIGINAL.replace("https://", "http://", 1) in {entry["href"] for entry in entries}
    wire = fetch(ORIGINAL, 5_000_000)
    assert len(wire) == row["original_bytes"]
    assert sha256(wire).hexdigest() == row["original_sha256"]
    print(json.dumps({"image_id": ID, "bytes": len(wire), "sha256": row["original_sha256"],
                      "dimensions": [row["width"], row["height"]], "native_bytes_match": True}))


if __name__ == "__main__":
    asyncio.run(main())
