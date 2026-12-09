"""Exercise the protocol over a real stdio MCP client/server connection."""
import asyncio
import json
import os
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

def payload(result):
    if result.structuredContent:
        return result.structuredContent.get("result",result.structuredContent)
    return json.loads(result.content[0].text)

async def run(live=False):
    root=Path(__file__).resolve().parents[1]
    proc=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),
        env={k:v for k,v in os.environ.items() if k.upper() in {"HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR"}})
    async with stdio_client(proc) as (reader,writer):
        async with ClientSession(reader,writer) as session:
            await session.initialize()
            tools=(await session.list_tools()).tools
            names={x.name for x in tools}
            assert names.issuperset({"discover_datasets","get_source_status","search_earth_observations","search_exoplanets","get_source_access","search_active_fires","search_noaa_cdo_daily","analyze_spectrum","get_planetary_data","search_research_papers","find_paper_datasets","search_jaxa_collections","search_pds_collections","get_insight_rad_record","search_eumetsat_products","get_eumetsat_product"}),names
            result=await session.call_tool("discover_datasets",{"limit":2})
            assert not result.isError and len(payload(result)["results"])==2,result
            result=await session.call_tool("search_earth_observations",{
                "west":180, "south":28.55, "east":77.30,"north":28.75, "start":"2025-10-01","end":"2025-10-31"})
            assert result.isError
            report=await session.call_tool("get_source_access",{"source":"copernicus","operation":"download"})
            assert payload(report)["status"]=="sign_in_required"
            report=await session.call_tool("search_active_fires",{"west":77.10,"south":28.55,"east":77.30,"north":28.75})
            assert payload(report)["status"]=="credential_required" and payload(report)["access"]["credential_name"]=="FIRMS MAP_KEY"
            archive=await session.call_tool("get_archive_access",{"source":"esasky","operation":"search"})
            status=payload(archive)
            assert not archive.isError and status["status"]=="source_verification_pending"
            assert {r["source"] for r in status["suggested_alternatives"]}=={"mast","irsa"}
            response=await session.call_tool("calculate_redshift_distance",{"redshift":[0,0.1]})
            assert payload(response)["status"]=="success",response
            assert 460<payload(response)["results"]["luminosity_distance_mpc"][1]<490,response
            response=await session.call_tool("plot_scientific_data",{"x":[0,1,2],"y":[0,1,0],"x_unit":"s","y_unit":"Jy"})
            artifact=payload(response)["analysis"]["artifact"]["uri"]
            from pydantic import AnyUrl
            contents=await session.read_resource(AnyUrl(artifact))
            assert contents.contents,response
            print("MCP handshake, invalid AOI, credential handling, science worker and resource retrieval: pass")
            if live:
                cases={
                    "search_earth_observations":{"west":77.10,"south":28.55,"east":77.30,"north":28.75,
                                               "start":"2025-10-01","end":"2025-10-31","limit":2},
                    "search_exoplanets":{"max_distance_pc":10,"limit":2}}
                out={}
                for name,args in cases.items():
                    res=await session.call_tool(name,args)
                    out[name]=payload(res) if not res.isError else {"protocol_error":True,"message":res.content[0].text}
                print(json.dumps(out,indent=2))
if __name__=="__main__":
    asyncio.run(run("--live" in sys.argv))
