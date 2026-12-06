"""Live public MCP metadata query and independent CDSE OData/collection cross-check."""
import asyncio
import json
import os
from pathlib import Path
import sys
from urllib.request import HTTPRedirectHandler, Request, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

COLLECTION="sentinel-2-l2a"
COLLECTION_URL="https://stac.dataspace.copernicus.eu/v1/collections/"+COLLECTION
ODATA="https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
UUID="b2fc661e-ca8c-4e4c-91c9-5d18d6fad9fd"
SCENE="S2B_MSIL2A_20251020T052749_N0511_R105_T43RGM_20251020T074259"
DATE="2025-10-20"
NOTICE="https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def public_json(url):
    with build_opener(NoRedirect()).open(Request(url,headers={"Accept":"application/json"}),timeout=24) as r:
        assert r.status==200 and r.geturl()==url
        raw=r.read(500_001)
    assert len(raw)<=500_000
    return json.loads(raw)


async def main():
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    proc=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],env=env,cwd=str(root))
    async with stdio_client(proc) as (r,w),ClientSession(r,w) as client:
        await client.initialize()

        async def call(name,args):
            reply=await asyncio.wait_for(client.call_tool(name,args),timeout=35)
            assert not reply.isError, name
            return reply.structuredContent

        result=await call("search_earth_observations",{
            "source":"copernicus","collection":COLLECTION,"start":DATE,"end":DATE,
            "west":77.171,"south":28.678,"east":77.178,"north":28.685,"limit":4,"max_cloud_percent":1})
        assert result["status"] in {"success","partial"} and result["results"],result
        row,=[x for x in result["results"] if x["product_id"]==SCENE]
        assert row["product_level"]=="L2A" and row["mgrs_tile"]=="43RGM"
        assert row["processing_baseline"]=="05.11" and row["cloud_cover_percent"]==0
        exact=await call("get_earth_imagery",{"product_id":SCENE,"source":"copernicus","dataset_id":COLLECTION})
        assert exact["status"]=="success" and exact["product"]==row
        cached=await call("get_earth_imagery",{"product_id":row["record_id"]})
        assert cached["product"]==row
        assert not exact["preview_urls"] and all(a["url"] is None for a in row["assets"])
        assert row["licence"]==NOTICE and row["attribution"]=="Copernicus Sentinel data 2025"
        science=row["science_file_access"]
        assert science["status"]=="sign_in_required" and science["fetched"] is False and science["product_uuid"]==UUID
        rights=await call("get_source_access",{"source":"copernicus","route":"stac","operation":"download"})
        assert rights["status"]=="sign_in_required"
        odata_url=f"{ODATA}({UUID})"
        entry,collection,native=await asyncio.gather(asyncio.to_thread(public_json,odata_url),
                                                      asyncio.to_thread(public_json,COLLECTION_URL),
                                                      asyncio.to_thread(public_json,row["source_url"]))
        assert collection["id"]==COLLECTION and any(l["rel"]=="license" and l["href"]==NOTICE for l in collection["links"])
        assert entry["Id"]==UUID and entry["Name"]==SCENE+".SAFE" and entry["ContentLength"]==science["size_bytes"]
        assert entry["ContentDate"]["Start"]==row["observed_at"] and entry["Online"] is True
        assert native["assets"]["Product"]["auth:refs"]==["oidc"] and native["assets"]["Product"]["href"].endswith(f"({UUID})/$value")
        bands={}
        for k in ["B04_10m","SCL_20m"]:
            band,=[x["raster_bands"][0] for x in row["assets"] if x["asset_id"]==k]
            upstream=native["assets"][k]
            assert band["spatial_resolution"]==upstream["gsd"] and band["nodata"]==upstream["nodata"]
            assert band["data_type"]==upstream["data_type"]
            assert band.get("scale")==upstream.get("raster:scale") and band.get("offset")==upstream.get("raster:offset")
            assert upstream["auth:refs"]==["s3"] and upstream["alternate"]["https"]["auth:refs"]==["oidc"]
            bands[k]=band
        print(json.dumps({"status":"verified", "native_product":SCENE,"observed_at":row["observed_at"],
                          "product_uuid":UUID,"original_package_declared_bytes":science["size_bytes"],
                          "official_metadata_routes":[COLLECTION_URL,row["source_url"],odata_url],
                          "official_product_auth_declared":"OIDC; no credential or asset accessed",
                          "provider_documentation":science["provider_guide"],"rights":NOTICE,
                          "advertised_bands_metadata_not_pixels":bands,"downloaded":False}),flush=True)

if __name__=="__main__":
    asyncio.run(main())
