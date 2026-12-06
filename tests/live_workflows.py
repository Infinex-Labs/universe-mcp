"""Bounded live release checks. No credentialed providers or deployment assumed."""
import asyncio
from datetime import date,timedelta,timezone
import json
import os
from pathlib import Path
import sys
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

def value(r):
    if r.isError:return {"status":"mcp_error","warnings":["Tool failed schema or execution validation"]}
    return r.structuredContent or json.loads(r.content[0].text)

def cases():
    return [
      ("delhi_sentinel", "search_earth_observations", {"west":77.1,"south":28.55,"east":77.3,"north":28.75,"start":"2025-01-01","end":"2025-01-31","limit":1}),
      ("andromeda","search_astronomical_objects",{"name":"M31","limit":1}),
      ("exoplanets","search_exoplanets",{"max_distance_pc":20,"limit":2}),
      ("tess_candidate_status","search_exoplanets",{"max_distance_pc":150,"limit":2,"population":"tess_candidates"}),
      ("mars","get_planetary_data",{"body":"mars","limit":1}),
      ("pds_collections","search_pds_collections",{"limit":1}),
      ("pds_insight_exact","get_planetary_data",{"product_id":"urn:nasa:pds:insight_rad:data_raw:hp3_rad_raw_00004_20181130_085325"}),
      ("moon_trek_bytes","get_moon_trek_tile",{"verify_bytes":True}),
      ("solar_activity","get_solar_activity",{"start":"2024-05-10","end":"2024-05-10","limit":1}),
      ("space_weather_observation", "get_space_weather",{"kind":"observed","limit":2}),
      ("space_weather_forecast", "get_space_weather",{"kind":"predicted","limit":2}),
      ("gravitational_wave_event","search_gravitational_waves",{"event":"GW150914"}),
      ("gravitational_wave_observed_strain","analyze_gravitational_wave_event",{"detector":"H1","seconds":4}),
      ("calibrated_spectrum","analyze_public_spectrum",{}),
      ("papers","search_research_papers",{"query":"Andromeda galaxy photometry","limit":1}),
      ("published_doi","search_research_papers",{"provider":"crossref","doi":"10.1103/PhysRevLett.116.061102","limit":1}),
      ("released_mission","search_space_biology",{"mission":"SpaceX-8"}),
      ("released_particles","search_particle_observations",{"provider":"icecube"})
    ]
async def main():
    root=Path(__file__).resolve().parents[1]
    include=set(sys.argv[1:])
    env={k:v for k,v in os.environ.items() if k.upper() in {"HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR","UNIVERSE_UPSTREAM_CONTACT"}}
    proc=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(proc) as (reader,writer):
        async with ClientSession(reader,writer) as client:
            await client.initialize()
            for key,tool,args in cases():
                if include and key not in include:continue
                try:
                    reply=await asyncio.wait_for(client.call_tool(tool,args),timeout=40)
                    row=value(reply)
                    data=row.get("results") or row.get("items")
                    x={"scenario":key,"tool":tool,"status":row.get("status"),
                       "sources":row.get("source"),"count":len(data) if isinstance(data,list) else None,
                       "warnings":row.get("warnings"),"artifact":bool(row.get("analysis",{}).get("artifact")),
                       "asset_count":len(data[0].get("assets", [])) if isinstance(data,list) and data and isinstance(data[0],dict) else None,
                       "tile_bytes_verified":data[0].get("tile_bytes_verified") if isinstance(data,list) and data and isinstance(data[0],dict) else None,
                       "first_product":data[0].get("product_id") if isinstance(data,list) and data and isinstance(data[0],dict) else None}
                    print(json.dumps(x,ensure_ascii=False),flush=True)
                except (asyncio.TimeoutError,ValueError,TypeError) as e:
                    print(json.dumps({"scenario":key,"status":type(e).__name__}),flush=True)
if __name__=="__main__":asyncio.run(main())
