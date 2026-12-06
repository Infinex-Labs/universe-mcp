"""Cross-check live SPDF HAPI SDK results against the unmodified daily native CDF.

Run with cdflib==1.3.8 installed in a verification-only environment, after downloading
the pinned CDF directly (not from HAPI) to a temporary path.
"""
import hashlib
import json
from pathlib import Path
import sys

from cdflib import CDF, cdfepoch
import numpy as np

URL="https://spdf.gsfc.nasa.gov/pub/data/ace/mag/level_2_cdaweb/mfi_h0/2009/ac_h0_mfi_20090601_v05.cdf"

def check(path,report):
    assert 0 < path.stat().st_size < 1_000_000
    cdf=CDF(path,validate=True)
    epochs=cdfepoch.encode(cdf.varget("Epoch",startrec=0,endrec=3))
    assert cdf.varattsget("Magnitude")["UNITS"]=="nT"
    assert cdf.varattsget("BGSEc")["UNITS"]=="nT"
    m=cdf.varget("Magnitude",startrec=0,endrec=3)
    v=cdf.varget("BGSEc",startrec=0,endrec=3)
    rows=json.loads(report.read_text().splitlines()[0])["data"]
    assert [x["observed_at"] for x in rows]==[str(e).rstrip("Z")+"Z" for e in epochs]
    # HAPI serializes the underlying single precision values to three decimal places.
    np.testing.assert_allclose(m,[x["magnitude"] for x in rows],atol=0.00051,rtol=0)
    np.testing.assert_allclose(v,[x["gse_xyz_nt"] for x in rows],atol=0.00051,rtol=0)
    return {"scenario":"ace_mag_independent_native_cdf","status":"verified","source_url":URL,
            "sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"matched_observations":len(rows),
            "fields":["Epoch","Magnitude","BGSEc"],"native_bytes":path.stat().st_size}

if __name__=="__main__":
    print(json.dumps(check(Path(sys.argv[1]),Path(sys.argv[2]))))
