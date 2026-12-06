"""Read public SDSS DR17 legacy optical coadds by survey plate/MJD/fiber."""
import hashlib
import io
import math
import re
import warnings
from typing import Any

import numpy as np
from astropy.io import fits
from astropy.io.fits.verify import VerifyWarning

from core import UpstreamError, http_bytes, remember, result, upstream_result

SOURCE="sdss"
SAS="https://data.sdss.org/sas/dr17/sdss/spectro/redux/26/spectra/lite/"
DOC="https://www.sdss4.org/dr17/spectro/spectro_access/"
RIGHTS="https://www.sdss.org/collaboration/"
CITE="https://sdss.org/collaboration/citing-sdss/"
PROFILE="SDSS_DR17_legacy_run2d_26_coadd"
UNIT="1e-17 erg cm^-2 s^-1 Angstrom^-1"
COLUMNS=("flux","loglam","ivar","and_mask","or_mask","wdisp","sky","model")


def _parse(raw:bytes, plate:int, mjd:int, fiber:int, start:int, limit:int):
    if not raw.startswith(b"SIMPLE  =") or len(raw)%2880:
        raise ValueError("Unsupported FITS container")
    with warnings.catch_warnings():
        warnings.simplefilter("error",VerifyWarning)
        with fits.open(io.BytesIO(raw),mode="readonly",memmap=False,lazy_load_hdus=False) as f:
            f.verify("exception")
            if tuple(h.name for h in f)!=("PRIMARY","COADD","SPECOBJ","SPZLINE"):
                raise ValueError("Unexpected SDSS extension profile")
            h=f[0].header
            data, meta=f["COADD"],f["SPECOBJ"]
            n=data.header["NAXIS2"]
            if (tuple(h[k] for k in ("PLATEID","MJD","FIBERID"))!=(plate,mjd,fiber) or
                h["BUNIT"]!="1E-17 erg/cm^2/s/Ang" or h["VACUUM"] is not True or h["DC-FLAG"]!=1 or
                not isinstance(data,fits.BinTableHDU) or not 1000<=n<=10000 or tuple(data.columns.names)!=COLUMNS or
                list(data.columns.formats)!=["E","E","E","J","J","E","E","E"] or meta.header["NAXIS2"]!=1 or
                meta.header["NAXIS1"]>20000):
                raise ValueError("Unexpected identity or spectrum layout")
            o=meta.data[0]
            ident=str(o["SPECOBJID"]).strip()
            if (tuple(int(o[k]) for k in ("PLATE","MJD","FIBERID"))!=(plate,mjd,fiber) or
                str(o["RUN2D"]).strip()!="26" or not re.fullmatch(r"[0-9]{1,20}",ident)):
                raise ValueError("Unexpected catalogue identifier")
            a=data.data
            grid=np.asarray(a["loglam"],dtype=np.float64)
            if (not np.all(np.isfinite(grid)) or np.any(grid<3) or np.any(grid>5) or not np.all(np.diff(grid)>0)):
                raise ValueError("Unexpected logarithmic wavelength grid")
            def finite(v):
                v=float(v)
                return v if math.isfinite(v) else None
            pixels=[]
            for i in range(start,min(n,start+limit)):
                flux=finite(a["flux"][i])
                ivar=finite(a["ivar"][i])
                pixels.append({"pixel_index":i,"vacuum_wavelength_angstrom":10.**float(grid[i]),"native_log10_angstrom":float(grid[i]),
                    "flux_density":flux,"inverse_variance":ivar,"and_mask":int(a["and_mask"][i]) & 0xffffffff,
                    "or_mask":int(a["or_mask"][i]) & 0xffffffff,"numerically_usable":flux is not None and ivar is not None and ivar>0})
            return ident,n,[10.**float(grid[0]),10.**float(grid[-1])],pixels


def get_sdss_dr17_optical_spectrum(plate:int,mjd:int,fiber:int,start_pixel:int=0,limit:int=24,
                                    expected_asset_sha256:str="")->dict[str,Any]:
    """Inspect bounded calibrated native pixels of an SDSS DR17 legacy run2d=26 'lite' spectrum."""
    vals=(plate,mjd,fiber,start_pixel,limit)
    if (any(type(v) is not int for v in vals) or not 1<=plate<=9999 or not 50000<=mjd<=60000 or
        not 1<=fiber<=640 or not 0<=start_pixel<=10000 or not 1<=limit<=30 or
        (expected_asset_sha256 and not re.fullmatch(r"[0-9a-f]{64}",expected_asset_sha256))):
        raise ValueError("Use a legacy plate, MJD, 1–640 fiber and a bounded pixel page.")
    name=f"spec-{plate:04d}-{mjd:05d}-{fiber:04d}.fits"
    url=f"{SAS}{plate:04d}/{name}"
    try:
        raw=http_bytes(url,cap=1_000_000)
        digest=hashlib.sha256(raw).hexdigest()
        if expected_asset_sha256 and digest!=expected_asset_sha256:
            return result("asset_changed",source=SOURCE,results=[],message="Restart reading the spectrum: the archive bytes changed.")
        ident,n,grid,rows=_parse(raw,plate,mjd,fiber,start_pixel,limit)
    except UpstreamError as exc:
        return upstream_result(exc,SOURCE)
    except (ValueError,VerifyWarning,fits.VerifyError,KeyError,TypeError,OSError,IndexError,AttributeError,OverflowError):
        return result("unexpected_response",source=SOURCE,results=[],message="The native FITS did not match the supported SDSS legacy coadd profile.")
    key=f"DR17/26/{name}/{digest}"
    record={"source":SOURCE,"product_id":key,"dataset_id":PROFILE,"source_url":url,"archive_documentation":DOC,
            "release":"DR17","specobjid":ident,"plate":plate,"mjd_of_observation":mjd,"fiber":fiber,"native_asset_sha256":digest,
            "flux_density_unit":UNIT,"wavelength_range_vacuum_angstrom":grid,"native_pixels":n,
            "rights_reference":RIGHTS,"citation_reference":CITE}
    ref=remember(SOURCE,key,record)
    return result("success" if rows else "empty",**record,record_id=ref,results=rows,
                  next_start_pixel=start_pixel+len(rows) if rows and start_pixel+len(rows)<n else None,
                  warnings=["Measured coadd, not model or sky column. Flux may be negative; masks are preserved and not interpreted as vetoes.",
                            "Wavelength is archive vacuum Angstrom, not rest frame. Cite the original SDSS legacy data release."])
