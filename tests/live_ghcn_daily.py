"""Test domestic GHCN daily rows over MCP against NOAA's separate fixed-width archive."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

STATION="USW00094728"
KEYS=("TMAX","TMIN","PRCP")

async def main(sfile):
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    params=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    assert sfile.stat().st_size<15_000_000
    native=sfile.read_bytes()
    targets={ln[17:21].decode():ln for ln in native.splitlines() if ln.startswith((STATION+"202401").encode())}
    async with stdio_client(params) as (r,w), ClientSession(r,w) as c:
        await c.initialize()
        async def call(name, args, status="success"):
            response=await asyncio.wait_for(c.call_tool(name,args),36)
            assert not response.isError and response.structuredContent["status"]==status,response
            return response.structuredContent
        query={"station":STATION,"start":"2024-01-14","end":"2024-01-17"}
        doc=await call("search_noaa_climate",query)
        assert len(doc["results"])==4
        matches=0
        for row in doc["results"]:
            day=int(row["observation_date"][-2:])
            for k in KEYS:
                ln=targets[k]
                assert len(ln)==269, len(ln)
                i=21+(day-1)*8
                value,m,q,s=int(ln[i:i+5]),*(chr(x).strip() or None for x in ln[i+5:i+8])
                flags=row["quality_attributes"][k]
                assert float(row["native"][k])==value/10.,(day,k,row,value)
                assert (flags["measurement_flag"],flags["quality_flag"],flags["source_flag"])==(m,q,s)
                matches+=1
        trace=doc["results"][0]["quality_attributes"]["PRCP"]
        assert trace["is_trace"] and trace["observation_time_code"]=="2400"
        ref=doc["results"][0]["record_id"]
        stored=await call("get_data_product",{"record_id":ref})
        assert stored["record"]["quality_attributes"]["PRCP"]==trace
        restricted=await call("search_noaa_climate",query|{"station":"IN024140300"},"rights_restricted")
        assert restricted["results"]==[]
        print(json.dumps({"scenario":"noaa_ghcnd_central_park","status":"verified","station":STATION,
                         "metric_fields_matched_to_original_native_file":matches,"trace_preserved":trace["is_trace"],
                         "native_station_file_sha256":hashlib.sha256(native).hexdigest(),
                         "query_response_sha256":doc["query_response_sha256"],"dataset_doi":doc["results"][0]["dataset_doi"],
                         "non_us_link_out":True,"local_cdo_live":False}))

if __name__=="__main__":
    asyncio.run(main(Path(sys.argv[1])))
