"""Independent original archive comparison of native PS1/2MASS MCP pixel values."""
import asyncio
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sys
import numpy as np
from astropy.coordinates import SkyCoord
from astropy.wcs import WCS
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from astropy.io import fits
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT=Path(__file__).resolve().parents[1]
COORD=[10.68470833,41.26875]
PS1_ID="rings.v3.skycell.2159.034.stk.r.unconv.fits"
PS1_URL=("https://ps1images.stsci.edu/cgi-bin/fitscut.cgi?ra=10.68470833&dec=41.26875000"
         "&size=120&format=fits&red=/rings.v3.skycell/2159/034/"+PS1_ID)
IRSA_BASE=("https://irsa.ipac.caltech.edu/cgi-bin/2MASS/IM/nph-im"
           "?ds=asky&atdir=/ti08&dh=971024n&scan=008&name=")
FIXTURES=(
    ("ps1_r","mast","panstarrs_stack_cutout",PS1_ID,PS1_URL,"FPA.ZP",25.0,(120,120)),
    ("2mass_j","irsa","2mass_all_sky_atlas","asky/1590591/j",IRSA_BASE+"ji0080033.fits","MAGZP",20.8605,(1024,512)),
    ("2mass_ks","irsa","2mass_all_sky_atlas","asky/1590591/k",IRSA_BASE+"ki0080033.fits","MAGZP",20.0258,(1024,512)),
)


def independent_survey_file(url):
    request=Request(url,headers={"Accept-Encoding":"identity","User-Agent":"UniverseMCP/0.3 (public survey verification)"})
    for attempt in range(2):
        try:
            with urlopen(request,timeout=22) as response:
                assert response.status==200 and response.geturl()==url
                wire=response.read(2_500_001)
            break
        except HTTPError as exc:
            if attempt or exc.code not in (502,503,504):
                raise
            exc.close()
        except (URLError,TimeoutError):
            if attempt:
                raise
        time.sleep(1)
    assert len(wire)<=2_500_000
    if wire.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(wire)) as gz:
            raw=gz.read(2_300_001)
    else:
        raw=wire
    assert len(raw)<=2_300_000
    return raw


async def main():
    env={k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    server=StdioServerParameters(command=sys.executable,args=[str(ROOT/"server.py")],env=env,cwd=str(ROOT))
    async with stdio_client(server) as (reader,writer),ClientSession(reader,writer) as client:
        await client.initialize()
        verified=0
        for band,source,route,product,url,zkey,zp,shape in FIXTURES:
            call=client.call_tool("get_calibrated_sky_image",{
                "ra_deg":COORD[0],"dec_deg":COORD[1],"band":band,"include_native_pixels":True})
            response=(await asyncio.wait_for(call,timeout=45)).structuredContent or {}
            if response.get("status")!="success":
                print(json.dumps({"status":"pending","band":band,"response":response}),flush=True)
                continue
            d,=response["results"]
            assert ((d["source"],d["provider_route"],d["product_id"],d["source_url"],d["zero_point_keyword"])
                    == (source,route,product,url,zkey))
            assert d["magnitude_zero_point"]==zp and tuple(d["shape_yx"])==shape and d["roundtrip_error_arcsec"]<.001
            for key in ("credit","use_policy","release_and_acknowledgment","publication_doi"):
                assert d[key]
            try:
                raw=await asyncio.to_thread(independent_survey_file,url)
            except (HTTPError,URLError,TimeoutError) as exc:
                print(json.dumps({"status":"pending","band":band,"independent_error":type(exc).__name__,
                                  "http_status":getattr(exc,"code",None)}),flush=True)
                continue
            independent_fits_match=hashlib.sha256(raw).hexdigest()==d["fits_sha256"]
            if source=="irsa":
                assert independent_fits_match
            patch=d["native_5x5"]
            x,y=patch["center_xy_zero_indexed"]
            i,j=patch["first_xy_zero_indexed"]
            assert (i,j)==(x-2,y-2)
            with fits.open(io.BytesIO(raw)) as f:
                assert f[0].header[zkey]==zp and tuple(f[0].data.shape)==shape
                pixels = np.array(f[0].data, dtype=">f8", order="C")
                pixels[~np.isfinite(pixels)] = np.nan
                assert hashlib.sha256(pixels.tobytes()).hexdigest()==d["science_array_sha256"]
                coord = SkyCoord(*COORD, unit="deg", frame="icrs")
                xy = WCS(f[0].header,naxis=2).celestial.world_to_pixel(coord)
                assert all(math.isclose(v,w,rel_tol=0,abs_tol=1e-7) for v,w in zip(xy,d["target_pixel_xy_zero_indexed"]))
                values=[[float(v) if math.isfinite(float(v)) else None for v in row]
                        for row in f[0].data[j:j+5,i:i+5]]
            assert patch["values_yx"]==values
            assert sum(v is not None for row in values for v in row)==d["finite_pixels_local_5x5"]
            record=(await client.call_tool("get_data_product",{"record_id":d["record_id"]})).structuredContent
            assert record["status"]=="success" and record["record"]["use_policy"]==d["use_policy"]
            assert "native_5x5" not in record["record"] and record["record"]["fits_sha256"]==d["fits_sha256"]
            access=(await client.call_tool("get_source_access",{"source":source,"operation":"download","route":route})).structuredContent
            assert access["status"]=="no_user_credential_required" and access["adapter_state"]=="implemented_public"
            verified+=1
            print(json.dumps({"status":"verified","band":band,"independent_fits_sha256_match":independent_fits_match,
                              "independent_science_array_and_wcs_match":True,
                              "independent_native_values_match":True,"native_center_value":values[2][2],
                              **{k:v for k,v in d.items() if k!="native_5x5"}}),flush=True)
        restricted=(await client.call_tool("get_sky_imagery",{
            "ra_deg":COORD[0],"dec_deg":COORD[1],"survey":"dss2_red"})).structuredContent
        item,=restricted["results"]
        assert item["commercial_reuse_permitted"] is False and item["license"]=="CC BY-NC-SA 4.0"
        assert item["delivery"]=="provider links only, not rehosted"
        print(json.dumps({"status":"verified","case":"dss_policy","license":item["license"],
                          "use_policy":item["use_policy"],"delivery":item["delivery"]}),flush=True)
    return 0 if verified==len(FIXTURES) else 1


if __name__=="__main__":
    sys.exit(asyncio.run(main()))
