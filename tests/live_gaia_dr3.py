"""Compare a scoped local MCP Gaia DR3 sample against the two official catalogues."""
import asyncio
import csv
import io
import json
import math
import os
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler,Request,build_opener

from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import gaia_dr3 as g

ID="137338902210136064"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):
        return None


def public(url,cap,params=None):
    if params:
        url+="?"+urlencode(params)
    with build_opener(NoRedirect()).open(Request(url),timeout=25) as r:
        assert r.status==200 and r.geturl()==url
        payload=r.read(cap+1)
    assert len(payload)<=cap
    return payload


async def main():
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    proc=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],env=env,cwd=str(root))
    use="noncommercial_research"
    async with stdio_client(proc) as (r,w),ClientSession(r,w) as client:
        await client.initialize()
        async def call(name,args):
            reply=await asyncio.wait_for(client.call_tool(name,args),timeout=30)
            assert not reply.isError,name
            return reply.structuredContent

        link=await call("get_gaia_dr3_source",{"source_id":ID})
        assert link["status"]=="rights_restricted" and not link["results"]
        cds=await call("search_vizier",{"ra_deg":45.0397850,"dec_deg":35.2889826,"radius_arcsec":3.6,
                                         "limit":3,"gaia_use":use})
        assert cds["status"]=="success",cds
        c,=[x for x in cds["results"] if x["source_id"]==ID]
        stable=await call("get_data_product",{"record_id":c["record_id"]})
        assert stable["record"]==c and c["rights_reference"]==g.TERMS and c["license"]=="CC BY-NC 3.0 IGO"
        terms=(await asyncio.to_thread(public,g.TERMS,480_000)).decode(errors="replace")
        assert all(x in terms for x in ("CC BY-NC 3.0 IGO","Prior to any commercial use","Credit: ESA, Gaia DPAC"))
        def check_against_cds(esa):
            assert esa["source_id"]==c["source_id"] and esa["epoch_julian_year"]==c["epoch_julian_year"]==2016.
            comparisons={"ra_deg":2e-10,"dec_deg":2e-10,"parallax_mas":5e-5,
                         "parallax_error_mas":5e-5,"g_mean_mag":5e-7,"ruwe":5e-4}
            for key,tol in comparisons.items():
                assert math.isclose(esa[key],c[key],rel_tol=0,abs_tol=tol),key
            return comparisons

        # Direct ESA reply is independent of the CfA mirror and uses no MCP parser.
        raw_sql=f"SELECT {','.join(g.ESA_COLS)} FROM gaiadr3.gaia_source WHERE source_id={ID}"
        direct=None
        try:
            raw=await asyncio.to_thread(public,g.TAP,48000,{"REQUEST":"doQuery","LANG":"ADQL","FORMAT":"csv","QUERY":raw_sql})
            parsed,=csv.DictReader(io.StringIO(raw.decode()))
            assert parsed["source_id"]==ID
            numbers={"source_id":ID}
            for dst,key in {"epoch_julian_year":"ref_epoch","ra_deg":"ra","dec_deg":"dec","parallax_mas":"parallax",
                            "parallax_error_mas":"parallax_error","g_mean_mag":"phot_g_mean_mag","ruwe":"ruwe"}.items():
                numbers[dst]=float(parsed[key])
            direct=check_against_cds(numbers)
        except (OSError,TimeoutError) as err:
            print(json.dumps({"section":"independent_esa_csv","status":"pending","error":type(err).__name__,
                              "http":getattr(err,"code",None)}),flush=True)
        print(json.dumps({"section":"vizier_mcp_live_cone","status":"verified","source_id":ID,"rights":g.TERMS,
                          "mirror":g.VIZIER,"catalogue":g.VIZIER_TABLE,
                          "independent_official_esa_values_agree_within_cds_rounding":direct or False,
                          "named_scope":"Noncommercial local science; no hosted reuse or bulk product"}),flush=True)
        esa=await call("get_gaia_dr3_source",{"source_id":ID,"gaia_use":use})
        if esa["status"]!="success":
            assert esa["status"] in {"upstream_unavailable","rate_limited"},esa
            print(json.dumps({"section":"esa_mcp_exact","status":"pending","provider_status":esa["status"],
                              "http":esa.get("upstream_status")}),flush=True)
            return 1
        row,=esa["results"]
        tolerance=check_against_cds(row)
        assert row["attribution"]=="ESA/Gaia/DPAC" and row["license"]==c["license"]
        assert row["native"]["source_id"]==ID and row["epoch_time_scale"]=="TCB"
        print(json.dumps({"section":"esa_mcp_exact","status":"verified","source_id":ID,
                          "remote_endpoint":g.TAP,"agrees_with_cdscfa_within":tolerance,
                          "rights":g.TERMS,"credits":g.CREDIT_DOC}),flush=True)
        return 0

if __name__=="__main__":
    sys.exit(asyncio.run(main()))
