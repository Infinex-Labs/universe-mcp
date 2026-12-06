"""Compare real MCP WMAP native samples to independent official mirror bytes."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
from urllib.request import Request, urlopen

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT=Path(__file__).resolve().parents[1]
MIRROR=("https://nasa-lambda.s3.us-east-1.amazonaws.com/wmap/dr5/dfp/ilc/"
        "wmap_ilc_9yr_v5.fits")
EXPECTED_BYTES=25_174_080


def mirror_range(start,count):
    r=Request(MIRROR,headers={"Range":f"bytes={start}-{start+count-1}","Accept-Encoding":"identity"})
    with urlopen(r,timeout=20) as resp:
        assert resp.geturl()==MIRROR and resp.status==206
        assert resp.headers.get("Content-Range")==f"bytes {start}-{start+count-1}/{EXPECTED_BYTES}"
        data=resp.read(count+1)
    assert len(data)==count
    return data


async def main():
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    process=StdioServerParameters(command=sys.executable,args=[str(ROOT/"server.py")],env=env,cwd=str(ROOT))
    async with stdio_client(process) as (reader,writer), ClientSession(reader,writer) as client:
        await client.initialize()
        tools=(await client.list_tools()).tools
        assert any(t.name=="get_wmap_ilc_sample" for t in tools)
        result=await asyncio.wait_for(client.call_tool("get_wmap_ilc_sample",{
            "pixel_start":1_874_280,"pixel_count":8}),timeout=50)
        d=result.structuredContent or {}
        if d.get("status")!="success":
            print(json.dumps({"status":"pending","response":d}),flush=True)
            return 1
        item,=d["results"]
        assert (item["nside"],item["ordering"],item["sky_frame"],item["total_pixels"])==(512,"NESTED","Galactic",3_145_728)
        assert item["asset_bytes"]==EXPECTED_BYTES and item["archive_mirror_url"]==MIRROR
        assert (item["sample_offset_bytes"],item["sample_size_bytes"])==(15_000_000,64)
        header,rows=await asyncio.gather(asyncio.to_thread(mirror_range,0,5760),
                                         asyncio.to_thread(mirror_range,15_000_000,64))
        assert item["header_sha256"]==hashlib.sha256(header).hexdigest()
        assert item["sample_sha256"]==hashlib.sha256(rows).hexdigest()
        reference=list(struct.iter_unpack(">ff",rows))
        assert all(n==1 for _,n in reference) and reference[0][0]==0.21896547079086304
        assert item["sampled_pixels"]==[
            {"pixel_index":1_874_280+i,"temperature_mk_thermodynamic":t} for i,(t,_) in enumerate(reference)]
        rec=(await client.call_tool("get_data_product",{"record_id":item["record_id"]})).structuredContent
        assert rec["status"]=="success" and rec["record"]["source_url"]==item["source_url"]
        assert "sampled_pixels" not in rec["record"]
        print(json.dumps({"status":"verified","scenario":"wmap_dr5_native_ilc","mirror_header_and_rows_identical":True,"registered_tools":len(tools),**item}),flush=True)
    return 0


if __name__=="__main__":
    sys.exit(asyncio.run(main()))
