"""Run bounded actual ACE HAPI original science observations through stdio MCP."""
import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    p=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(p) as (r,w), ClientSession(r,w) as c:
        await c.initialize()
        async def call(name,args,status="success"):
            m=await asyncio.wait_for(c.call_tool(name,args),timeout=35)
            assert not m.isError and m.structuredContent["status"]==status,m
            return m.structuredContent
        tool="get_space_plasma_timeseries"
        result=await call(tool,{"start":"2009-06-01T05:30:00+05:30","end":"2009-06-01T00:01:00Z","include_gse_vector":True})
        row=result["results"][0]
        assert [s["observed_at"][17:19] for s in row["samples"]]==["09","25","41","57"]
        assert row["samples"][0]["magnitude"]==3.474 and row["samples"][0]["gse_xyz_nt"]==[-0.265,2.485,-2.410]
        assert row["dataset_doi"]=="10.48322/e0dc-0h53" and row["measured_units"]=="nT" and row["vector_frame"]=="GSE"
        stored=await call("get_data_product",{"record_id":row["record_id"]})
        assert stored["record"]["samples"]==row["samples"]
        print(json.dumps({"scenario":"ace_mag_observations","status":"verified","source":"spdf","data":row["samples"],
                          "response_sha256":result["query_response_sha256"],"doi":row["dataset_doi"],"record_lookup":True}),flush=True)
        empty=await call(tool,{"start":"2019-06-01T00:00:00Z","end":"2019-06-01T00:00:01Z"},"empty")
        assert empty["hapi_status_code"]==1201 and empty["provider_sample_count"]==0
        print(json.dumps({"scenario":"ace_mag_empty_window","status":"verified","hapi_status":1201,
                          "response_sha256":empty["query_response_sha256"]}),flush=True)
    return 0

if __name__=="__main__":
    sys.exit(asyncio.run(main()))
