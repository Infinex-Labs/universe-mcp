"""Exact released ESO HARPS Phase 3 sample, not a proprietary download adapter."""
import csv
from datetime import datetime, timezone
import hashlib
import io
import math
from typing import Any

from astropy.io import fits
import numpy as np

from core import UpstreamError, http_bytes, remember, result, upstream_result

SRC = "eso"
PID = "ADP.2014-09-16T11:03:32.130"
DID = "ivo://eso.org/ID?" + PID
TAP = "https://archive.eso.org/tap_obs/sync"
FILE = "https://dataportal.eso.org/dataPortal/file/" + PID
TERMS = "https://www.eso.org/sci/observing/phase3/release_description.html"
ORIG = "HARPS.2006-12-06T02:43:18.489_s1d_A_DRS_HARPS_3.5_ESOSDP.fits"
FIELDS = "obs_publisher_did,target_name,instrument_name,obs_collection,dataproduct_type,obs_release_date,em_min,em_max"
N = 313111
FILE_SIZE = 5261760


def has_released(value):
    if not isinstance(value, str) or not value.endswith("Z"):
        return False
    try:
        return datetime.fromisoformat(value) < datetime.now(timezone.utc)
    except ValueError:
        return False


def _vectors(raw):
    if len(raw) != FILE_SIZE or not raw.startswith(b"SIMPLE  ="):
        raise ValueError("Unexpected ESO file size or FITS header")
    with fits.open(io.BytesIO(raw), memmap=False, lazy_load_hdus=False) as hdus:
        if len(hdus) != 2 or not isinstance(hdus[1], fits.BinTableHDU) or hdus[1].name != "SPECTRUM":
            raise ValueError("Unexpected Phase 3 FITS extension")
        header, table = hdus[0].header, hdus[1]
        wanted = {"ARCFILE": PID + ".fits", "ORIGFILE": ORIG, "OBJECT": "HD10700", "INSTRUME": "HARPS",
                  "PRODCATG": "SCIENCE.SPECTRUM", "SPECSYS": "BARYCENT", "FLUXCAL": "UNCALIBRATED"}
        if any(header.get(k) != v for k,v in wanted.items()):
            raise ValueError("Phase 3 product identity or calibration changed")
        cols = [("WAVE","Angstrom",f"{N}D"),("FLUX","adu",f"{N}E"),("ERR","adu",f"{N}E")]
        if [(c.name,c.unit,c.format) for c in table.columns] != cols or table.header.get("NAXIS2") != 1:
            raise ValueError("Unexpected spectral schema or units")
        vectors = tuple(np.asarray(table.data[key][0],dtype=dt).copy() for key,dt
                        in (("WAVE",">f8"),("FLUX",">f4"),("ERR",">f4")))
    if any(x.shape != (N,) for x in vectors) or not np.all(np.isfinite(vectors[0])):
        raise ValueError("Unexpected spectral vector")
    if not np.all(np.diff(vectors[0]) > 0) or not np.all(np.isfinite(vectors[1])):
        raise ValueError("Unexpected calibrated axis or nonfinite signal")
    if not np.all(np.isnan(vectors[2])):
        raise ValueError("Publication uncertainty profile changed")
    return vectors


def get_eso_harps_spectrum(product_id: str=PID, start_index: int=0, length: int=16) -> dict[str, Any]:
    """Read bounded original HARPS samples for one released ESO Phase 3 observation of HD10700."""
    if product_id != PID or not 1 <= length <= 64 or not 0 <= start_index <= N-length:
        raise ValueError("Use the named ESO HARPS observation and an in-range 1–64 point sample")
    try:
        q = f"SELECT TOP 2 {FIELDS} FROM ivoa.ObsCore WHERE obs_publisher_did='{DID}'"
        tab = http_bytes(TAP,params={"REQUEST":"doQuery","LANG":"ADQL","FORMAT":"csv","QUERY":q},
                         headers={"Accept":"text/csv"},cap=24_000)
        read = csv.DictReader(io.StringIO(tab.decode("utf-8-sig")))
        rows = list(read)
        if read.fieldnames != FIELDS.split(",") or len(rows) != 1:
            raise ValueError("Expected one exact ESO catalogue row")
        row = rows[0]
        if (row["obs_publisher_did"] != DID or row["target_name"] != "HD10700"
            or row["instrument_name"] != "HARPS" or row["obs_collection"] != "HARPS"
            or row["dataproduct_type"] != "spectrum" or not has_released(row["obs_release_date"])):
            raise ValueError("Expected a released HARPS science spectrum")
        wave, flux, err = _vectors(http_bytes(FILE,cap=5_500_000,timeout=21))
        for field, bound in (("em_min",wave[0]),("em_max",wave[-1])):
            if not math.isclose(float(row[field]),float(bound)*1e-10,abs_tol=1e-13):
                raise ValueError("Catalogue bounds do not match the original spectrum")
        digest = hashlib.sha256(b"".join(x.tobytes() for x in (wave,flux,err))).hexdigest()
        record={"source":SRC,"product_id":DID,"product_kind":"wavelength_calibrated_spectrum",
                "target":"HD10700","instrument":"HARPS","archive_id":PID,
                "released_at":row["obs_release_date"],"native_file_url":FILE,"native_vectors_sha256":digest,
                "source_url":"https://archive.eso.org/datalink/links?ID=ivo%3A%2F%2Feso.org%2FID%3F"+PID,
                "observed_at":"2006-12-06T02:43:18.488","program_id":"60.A-9036(A)",
                "spectral_frame":"barycentric","wavelength_unit":"Angstrom","flux_unit":"adu",
                "flux_calibrated":False,"uncertainties_available":False,"sample_count_total":N,
                "license":"CC BY 4.0","rights_reference":TERMS,
                "credit":"European Southern Observatory, HARPS, programme 60.A-9036(A)"}
        # The handle is to the archive metadata, independent of the requested sample.
        rid=remember(SRC,DID,record)
        values=[{"index":i,"wavelength":float(wave[i]),"signal":float(flux[i]),"signal_error":None}
                for i in range(start_index,start_index+length)]
        return result("success",source=SRC,results=[{**record,"record_id":rid,"sample":values}],
                      warnings=["Native wavelength-calibrated counts, not absolute flux; no supplied uncertainty values."])
    except UpstreamError as e:
        return upstream_result(e,SRC)
    except (KeyError, TypeError, AttributeError, ValueError, OSError, EOFError, csv.Error):
        return result("unexpected_response",source=SRC,results=[],warnings=["Could not verify the released HARPS spectrum."])
