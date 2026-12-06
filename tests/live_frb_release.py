"""Verify the 93 public pulse rows, digest-bound page, lookup and units over SDK stdio."""
import asyncio
import json
import os
from pathlib import Path
import re
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    process=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(process) as (reader,writer), ClientSession(reader,writer) as client:
        await client.initialize()
        async def call(name, args):
            reply = await asyncio.wait_for(client.call_tool(name,args),timeout=25)
            assert not reply.isError
            return reply.structuredContent
        name="get_frb121102_bursts"
        first=await call(name,{"limit":2})
        if first.get("status")!="success":
            print(json.dumps({"scenario":"frb121102_released_table","status":"pending","response":first}),flush=True)
            return 1
        digest=first["catalogue_sha256"]
        assert re.fullmatch("[a-f0-9]{64}",digest)
        assert first["catalogue_rows"]==first["matched_rows"]==93
        assert first["doi"]=="10.3847/1538-4357/aadf31"
        assert first["license_url"].endswith("/by/4.0/")
        assert first["units"]["fluence_jy_microsecond"]=="Jy us"
        assert first["results"][0]["barycentric_mjd"]=="57991.4099040440414683"
        assert first["results"][0]["peak_frequency_ghz"]==7.015625
        second=await call(name,{"limit":2,"after_burst_index":first["next_after_burst_index"],"catalogue_sha256":digest})
        assert [r["burst_index"] for r in first["results"]+second["results"]]==[1,2,3,4]
        rec=await call("get_data_product",{"record_id":second["results"][0]["record_id"]})
        assert rec["record"]["catalogue_sha256"]==digest and rec["record"]["burst_index"]==3
        filt=await call(name,{"min_peak_frequency_ghz":7.5,"limit":25})
        assert 0<filt["matched_rows"]<93 and all(r["peak_frequency_ghz"]>=7.5 for r in filt["results"])
        print(json.dumps({"scenario":"frb121102_released_table","status":"verified","rows":93,
                          "asset_sha256":digest,"catalogue_source_url":first["catalogue_source_url"],
                          "doi":first["doi"],"license_url":first["license_url"],"verified_pages":[[1,2],[3,4]],
                          "peak_at_least_7_5ghz":filt["matched_rows"],"first_barycentric_mjd":first["results"][0]["barycentric_mjd"],
                          "scope":"one published Green Bank observing session; not raw filterbank or general radio archive"}),flush=True)
    return 0


if __name__=="__main__":
    sys.exit(asyncio.run(main()))
