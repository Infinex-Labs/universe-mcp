"""Live MCP verification of a source PDS label and one raw Mars instrument record."""
import asyncio
import json
import os
from pathlib import Path
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ID = "urn:nasa:pds:insight_rad:data_raw:hp3_rad_raw_00004_20181130_085325"


async def main():
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTPS_PROXY","HTTP_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    proc=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(proc) as (r,w):
        async with ClientSession(r,w) as client:
            await client.initialize()
            product=(await asyncio.wait_for(client.call_tool("get_planetary_data",{"product_id":ID}),timeout=25)).structuredContent
            assert product["status"]=="success",product["status"]
            ref=product["results"][0]["record_id"]
            row=(await asyncio.wait_for(client.call_tool("get_insight_rad_record",{"record_id":ref}),timeout=35)).structuredContent
            assert row["status"]=="success",row
            assert row["product_id"]==ID+"::3.1" and row["bytes_read"]==331
            assert row["results"][-1]["unit"]=="DN"
            assert row["results"][-1]["value"]==3600
            assert row["results"][0]["value"]==596883180.67800
            assert row["archive_bundle_doi"]=="10.17189/1517568" and row["rights_reference"]=="https://science.data.nasa.gov/about/license"
            print(json.dumps({"check":"mars_pds_raw_insight_rad_record","status":"verified","source":row["source_url"],
                              "product_id":row["product_id"],"record_count":row["record_count"],"sample":row["results"],
                              "bytes_read":row["bytes_read"],"raw_label_sha256":row["raw_label_sha256"],
                              "archive_doi":row["archive_bundle_doi"],"rights_reference":row["rights_reference"],
                              "raw_record_sha256":row["raw_record_sha256"],"data_source_url":row["data_source_url"],
                              "not_verified":["calibrated temperature", "other PDS product profiles"]}))


if __name__=="__main__":
    asyncio.run(main())
