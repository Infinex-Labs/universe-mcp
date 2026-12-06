"""Public EUMETSAT search-to-exact-record live check over actual MCP stdio."""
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
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR"}}
    proc=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(proc) as (r,w):
        async with ClientSession(r,w) as client:
            await client.initialize()
            async def call(tool,args):
                reply=await asyncio.wait_for(client.call_tool(tool,args),timeout=25)
                assert not reply.isError,reply
                return reply.structuredContent
            coll="EO:EUM:DAT:0411"
            collection=await call("get_eumetsat_collection",{"collection_id":coll})
            assert collection["status"]=="success" and "SLSTR" in collection["results"][0]["title"],collection
            query={"collection_id":coll,"start":"2025-10-21T00:00:00Z","end":"2025-10-21T01:00:00Z","limit":2}
            observations=await call("search_eumetsat_products",query)
            assert observations["status"] in {"success","partial"} and observations["results"],observations
            first=observations["results"][0]
            assert observations["next_start_index"]==2
            second=await call("search_eumetsat_products",{**query,"start_index":observations["next_start_index"]})
            assert second["status"] in {"success","partial"} and second["results"],second
            assert not ({x["product_id"] for x in observations["results"]}&{x["product_id"] for x in second["results"]})
            exact=await call("get_eumetsat_product",{"collection_id":coll,"product_id":first["product_id"]})
            assert exact["status"]=="success",exact
            row=exact["results"][0]
            assert row["dataset_id"]==coll and row["record_id"]==first["record_id"] and row["instrument"]=="SLSTR"
            assert exact["product_access"]["status"]=="sign_in_required"
            print(json.dumps({"check":"eumetsat_public_product_search_and_exact_metadata","status":"verified",
                              "product_id":row["product_id"],"source_url":row["source_url"],"collection_title":collection["results"][0]["title"],
                              "observed_at":row["observed_at"],"platform":row["platform"],
                              "instrument":row["instrument"],"sample_count":len(observations["results"]),
                              "next_start_index":observations["next_start_index"],"nonoverlapping_second_page":True,"not_verified":["download","scientific bytes","reuse rights"]}))


if __name__=="__main__":
    asyncio.run(main())
