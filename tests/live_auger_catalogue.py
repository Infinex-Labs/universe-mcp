"""Verify official SD and grouped hybrid data through MCP with original hashes."""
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
    async with stdio_client(p) as (reader,writer), ClientSession(reader,writer) as client:
        await client.initialize()
        async def call(name,args):
            response=await asyncio.wait_for(client.call_tool(name,args),timeout=32)
            assert not response.isError
            out=response.structuredContent
            assert out["status"]=="success",out
            return out
        discovery=await call("discover_datasets",{"keywords":"pierre_auger"})
        assert discovery["results"][0]["required_by_prd"] is False
        provider=await call("get_source_status",{"source":"pierre_auger"})
        assert provider["integration"]["stage"]=="verified_public_subset"
        name="get_auger_phase1_showers"
        exact=await call(name,{"event_id":"PAO100815","limit":2})
        assert exact["catalogue_events"]==109 and exact["catalogue_hybrid_events"]==10 and exact["matched_events"]==1
        e=exact["results"][0]
        assert e["surface_reconstruction"]["energy_eev"]==82
        assert e["utc_unix_seconds"]==1281849423 and e["declination_deg"]==17.8
        assert [x["fluorescence_site"] for x in e["fluorescence_reconstructions"]]==[1,2,3,4]
        assert e["fluorescence_reconstructions"][2]["xmax_g_cm2"]==753.4
        record=await call("get_data_product",{"record_id":e["record_id"]})
        assert len(record["record"]["fluorescence_reconstructions"])==4
        first=await call(name,{"min_surface_energy_eev":100,"limit":2})
        two=await call(name,{"min_surface_energy_eev":100,"limit":2,"after_event_id":first["next_after_event_id"],
                             "catalogue_sha256":first["catalogue_sha256"]})
        ids=[r["event_id"] for r in first["results"]+two["results"]]
        assert ids==sorted(set(ids)) and len(ids)==4
        assert all(row["surface_reconstruction"]["energy_eev"]>=100 for row in first["results"]+two["results"])
        print(json.dumps({"scenario":"auger_phase_i_showers","status":"verified","scope":"109 surface events and 10 hybrid events",
                          "hashes":exact["native_asset_sha256"],"exact_event":e["event_id"],"four_sites_one_event":True,
                          "filtered_ids":ids,"doi":exact["publication_doi"],"rights_reference":exact["rights_reference"]}),flush=True)
    return 0


if __name__=="__main__":
    sys.exit(asyncio.run(main()))
