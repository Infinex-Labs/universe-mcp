"""Real named Planck PR3 mirror originals through the MCP SDK."""
import asyncio
import json
import math
import os
from pathlib import Path
import re
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR", "UNIVERSE_DATA_DIR"
    }}
    process = StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],env=env,cwd=str(root))
    async with stdio_client(process) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        for b,x1,x2,expected in ((30,26,35,(27.4,188,[25],"GHz","LFI_RIMO_R3.31.fits")),
                                  (100,86,106,(89.99242,12297,[2,3],"1/cm","HFI_RIMO_R3.00.fits"))):
            got = await asyncio.wait_for(client.call_tool("get_planck_bandpass",{
                "band_ghz":b,"min_ghz":x1,"max_ghz":x2,"sample_limit":5,
            }),timeout=25)
            d=got.structuredContent or {}
            if d.get("status") != "success":
                print(json.dumps({"status":"pending","band_ghz":b,"response":d}),flush=True)
                return 1
            assert len(d["results"])==1
            item=d["results"][0]
            ep,n,indices,unit,filename=expected
            assert item["source"]=="esa_planck" and item["data_host"]=="NASA/IPAC IRSA"
            assert item["product_id"]==filename and item["hdu_indices"]==indices and item["native_rows"]==n
            assert item["native_axis_unit"]==unit and math.isclose(item["published_sample_peak_ghz"],ep,abs_tol=1e-4)
            assert item["window_matches"]>5 and len(item["sampled_rows"])==5
            assert all(x1<=s["frequency_ghz"]<=x2 for s in item["sampled_rows"])
            assert re.fullmatch("[0-9a-f]{64}",item["native_table_sha256"])
            assert re.fullmatch("[0-9a-f]{64}",item["asset_sha256"])
            assert item["data_kind"]=="instrument_model_not_sky_observation"
            def record(p): return p.structuredContent or {}
            lookup=record(await client.call_tool("get_data_product",{"record_id":item["record_id"]}))
            assert lookup["status"]=="success" and lookup["record"]["asset_sha256"]==item["asset_sha256"]
            assert "sampled_rows" not in lookup["record"]
            print(json.dumps({"status":"verified",**item}),flush=True)
        print(json.dumps({"scenario":"planck_pr3_bandpass","status":"verified","data_host":"NASA/IPAC IRSA",
                          "scope":"combined LFI 30 and HFI 100 GHz channels, not direct PLA, sky maps or reuse clearance"}),flush=True)
    return 0


if __name__=="__main__":
    sys.exit(asyncio.run(main()))
