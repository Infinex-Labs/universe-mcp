"""Bounded ALMA DSHARP AS 209 released continuum and radial-profile samples."""
import hashlib
import math
import struct
from typing import Any, Literal

from astropy.io.fits import Header
from core import http_bytes, public_byte_range, remember, result, UpstreamError, upstream_result

SRC="alma"
ROUTE="dsharp_as209_continuum"
PROJECT="2016.1.00484.L"
ROOT="https://almascience.eso.org/almadata/lp/DSHARP/"
PROFILE_PATH="profiles/AS209.profile.txt"
FITS_PATH="images/AS209_continuum.fits"
CREDIT="https://almascience.eso.org/alma-data/publication-acknowledgement"
PROFILE_SHA="707d2f2ce1d90acc6898a4e0370e5075f7809142b3d752b40a16e3c427412886"
HEADER_SHA="5b44ec641e27bee046ea5817e3fffcb0cce07bc2141a51b4445c1b0f061e3243"
CENTER_SPAN_SHA="86bf13245abe4eb84db1da5aeb7bfabacfc7b3517208c2bd7d6ded5efe6512f0"
HEADER_BYTES=8640
WIDTH=3000
FITS_BYTES=36_008_640
COLUMNS=(
    ("radius_au","au"),("radius_arcsec","arcsec"),("intensity_jy_per_beam","Jy/beam"),
    ("intensity_uncertainty_1sigma_jy_per_beam","Jy/beam"),("brightness_temperature_rj_k","K"),
    ("brightness_temperature_rj_uncertainty_1sigma_k","K"),("brightness_temperature_planck_k","K"),
    ("brightness_temperature_planck_uncertainty_approx_1sigma_k","K"),
)
PAPERS=["2018ApJ...869L..41A","2018ApJ...869L..42H","2018ApJ...869L..48G"]


def profile_rows(raw):
    rows=[]
    for line in raw.decode("ascii").splitlines():
        if not line or line.startswith("#"):
            continue
        tokens=line.split()
        if len(tokens)!=8 or len(rows)>=300 or any(len(t)>32 for t in tokens):
            raise ValueError("Unexpected ALMA profile row")
        native=[None if token=="NAN" else float(token) for token in tokens]
        if (any(v is None or not math.isfinite(v) for v in native[:6]) or
                native[0]!=len(rows)+.5 or native[1]<=0 or
                (rows and native[1]<=rows[-1]["radius_arcsec"]) or
                any(native[i]<0 for i in (3,5))):
            raise ValueError("Invalid ALMA profile radii or signed uncertainty")
        if native[2]<=0:
            if native[6:]!=[None,None]:
                raise ValueError("Undefined Planck brightness temperature must remain null")
        elif any(v is None or not math.isfinite(v) or v<0 for v in native[6:]):
            raise ValueError("Invalid Planck brightness temperature or uncertainty")
        rows.append(dict(zip((k for k,_ in COLUMNS),native)))
    if len(rows)!=300:
        raise ValueError("Expected 300 published DSHARP AS 209 radial bins")
    return rows


def _fits_info(raw,total):
    if len(raw)!=HEADER_BYTES or total!=FITS_BYTES or len(raw)%2880:
        raise ValueError("Unexpected published AS 209 FITS size")
    if raw[6400:6480]!=b"END"+b" "*77 or raw[6480:]!=b" "*(HEADER_BYTES-6480):
        raise ValueError("Unexpected AS 209 primary image offset")
    h=Header.fromstring(raw.decode("ascii"))
    spec={"SIMPLE":True,"BITPIX":-32,"NAXIS":4,"NAXIS1":WIDTH,"NAXIS2":WIDTH,"NAXIS3":1,"NAXIS4":1,
          "BSCALE":1.0,"BZERO":0.0,"BUNIT":"Jy/beam","OBJECT":"as_209","RADESYS":"FK5","EQUINOX":2000.0,
          "CTYPE1":"RA---SIN","CTYPE2":"DEC--SIN","CTYPE3":"FREQ","CUNIT3":"Hz","CTYPE4":"STOKES",
          "CRPIX1":1501.0,"CRPIX2":1501.0,"CRPIX3":1.0,"CRPIX4":1.0,"CRVAL4":1.0}
    if any(h[k]!=v for k,v in spec.items()):
        raise ValueError("Unexpected ALMA image identity or format")
    for k,lo,hi in (("CRVAL1",252.31,252.32),("CRVAL2",-14.38,-14.36),("CRVAL3",2.38e11,2.40e11),
                    ("BMAJ",1e-6,1e-3),("BMIN",1e-6,1e-3),("BPA",-180,180),
                    ("CDELT1",-1e-6,-1e-7),("CDELT2",1e-7,1e-6)):
        if type(h[k]) not in {int,float} or not (lo<=h[k]<=hi):
            raise ValueError("Invalid AS 209 native WCS or beam")
    if h["BMAJ"]<h["BMIN"]:
        raise ValueError("Major synthesized beam is smaller than minor beam")
    return {"spatial_frame":"FK5","equinox":h["EQUINOX"],"projection":"SIN",
            "reference_ra_deg":h["CRVAL1"],"reference_dec_deg":h["CRVAL2"],
            "frequency_hz":h["CRVAL3"],"stokes":"I",
            "beam_fwhm_major_arcsec":h["BMAJ"]*3600,"beam_fwhm_minor_arcsec":h["BMIN"]*3600,
            "beam_position_angle_deg":h["BPA"],"pixel_scale_arcsec":[h["CDELT1"]*3600,h["CDELT2"]*3600],
            "native_unit":"Jy/beam","image_dimensions_xy":[WIDTH,WIDTH]}


def _fits_center():
    url=ROOT+FITS_PATH
    raw,total=public_byte_range(url,0,HEADER_BYTES,timeout=14)
    header_digest=hashlib.sha256(raw).hexdigest()
    if header_digest!=HEADER_SHA:
        raise ValueError("The published ALMA FITS header changed")
    details=_fits_info(raw,total)
    x=y=1499 # first pixel of the 3×3 window, in zero-based native coordinates
    start=HEADER_BYTES+4*(y*WIDTH+x)
    length=4*(WIDTH*2+3)
    span,confirm=public_byte_range(url,start,length,timeout=14)
    span_digest=hashlib.sha256(span).hexdigest()
    if confirm!=total or len(span)!=length or span_digest!=CENTER_SPAN_SHA:
        raise ValueError("Changed ALMA image during bounded read")
    rows=[]
    for row in range(3):
        v=struct.unpack_from(">3f",span,row*WIDTH*4)
        if not all(math.isfinite(i) for i in v):
            raise ValueError("Missing native sample in the AS 209 reference window")
        rows.append(list(v))
    return {"status":"verified",**details,"zero_based_origin_xy":[x,y],"native_samples_yx":rows,
            "header_sha256":header_digest,"byte_span_sha256":span_digest,
            "bytes_read":len(raw)+len(span),"declared_original_bytes":total,"source_url":url,
            "scope":"Fixed central 3x3 calibrated Stokes-I continuum samples; not a raw visibility, image export, or spectral cube."}


def get_alma_dsharp_continuum(target:Literal["AS 209"]="AS 209", start_bin:int=0, limit:int=12,
                              verify_native_pixels:bool=False)->dict[str, Any]:
    """Get original ALMA DSHARP AS 209 radial bins and optionally verify 3×3 calibrated continuum pixels."""
    if target!="AS 209" or type(start_bin) is not int or type(limit) is not int or not 0<=start_bin<300 or not 1<=limit<=20:
        raise ValueError("Use AS 209 profile bins 0–299 and a page size of 1–20.")
    quote_meta={"source":SRC,"provider_route":ROUTE,"project_code":PROJECT,"target":target,"data_kind":"released_as209_continuum",
                 "source_url":ROOT,"profile_source_url":ROOT+PROFILE_PATH,"profile_reference":ROOT+"profiles/README_profiles",
                 "fits_source_url":ROOT+FITS_PATH,"credit_reference":CREDIT,"acknowledgement_id":"ADS/JAO.ALMA#"+PROJECT,
                 "credit":"ALMA / DSHARP collaboration","paper_bibcodes":PAPERS,
                 "data_access":"Published for research use with ALMA acknowledgement and DSHARP citations. Check separate rights before rehosting; original FITS remains at ALMA."}
    try:
        payload=http_bytes(ROOT+PROFILE_PATH,cap=48_000,timeout=14)
        sha=hashlib.sha256(payload).hexdigest()
        if sha!=PROFILE_SHA:
            return result("unexpected_response",**quote_meta,results=[],warnings=["The pinned released profile changed; no radial values were substituted."])
        rows=profile_rows(payload)
    except UpstreamError as e:
        return upstream_result(e,SRC)
    except ValueError:
        return result("unexpected_response",**quote_meta,results=[])
    end=min(len(rows),start_bin+limit)
    ref=remember(SRC,PROJECT+"/"+ROUTE,{**quote_meta,"profile_sha256":sha,"profile_bins":len(rows)})
    center=None
    if verify_native_pixels:
        try:
            center=_fits_center()
        except (UpstreamError,ValueError,KeyError,TypeError,struct.error):
            center={"status":"unverified","source_url":ROOT+FITS_PATH,"note":"No native pixels could be verified; the profile is a separate, valid product."}
    return result("partial" if (center and center["status"]!="verified") else "success",**quote_meta,
                  record_id=ref,profile_sha256=sha,profile_bins=len(rows),start_bin=start_bin,
                  next_start_bin=end if end<len(rows) else None,columns=dict(COLUMNS),results=rows[start_bin:end],
                  native_fits_sample=center,warnings=["Author-supplied deprojected azimuthal averages, not individual image pixels.",
                       "Rayleigh–Jeans and Planck brightness temperatures differ and are not physical dust temperatures.",
                       "Negative intensities are retained; undefined Planck estimates appear as null."])
