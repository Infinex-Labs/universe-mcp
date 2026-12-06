"""Exercise the actual HEASARC IceCube and repaired observation routes over stdio."""
import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {"HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY",
                                                            "SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    p=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(p) as (r,w), ClientSession(r,w) as c:
        await c.initialize()
        async def call(name, args):
            reply=await asyncio.wait_for(c.call_tool(name,args),timeout=25)
            assert not reply.isError, reply
            assert reply.structuredContent["status"]=="success", reply.structuredContent
            return reply.structuredContent
        tool="search_icecube_track_candidates"
        q={"ra_deg":40.6696,"dec_deg":-.0133,"radius_deg":.25,"limit":2}
        first=await call(tool,q)
        nxt=await call(tool,{**q,"after_event_number":first["next_after_event_number"]})
        ids=[o["event_number_heasarc"] for o in first["results"]+nxt["results"]]
        assert len(ids)==4 and ids==sorted(set(ids))
        row=first["results"][0]
        assert row["event_number_heasarc"]==55507 and row["cone_separation_deg"]<.25
        assert row["reconstructed_muon_energy_gev"]==1412.53754462275 and row["angular_error_radius_deg"]==.52
        record=await call("get_data_product",{"record_id":row["record_id"]})
        assert record["record"]["event_number_heasarc"]==55507
        print(json.dumps({"scenario":"icecube_heasarc_candidates","status":"verified","event_numbers":ids,
                          "first_row":row,"query_response_sha256":first["query_response_sha256"]}),flush=True)
        for catalogue in ("heasarc_chandra","heasarc_xmm"):
            ans=await call("query_scientific_catalogue",{"catalogue":catalogue,"ra_deg":83.6331,"dec_deg":22.0145,
                                                       "radius_deg":.2,"limit":2})
            assert len(ans["results"])==2 and all(x["native"]["obsid"].isdigit() for x in ans["results"])
            print(json.dumps({"scenario":catalogue,"status":"verified","rows":[x["native"] for x in ans["results"]]}),flush=True)
    return 0


if __name__=="__main__":
    sys.exit(asyncio.run(main()))
