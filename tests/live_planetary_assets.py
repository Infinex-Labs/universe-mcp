"""Representative NASA lunar rendered JPEG and USGS Mars source COG window."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main(local):
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    p=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(p) as (r,w),ClientSession(r,w) as c:
        await c.initialize()
        async def call(name,args):
            out=await asyncio.wait_for(c.call_tool(name,args),70)
            a=out.structuredContent
            assert not out.isError and a["status"]=="success",a
            return a
        lunar=(await call("get_moon_trek_tile",{"zoom":3,"row":4,"col":7}))["results"][0]
        assert lunar["lunar_bounds_lonlat_deg"]==[-22.5,-22.5,0.,0.]
        assert lunar["native_jpeg_sha256"]==hashlib.sha256((local/"lunar.jpg").read_bytes()).hexdigest()
        assert lunar["native_capabilities_sha256"]==hashlib.sha256((local/"moon.xml").read_bytes()).hexdigest()
        assert lunar["product_kind"]=="rendered" and lunar["width_pixels"]==lunar["height_pixels"]==256
        x=await call("get_data_product",{"record_id":lunar["record_id"]})
        assert x["record"]["native_jpeg_sha256"]==lunar["native_jpeg_sha256"]
        print(json.dumps({"scenario":"moon_trek_native_wac_rendered","status":"verified",
                          "native_jpeg_sha256":lunar["native_jpeg_sha256"],"official_tile":lunar["source_url"],
                          "native_capabilities_sha256":lunar["native_capabilities_sha256"],"bounds_lunar":lunar["lunar_bounds_lonlat_deg"],
                          "image_dimensions":[256,256],"rendered_not_radiance":True}),flush=True)
        mars=(await call("get_hirise_ard_sample",{"item_id":"ESP_094199_1825_RED","side":4}))["results"][0]
        assert mars["source_asset_bytes"]==526384225 and mars["ranged_bytes_read"]<=3_145_728
        assert mars["native_shape_rows_columns"]==[39562,13990] and mars["license"]=="CC0-1.0"
        assert all(type(v) is int and 0<v<65536 for line in mars["native_values_dn"] for v in line)
        x=await call("get_data_product",{"record_id":mars["record_id"]})
        assert x["record"]["source_record_sha256"]==mars["source_record_sha256"]
        print(json.dumps({"scenario":"hirise_ard_public_mars_cog_pixels","status":"verified","asset_url":mars["asset_url"],
                          "item":mars["item_id"],"row":mars["row"],"col":mars["col"],"sample_sha256":mars["sample_sha256"],
                          "native_values_dn":mars["native_values_dn"],"source_asset_bytes":mars["source_asset_bytes"],
                          "ranged_bytes_read":mars["ranged_bytes_read"],"license":mars["license"],"not_elevation":True}),flush=True)

if __name__=="__main__":
    asyncio.run(main(Path(sys.argv[1])))
