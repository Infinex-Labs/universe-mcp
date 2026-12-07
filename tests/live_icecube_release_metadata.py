"""Opt-in two exact public IceCube data-release metadata checks, not file downloads."""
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
    proc=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(proc) as (r,w),ClientSession(r,w) as c:
        await c.initialize()

        async def call(tool,args):
            reply=await asyncio.wait_for(c.call_tool(tool,args),timeout=35)
            assert not reply.isError
            return reply.structuredContent

        for release,doi,k,year in (("dr2","MMIIZA",13597946,2022),
                                  ("point_source_2008_2018","VKL316",10218360,2018)):
            response=await call("search_particle_observations",{"release":release})
            assert response["status"]=="success",response
            row,=response["results"]
            assert row["product_id"]=="doi:10.7910/DVN/"+doi and row["coverage_years"]==[2008,year]
            assert row["licence"]=="CC0-1.0" and any("overlap" in s for s in response["warnings"])
            val=row["event_file"]
            assert val["directory"]=="events" and val["file_id"]==k and not val["original_verified"]
            stored=await call("get_data_product",{"record_id":row["record_id"]})
            assert stored["record"]["event_file"]["file_id"]==k
            print(json.dumps({"doi":row["product_id"],"version":row["release_version"],"event_file_id":k,
                              "original_filename":val["original_filename"],"original_verified":False}))


if __name__=="__main__":
    asyncio.run(main())
