"""Exercise existing release-critical Kp and strain routes over authenticated-free MCP."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main(recheck):
    root = Path(__file__).resolve().parents[1]
    env = {k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    proc=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(proc) as (r,w), ClientSession(r,w) as client:
        await client.initialize()
        async def call(name,params):
            reply=await asyncio.wait_for(client.call_tool(name,params),40)
            value=reply.structuredContent
            assert not reply.isError and value["status"]=="success",value
            return SimpleNamespace(**value)
        bundle=await call("get_space_weather",{"kind":"all","limit":10})
        groups={x["observation_type"] for x in bundle.results}
        assert {"observed","predicted"}.issubset(groups)
        for record in bundle.results:
            assert record["observed_at"]==(record["valid_at"] if record["observation_type"]=="observed" else None)
            assert record["valid_at"].endswith("Z") and record["interval_hours"]==3
            stored=await call("get_data_product",{"record_id":record["record_id"]})
            assert stored.record["kp"]==record["kp"]
        observed=next(x for x in bundle.results if x["observation_type"]=="observed")
        predicted=next(x for x in bundle.results if x["observation_type"]=="predicted")
        native=Path(recheck/"swpc.json").read_bytes()
        independent={(x["time_tag"]+"Z",x["observed"],x["kp"]) for x in json.loads(native)}
        matches=sum((x["valid_at"],x["observation_type"],x["kp"]) in independent for x in bundle.results)
        assert matches>=2 and (observed["valid_at"],"observed",observed["kp"]) in independent
        print(json.dumps({"scenario":"noaa_swpc_original_3h_kp","status":"verified","provider_rows":bundle.provider_row_count,
                          "response_sha256":bundle.query_response_sha256,"direct_sha256":hashlib.sha256(native).hexdigest(),
                          "matched_native_rows":matches,"observed":{"valid_at":observed["valid_at"],"kp":observed["kp"]},
                          "predicted":{"valid_at":predicted["valid_at"],"kp":predicted["kp"]},"exact_record_lookup":True}),flush=True)
        await call("search_gravitational_waves",{"event":"GW150914"})
        checksums=dict((name,md5) for md5,name in (line.split() for line in (recheck/"published-md5.txt").read_text().splitlines() if line.strip()))
        for detector,prefix,inj in (("H1","H",31),("L1","L",23)):
            result=await call("analyze_gravitational_wave_event",{"detector":detector,"seconds":4})
            payload=result.results
            if isinstance(payload,list):
                payload=payload[0]
            quality=payload["native_quality"]
            assert payload["sample_hz"]==4096 and payload["sample_count"]==16384 and payload["detector"]==detector
            assert quality["start_gps"]==1126259460
            assert quality["data_quality"]["native_masks"]==[127]*5
            assert quality["injection_flags"]["native_masks"]==[inj]*5
            artifact=result.analysis["artifact"]
            ref=result.analysis["inputs"][0]
            assert ref["published_md5"]==checksums[ref["product_id"]]
            check=(recheck/f"{prefix}-{detector}.h5").read_bytes()
            assert hashlib.sha256(check).hexdigest()==ref["asset_sha256"]
            assert hashlib.md5(check,usedforsecurity=False).hexdigest()==ref["published_md5"]
            assert ref["license"]=="CC BY 4.0" and ref["doi"]=="10.7935/K5MW2F23"
            assert artifact["media_type"]=="image/png"
            print(json.dumps({"scenario":"gwosc_original_strain_and_quality","status":"verified","detector":detector,
                               "source_asset":ref["asset_url"],"native_sha256":ref["asset_sha256"],"published_md5":ref["published_md5"],
                               "dataset_doi":ref["doi"],"sample_count":payload["sample_count"],"quality":quality,"artifact_media_type":artifact["media_type"]}),flush=True)

if __name__=="__main__":
    asyncio.run(main(Path(sys.argv[1])))
