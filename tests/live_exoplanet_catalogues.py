"""Verify both public TAP native table subsets via the SDK and direct CSV."""
import asyncio
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import urlopen
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    p=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(p) as (r,w), ClientSession(r,w) as client:
        await client.initialize()
        async def call(name,args):
            response=await asyncio.wait_for(client.call_tool(name,args),35)
            data=response.structuredContent
            assert not response.isError and data["status"]=="success",response
            return data
        for mode,table,key,distance in (("confirmed","pscomppars","pl_name",20),("tess_candidates","toi","toi",150)):
            doc=await call("search_exoplanets",{"population":mode,"max_distance_pc":distance,"limit":3})
            rs=doc["results"]
            assert len(rs)==3 and all(x["dataset_id"]==table for x in rs)
            assert all((x["native"]["tfopwg_disp"] in ("PC","APC") and x["planet_status"]=="candidate") if mode=="tess_candidates" else
                       (x["planet_status"]=="confirmed" and any(x["parameter_references"].values())) for x in rs)
            u="https://exoplanetarchive.ipac.caltech.edu/TAP/sync?"+urlencode({"query":doc["query"],"format":"csv"})
            with urlopen(u,timeout=20) as f:
                raw=f.read(100_001)
            assert 1<len(raw)<=100_000
            native=list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))
            assert [n[key] for n in native]==[x["product_id"] for x in rs]
            for expected,out in zip(native,rs):
                for field,val in out["native"].items():
                    if val is None:
                        assert expected[field]=="",(field,val,expected[field])
                    elif type(val) in (int,float):
                        assert float(expected[field])==val
                    else:
                        assert val==expected[field]
                stored=await call("get_data_product",{"record_id":out["record_id"]})
                assert stored["record"]["record_revision_sha256"]==out["record_revision_sha256"]
            print(json.dumps({"scenario":"nasa_exoplanet_archive_native_table","status":"verified","table":table,"population":mode,
                              "product_ids":[x["product_id"] for x in rs],"rows":len(rs),"native_csv_sha256":hashlib.sha256(raw).hexdigest(),
                              "references":rs[0]["parameter_references"],"acknowledgement":doc["acknowledgement_reference"]}),flush=True)
if __name__=="__main__":
    asyncio.run(main())
