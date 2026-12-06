"""NASA historical geographic WMTS tile through MCP, compared to the KVP route."""
import asyncio
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from PIL import Image
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

WMTS="https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/wmts.cgi"
DAY="2012-07-09"


def independently_retrieve(layer):
    url=WMTS+"?"+urlencode({"SERVICE":"WMTS","REQUEST":"GetTile","VERSION":"1.0.0",
                             "LAYER":layer,"STYLE":"default","FORMAT":"image/jpeg","TIME":DAY,
                             "TILEMATRIXSET":"250m","TILEMATRIX":6,"TILEROW":13,"TILECOL":36})
    with urlopen(Request(url,headers={"Accept-Encoding":"identity","User-Agent":"UniverseMCP/0.3"}),timeout=23) as f:
        assert f.status==200 and f.geturl()==url
        tile=f.read(700_001)
    assert len(tile)<=700_000
    with Image.open(io.BytesIO(tile),formats=("JPEG",)) as im:
        assert im.size==(512,512) and im.mode=="RGB"
        im.load()
    return tile


async def main():
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    process=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],env=env,cwd=str(root))
    async with stdio_client(process) as (r,w),ClientSession(r,w) as client:
        await client.initialize()
        for sensor in ("terra","aqua"):
            layer=f"MODIS_{sensor.title()}_CorrectedReflectance_TrueColor"
            d=(await asyncio.wait_for(client.call_tool("get_gibs_tile",{
                "day":DAY,"row":13,"col":36,"zoom":6,"sensor":sensor,"verify_bytes":True}),timeout=40)).structuredContent
            if not d or d.get("status")!="success":
                print(json.dumps({"status":"pending","response":d}),flush=True)
                return 1
            item,=d["results"]
            assert item["dataset_id"]==layer and item["requested_tile_date"]==DAY
            assert item["day_advertised"] and item["tile_bytes_verified"] and item["product_kind"]=="rendered"
            assert item["wmts_crs"]=="urn:ogc:def:crs:OGC:1.3:CRS84"
            assert (item["matrix_width"],item["matrix_height"])==(80,40)
            assert item["nominal_earth_bbox_deg"]==[-18,27,-13.5,31.5]
            reference=await asyncio.to_thread(independently_retrieve,layer)
            assert hashlib.sha256(reference).hexdigest()==item["native_jpeg_sha256"] and len(reference)==item["tile_byte_length"]
            stored=(await client.call_tool("get_data_product",{"record_id":item["record_id"]})).structuredContent
            assert stored["record"]["native_jpeg_sha256"]==item["native_jpeg_sha256"]
            assert stored["record"]["layer_attribution_url"]==item["layer_attribution_url"]
            assert item["provider_route"]=="modis_truecolor_wmts"
            print(json.dumps({"status":"verified","independent_kvp_sha256_matches":True,"sensor":sensor,**item}),flush=True)
        access=(await client.call_tool("get_source_access",{"source":"nasa_gibs","operation":"download"})).structuredContent
        assert access["status"]=="no_user_credential_required" and access["adapter_state"]=="implemented_public"
        gap=(await client.call_tool("get_gibs_tile",{"day":"2000-04-26","row":13,"col":36,"zoom":6,
                                                     "sensor":"terra","verify_bytes":True})).structuredContent
        assert gap["status"]=="date_not_advertised" and not gap["results"]
        print(json.dumps({"status":"verified","historical_gap_rejected":True,"sensor":"terra","gap_day":"2000-04-26"}),flush=True)
    return 0


if __name__=="__main__":
    sys.exit(asyncio.run(main()))
