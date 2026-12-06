"""Real NASA MOD13Q1 v061 catalogue search, exact granule lookup and safe access guidance."""
import asyncio
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import Request,urlopen

from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

BASE="https://cmr.earthdata.nasa.gov/search/"
COLLECTION="C1748066515-LPCLOUD"
NATIVE="MOD13Q1.A2024289.h24v06.061.2024306180437"
GRANULE="G3284267399-LPCLOUD"
DOI="10.5067/MODIS/MOD13Q1.061"


def get_meta(entity,query):
    url=BASE+entity+".umm_json?"+urlencode(query)
    with urlopen(Request(url,headers={"Client-Id":"UniverseMCP","Accept":"application/json"}),timeout=23) as r:
        assert r.status==200 and r.geturl()==url
        raw=r.read(500_001)
    assert len(raw)<=500_000
    result,=json.loads(raw)["items"]
    return result


async def main():
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    server=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],env=env,cwd=str(root))
    async with stdio_client(server) as (reader,writer),ClientSession(reader,writer) as client:
        await client.initialize()
        result=(await asyncio.wait_for(client.call_tool("search_earth_observations",{
            "west":77.09,"south":28.65,"east":77.13,"north":28.7,"start":"2024-10-17","end":"2024-10-17",
            "source":"earthdata_cmr","collection":"MOD13Q1","limit":4}),timeout=35)).structuredContent
        if not result or result.get("status")!="success":
            print(json.dumps({"status":"pending","response":result}),flush=True)
            return 1
        row,=[v for v in result["results"] if v["product_id"]==GRANULE]
        assert row["provider_product_id"]==NATIVE and row["doi"]==DOI and row["dataset_version"]=="061"
        assert row["tile_id"]=="h24v06" and row["nominal_resolution_m"]==250 and row["composite_cadence_days"]==16
        assert row["cloud_cover_percent"] is None and not row["science_file_access"]["fetched"]
        assert row["science_file_access"]["status"]=="sign_in_required" and row["collection_concept_id"]==COLLECTION
        exact=(await client.call_tool("get_earth_imagery",{"product_id":GRANULE,"source":"earthdata_cmr",
                                                         "dataset_id":"MOD13Q1"})).structuredContent
        assert exact["status"]=="success" and exact["product"]["record_id"]==row["record_id"]
        assert exact["product"]["observed_at"]==row["observed_at"] and exact["product"]["observed_until"]==row["observed_until"]
        rights=(await client.call_tool("get_source_access",{"source":"earthdata_cmr","route":"lpcloud_mod13q1_v061",
                                                           "operation":"download"})).structuredContent
        assert rights["status"]=="sign_in_required" and rights["credential_name"]=="NASA Earthdata Login account"
        native,col=await asyncio.gather(
            asyncio.to_thread(get_meta,"granules",{"concept_id":GRANULE,"page_size":1}),
            asyncio.to_thread(get_meta,"collections",{"concept_id":COLLECTION,"page_size":1}))
        official=native["umm"]
        assert native["meta"]["revision-id"]==row["cmr_revision"]
        assert official["GranuleUR"]==NATIVE and col["umm"]["DOI"]["DOI"]==DOI
        assert official["TemporalExtent"]["RangeDateTime"]["EndingDateTime"]==row["observed_until"]
        assert official["TemporalExtent"]["RangeDateTime"]["BeginningDateTime"]==row["observed_at"]
        assert any(x.get("Type")=="GET DATA" and "/lp-prod-protected/MOD13Q1.061/" in x.get("URL","")
                   and x["URL"].endswith(NATIVE+".hdf") for x in official["RelatedUrls"])
        archive_previews={x["URL"] for x in official["RelatedUrls"] if x.get("Type")=="GET RELATED VISUALIZATION"}
        assert set(exact["preview_urls"]).issubset(archive_previews) and len(exact["preview_urls"])==2
        assert "lp-prod-protected" not in json.dumps(exact)
        print(json.dumps({"status":"verified","independent_exact_granule_and_collection":True,
                          "protected_route_detected_from_public_metadata":True,"original_file_fetched":False,
                          "scope":"public metadata and browse links; Earthdata Login for HDF; not NDVI/EVI sample",**row}),flush=True)
    return 0


if __name__=="__main__":
    sys.exit(asyncio.run(main()))
