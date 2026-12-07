"""Opt-in EUMETSAT v2 metadata and anonymous download boundary check."""
import asyncio
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, build_opener

NATIVE_ID = "S3B_SL_1_RBT____20251021T005919_20251021T010219_20251022T050738_0179_112_230_5580_MAR_O_NT_004.SEN3"


def check_download_boundary(collection):
    from verify import NoRedirect

    url = ("https://api.eumetsat.int/data/download/2.0.0/collections/"
           + quote(collection, safe="") + "/products/" + quote(NATIVE_ID, safe=""))
    request = Request(url, headers={"Range": "bytes=0-0"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=18):
            raise AssertionError("The anonymous Download API did not deny access; no bytes read")
    except HTTPError as error:
        with error:
            assert error.code == 401, error.code
            body = json.loads(error.read(4096))
            assert body["type"] == "ExceptionReport"
            assert any(e.get("exceptionText") == "Missing user token" for e in body["exceptions"])
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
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
            historical=await call("get_eumetsat_product",{"collection_id":coll,"product_id":NATIVE_ID})
            assert historical["status"]=="success" and historical["results"][0]["product_id"]==NATIVE_ID
            assert historical["results"][0]["platform"]=="Sentinel-3B"
            assert historical["results"][0]["instrument"]=="SLSTR"
            assert "/data/browse/2.0.0/" in historical["results"][0]["source_url"]
            assert historical["product_access"]["status"]=="sign_in_required"
            assert exact["status"]=="success",exact
            row=exact["results"][0]
            assert row["dataset_id"]==coll and row["record_id"]==first["record_id"] and row["instrument"]=="SLSTR"
            assert exact["product_access"]["status"]=="sign_in_required"
            print(json.dumps({"check":"eumetsat_public_product_search_and_exact_metadata","status":"verified",
                              "product_id":row["product_id"],"source_url":row["source_url"],"collection_title":collection["results"][0]["title"],
                              "observed_at":row["observed_at"],"platform":row["platform"],
                              "instrument":row["instrument"],"sample_count":len(observations["results"]),
                              "next_start_index":observations["next_start_index"],"nonoverlapping_second_page":True,"not_verified":["authenticated download","scientific bytes","reuse rights"]}))

    check_download_boundary(coll)
    print("EUMETSAT v2: exact original product request returned 401 Missing user token; no archive bytes read.")


if __name__=="__main__":
    asyncio.run(main())
