"""Verify exact public ALMA DSHARP products through MCP and independent ARC mirrors."""
import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import sys
from urllib.request import HTTPRedirectHandler, Request, build_opener

from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

ESO="https://almascience.eso.org/almadata/lp/DSHARP/"
NRAO="https://almascience.nrao.edu/almadata/lp/DSHARP/"
NAOJ="https://almascience.nao.ac.jp/almadata/lp/DSHARP/"
PROFILE="profiles/AS209.profile.txt"
IMAGE="images/AS209_continuum.fits"
SUBSET=4*(3000*2+3)
START=8640+4*(1499*3000+1499)
CREDIT="https://almascience.eso.org/alma-data/publication-acknowledgement"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):
        return None


def fetch(url,cap,*,window=None):
    headers={"Accept-Encoding":"identity"}
    if window is not None:
        start,count=window
        headers["Range"]=f"bytes={start}-{start+count-1}"
    with build_opener(NoRedirect()).open(Request(url,headers=headers),timeout=22) as r:
        assert r.geturl()==url
        if window is not None:
            assert r.status==206
            assert r.headers["Content-Range"]==f"bytes {start}-{start+count-1}/36008640"
        else:
            assert r.status==200
        raw=r.read(cap+1)
    assert 0<len(raw)<=cap
    if window is not None:
        assert len(raw)==count
    return raw


async def main():
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    proc=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],env=env,cwd=str(root))
    async with stdio_client(proc) as (r,w),ClientSession(r,w) as client:
        await client.initialize()

        async def call(n,args,timeout=60):
            reply=await asyncio.wait_for(client.call_tool(n,args),timeout=timeout)
            assert not reply.isError,n
            return reply.structuredContent

        ans=await call("get_alma_dsharp_continuum",{"start_bin":176,"limit":4,"verify_native_pixels":True})
        assert ans["status"] in {"success","partial"} and ans["profile_bins"]==300,ans
        assert ans["project_code"]=="2016.1.00484.L" and ans["acknowledgement_id"]=="ADS/JAO.ALMA#2016.1.00484.L"
        assert ans["credit_reference"]==CREDIT and ans["profile_source_url"]==ESO+PROFILE
        assert ans["next_start_bin"]==180 and any(r["brightness_temperature_planck_k"] is None for r in ans["results"])
        stable=await call("get_data_product",{"record_id":ans["record_id"]})
        assert stable["record"]["profile_sha256"]==ans["profile_sha256"] and "native_samples_yx" not in stable["record"]
        mirror1,mirror2,release,readme,rights=await asyncio.gather(
            asyncio.to_thread(fetch,NRAO+PROFILE,48000),asyncio.to_thread(fetch,NAOJ+PROFILE,48000),
            asyncio.to_thread(fetch,ESO,200000),asyncio.to_thread(fetch,ESO+"profiles/README_profiles",16000),
            asyncio.to_thread(fetch,CREDIT,300000))
        assert mirror1==mirror2 and sha256(mirror1).hexdigest()==ans["profile_sha256"]
        assert b"2016.1.00484.L" in release and b"AS209.profile.txt" in release and b"AS209_continuum.fits" in release
        assert b"Rayleigh-Jeans" in readme and b"Planck" in readme and b"ADS/JAO.ALMA#" in rights
        n=[s.split() for s in mirror1.decode("ascii").splitlines() if s and not s.startswith("#")]
        # JSON field order is not a schema guarantee; choose explicit independent order.
        k=["radius_au","radius_arcsec","intensity_jy_per_beam","intensity_uncertainty_1sigma_jy_per_beam",
           "brightness_temperature_rj_k","brightness_temperature_rj_uncertainty_1sigma_k",
           "brightness_temperature_planck_k","brightness_temperature_planck_uncertainty_approx_1sigma_k"]
        for raw,row in zip(n[176:180],ans["results"],strict=True):
            assert row==dict(zip(k,(None if v=="NAN" else float(v) for v in raw),strict=True))
        print(json.dumps({"section":"original_published_profile","status":"verified","project":ans["project_code"],
                         "sha256":ans["profile_sha256"],"identical_official_mirrors":[NRAO+PROFILE,NAOJ+PROFILE],
                         "native_rows_matched":[176,177,178,179],"scope":"revised deprojected azimuthal averages",
                         "readme":ESO+"profiles/README_profiles","credit":CREDIT}),flush=True)
        got=ans["native_fits_sample"]
        if got["status"]!="verified":
            print(json.dumps({"section":"calibrated_fits_sample","status":"pending","upstream":got}),flush=True)
            return 1
        h,span=await asyncio.gather(asyncio.to_thread(fetch,NRAO+IMAGE,8640,window=(0,8640)),
                                    asyncio.to_thread(fetch,NRAO+IMAGE,SUBSET,window=(START,SUBSET)))
        assert sha256(h).hexdigest()==got["header_sha256"] and sha256(span).hexdigest()==got["byte_span_sha256"]
        vals=[list(struct.unpack(">fff",span[j*12000:j*12000+12])) for j in range(3)]
        assert got["native_samples_yx"]==vals and got["native_unit"]=="Jy/beam"
        assert got["frequency_hz"]==238984138086.8 and got["spatial_frame"]=="FK5" and got["stokes"]=="I"
        assert got["bytes_read"]==8640+SUBSET and got["declared_original_bytes"]==36008640
        print(json.dumps({"section":"calibrated_fits_sample","status":"verified",
                          "source_url":ESO+IMAGE,"independent_source":NRAO+IMAGE,
                          "identical_header_and_native_span":True,"xyz_scope":"0-based xy [1499,1499]; 3x3 native Stokes I",
                          "source_frequency_hz":got["frequency_hz"],"native_unit":got["native_unit"],
                          "bounded_bytes_read":got["bytes_read"],"original_bytes":got["declared_original_bytes"]}),flush=True)
    return 0

if __name__=="__main__":
    sys.exit(asyncio.run(main()))
