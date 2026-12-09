"""Public AIA 335 metadata and browse bytes: MCP v2 vs independent official v1."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree.ElementTree import fromstring

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

DOC="https://sdo.gsfc.nasa.gov/data/rules.php"
BASE="https://api.helioviewer.org/"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None


def fetch(url,params,cap):
    if params:
        url+="?"+urlencode(params)
    with build_opener(NoRedirect()).open(Request(url,headers={"Accept-Encoding":"identity"}),timeout=24) as r:
        assert r.status==200 and r.geturl()==url
        x=r.read(cap+1)
    assert 0<len(x)<=cap
    return x


async def main():
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    p=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(p) as (r,w),ClientSession(r,w) as c:
        await c.initialize()
        async def call(n,args):
            out=await asyncio.wait_for(c.call_tool(n,args),timeout=60)
            assert not out.isError,n
            return out.structuredContent
        a=await call("get_sdo_observation",{"when":"2014-01-01T23:59:59Z","max_delta_seconds":8,"verify_browse":True})
        assert a["status"]=="success",a
        b,=a["results"]
        assert b["observation_id"]=="32271665" and b["offset_seconds"]==3.62 and b["observed_at"]=="2014-01-02T00:00:02.620000Z"
        assert b["product_kind"]=="rendered_browse" and b["browse_verified"] and not b["calibrated_fits_retrieved"]
        ref=await call("get_data_product",{"record_id":b["record_id"]})
        assert ref["record"]["browse_sha256"]==b["browse_sha256"]
        outside=await call("get_sdo_observation",{"when":"2014-01-01T23:59:59Z","max_delta_seconds":2})
        assert outside["status"]=="empty" and outside["results"]==[]
        jpg,head,rights=await asyncio.gather(
            asyncio.to_thread(fetch,BASE+"v1/getJP2Image/",{"date":"2014-01-02T00:00:02Z","sourceId":14},9_000_000),
            asyncio.to_thread(fetch,BASE+"v2/getJP2Header/",{"id":b["observation_id"]},32000),
            asyncio.to_thread(fetch,DOC,{},250000))
        assert hashlib.sha256(jpg).hexdigest()==b["browse_sha256"] and len(jpg)==b["browse_bytes"]
        assert hashlib.sha256(head).hexdigest()==b["header_sha256"]
        fit=fromstring(head)
        assert fit.findtext("./fits/WAVELNTH")=="335" and fit.findtext("./fits/DATE-OBS")=="2014-01-02T00:00:02.62"
        assert b["rights_reference"]==DOC and b["attribution"].encode() in rights and b"not intended for science analysis" in rights
        print(json.dumps({"status":"verified","portal_id":b["observation_id"],"observed_at":b["observed_at"],"offset_seconds":b["offset_seconds"],
                          "size":[b["width_pixels"],b["height_pixels"]],"bytes":b["browse_bytes"],"sha256":b["browse_sha256"],
                          "separate_v1_wire_bytes_and_v2_header_match":True,"tolerance_rejected":True,"rights":DOC,
                          "scope":"Helioviewer AIA 335 browse, no calibrated FITS or scientific flux values"}),flush=True)
if __name__=="__main__":
    asyncio.run(main())
