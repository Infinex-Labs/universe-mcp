"""Verify actual SDSS DR17 spectrum through MCP against independent archive bytes."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

async def main(native):
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    p=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(p) as (r,w), ClientSession(r,w) as client:
        await client.initialize()
        async def call(name,args,status="success"):
            m=await asyncio.wait_for(client.call_tool(name,args),30)
            assert not m.isError and m.structuredContent["status"]==status,m
            return m.structuredContent
        q={"plate":266,"mjd":51602,"fiber":1,"limit":3}
        name="get_sdss_dr17_optical_spectrum"
        first=await call(name,q)
        assert first["native_pixels"]==3835 and first["specobjid"]=="299489676975171584"
        assert first["native_asset_sha256"]==hashlib.sha256(native.read_bytes()).hexdigest()
        assert first["results"][0]["and_mask"]==0 and first["results"][0]["or_mask"]==0
        assert abs(first["results"][0]["flux_density"]-54.982758)<1e-5 and 3800<first["results"][0]["vacuum_wavelength_angstrom"]<3810
        assert first["flux_density_unit"]=="1e-17 erg cm^-2 s^-1 Angstrom^-1"
        nxt=await call(name,q|{"start_pixel":first["next_start_pixel"],"expected_asset_sha256":first["native_asset_sha256"]})
        assert [x["pixel_index"] for x in first["results"]+nxt["results"]]==list(range(6))
        await call(name,q|{"start_pixel":3,"expected_asset_sha256":"0"*64},"asset_changed")
        record=await call("get_data_product",{"record_id":first["record_id"]})
        assert record["record"]["specobjid"]==first["specobjid"]
        print(json.dumps({"scenario":"sdss_dr17_optical_native_coadd","status":"verified","specobjid":first["specobjid"],
                          "original_asset":first["source_url"],"independent_archive_mirror_sha256":first["native_asset_sha256"],
                          "rows":first["native_pixels"],"stable_pages":True,"asset_change_guard":True,
                          "sample":first["results"][0],"rights_reference":first["rights_reference"]}),flush=True)
        exact=await call("search_sdss_spectra",{"specobjid":first["specobjid"],"limit":1,"release":"dr17"})
        catalog=exact["results"][0]
        assert catalog["specobjid"]==first["specobjid"]
        assert catalog["legacy_dr17_coadd_args"]=={k:q[k] for k in ("plate","mjd","fiber")}
        print(json.dumps({"scenario":"sdss_dr17_specobjall_cross_identification","status":"verified",
                          "specobjid":first["specobjid"],"matched_coordinates":catalog["legacy_dr17_coadd_args"],
                          "catalogue":catalog["dataset_id"],"release_inference":False}),flush=True)

if __name__=="__main__":
    asyncio.run(main(Path(sys.argv[1])))
