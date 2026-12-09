"""Opt-in ESO released Phase 3 native spectral vector verification."""
import asyncio
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from urllib.request import HTTPRedirectHandler, build_opener

from astropy.io import fits
import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PID="ADP.2014-09-16T11:03:32.130"
ALT="https://dataportal.eso.org/dataportal_new/file/"+PID


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k:v for k,v in os.environ.items() if k.upper() in {
        "HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR","UNIVERSE_DATA_DIR"}}
    params=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(params) as (r,w), ClientSession(r,w) as client:
        await client.initialize()

        async def call(tool, args):
            r=await asyncio.wait_for(client.call_tool(tool,args),timeout=60)
            assert not r.isError, tool
            return r.structuredContent

        cone=await call("search_eso_public_observations",{"ra_deg":26.017,"dec_deg":-15.937,"radius_deg":0.07,"limit":5})
        assert cone["status"]=="success" and any(x["product_id"].endswith(PID) for x in cone["results"]), cone
        result=await call("get_eso_harps_spectrum", {"product_id":PID,"start_index":100,"length":7})
        assert result["status"]=="success",result
        row,=result["results"]
        assert row["sample_count_total"]==313111 and row["target"]=="HD10700"
        assert row["spectral_frame"]=="barycentric" and row["program_id"]=="60.A-9036(A)"
        assert not row["flux_calibrated"] and not row["uncertainties_available"]
        assert row["license"]=="CC BY 4.0"
        detail=await call("get_data_product",{"record_id":row["record_id"]})
        assert detail["record"]["native_vectors_sha256"]==row["native_vectors_sha256"]

    with build_opener(NoRedirect()).open(ALT,timeout=24) as response:
        assert response.status==200 and response.geturl()==ALT
        raw=response.read(5_500_001)
    assert len(raw)==5261760
    with fits.open(io.BytesIO(raw),memmap=False) as hdus:
        assert hdus[0].header["ARCFILE"]==PID+".fits"
        vectors=[np.asarray(hdus[1].data[k][0],dtype=d) for k,d in
                 (("WAVE",">f8"),("FLUX",">f4"),("ERR",">f4"))]
        digest=hashlib.sha256(b"".join(x.tobytes() for x in vectors)).hexdigest()
        assert digest==row["native_vectors_sha256"]
        for n,val in enumerate(row["sample"],100):
            assert val=={"index":n,"wavelength":float(vectors[0][n]),"signal":float(vectors[1][n]),"signal_error":None}
        assert np.all(np.isnan(vectors[2]))
    print(json.dumps({"eso_product":PID,"samples":313111,"matched_vector_sha256":digest,
                      "original_file_bytes":len(raw),"flux_calibrated":False}))


if __name__=="__main__":
    asyncio.run(main())
