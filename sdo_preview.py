"""Exact-id Solar Dynamics Observatory AIA 335 Å browse imagery, not FITS science."""
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import math
import re
import struct
from typing import Any, Literal
from urllib.parse import urlencode
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from PIL import Image

from core import UpstreamError, http_bytes, http_json, remember, result, upstream_result

BASE="https://api.helioviewer.org/v2/"
DOC="https://api.helioviewer.org/docs/v2/api/api_groups/jpeg2000.html"
ACCESS="https://sdo.gsfc.nasa.gov/data/dataaccess.php"
POLICY="https://sdo.gsfc.nasa.gov/data/rules.php"
CREDIT="Courtesy of NASA/SDO and the AIA, EVE, and HMI science teams."
CHANNEL_ID=14
JP2_SIGNATURE=b"\x00\x00\x00\x0cjP  \r\n\x87\n"


def official_time(s):
    if not isinstance(s,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z?",s):
        raise ValueError("Unexpected Helioviewer UTC timestamp")
    t=datetime.fromisoformat(s.removesuffix("Z")).replace(tzinfo=timezone.utc)
    if t.year<2010:
        raise ValueError("Date precedes SDO")
    return t


def stamp(t):
    return t.isoformat().replace("+00:00","Z")


def bounds(value,lo,hi):
    if type(value) not in {int,float} or not lo<=value<=hi or not math.isfinite(value):
        raise ValueError("Unexpected SDO metadata")
    return value


def image_metadata(x):
    ident=x["id"]
    if type(ident) is int:
        ident=str(ident)
    if not isinstance(ident,str) or not re.fullmatch(r"[1-9][0-9]{0,13}",ident):
        raise ValueError("Unexpected Helioviewer image id")
    if (x.get("name") not in {None,"AIA 335"} or x.get("width")!=4096 or x.get("height")!=4096):
        raise ValueError("Unexpected helioviewer source dimensions or channel")
    t=official_time(x["date"])
    scale=bounds(x["scale"],.4,.8)
    correction=bounds(x["scaleCorrection"],.8,1.2)
    return ident,t,scale,correction


def header(raw):
    if len(raw)>32_000:
        raise ValueError("SDO header exceeds limit")
    doc=fromstring(raw)
    if doc.tag!="meta" or len(doc.findall("fits"))!=1 or len(doc.findall("helioviewer"))!=1:
        raise ValueError("Missing SDO FITS-derived provenance")
    f=doc.find("fits")
    keys=("TELESCOP","INSTRUME","WAVELNTH","WAVEUNIT","NAXIS1","NAXIS2","DATE-OBS","CTYPE1","CTYPE2","CDELT1","CDELT2","CUNIT1","CUNIT2")
    if any(len(f.findall(k))!=1 for k in keys):
        raise ValueError("Missing or ambiguous FITS-derived fields")
    x={k:f.findtext(k) for k in keys}
    if ((x["TELESCOP"],x["WAVELNTH"],x["WAVEUNIT"],x["NAXIS1"],x["NAXIS2"])!=("SDO","335","angstrom","4096","4096")
       or not re.fullmatch(r"AIA_[1-4]",x["INSTRUME"])
       or (x["CTYPE1"],x["CTYPE2"],x["CUNIT1"],x["CUNIT2"])!=("HPLN-TAN","HPLT-TAN","arcsec","arcsec")):
        raise ValueError("Wrong SDO image channel or grid")
    t=official_time(x["DATE-OBS"])
    dx=bounds(float(x["CDELT1"]),.4,.8)
    dy=bounds(float(x["CDELT2"]),.4,.8)
    return {"observed_at":stamp(t),"instrument_camera":x["INSTRUME"],
            "axis_types":[x["CTYPE1"],x["CTYPE2"]],"source_pixel_scale_arcsec":[dx,dy]}


def extract_xml(raw):
    if not raw.startswith(JP2_SIGNATURE):
        raise ValueError("Invalid JPEG2000 signature")
    pos=0
    xml=None
    n=0
    codestream=False
    while pos<len(raw):
        if pos+8>len(raw) or n>=32:
            raise ValueError("Invalid JPEG2000 box layout")
        length,typ=struct.unpack_from(">I4s",raw,pos)
        if length==0 and typ==b"jp2c":
            length=len(raw)-pos
        if not 8<=length<=len(raw)-pos:
            raise ValueError("Truncated JPEG2000 box")
        if typ==b"xml ":
            if xml is not None or length>32_008:
                raise ValueError("Ambiguous JPEG2000 metadata")
            xml=raw[pos+8:pos+length].removesuffix(b"\x00")
        if typ==b"jp2c":
            if codestream:
                raise ValueError("Duplicate JPEG2000 codestream")
            codestream=True
        pos+=length
        n+=1
    if not xml or not codestream:
        raise ValueError("Missing JPEG2000 metadata or data")
    return xml


def verify_jp2(raw,expected):
    xml=extract_xml(raw)
    if header(xml)!=expected:
        raise ValueError("JPEG2000 embedded FITS provenance differs from requested record")
    with Image.open(BytesIO(raw)) as image:
        if image.format!="JPEG2000" or image.size!=(4096,4096):
            raise ValueError("Undeclared JPEG2000 dimensions")
        image.load()
        extremes=image.getextrema()
        if (not isinstance(extremes,tuple) or image.mode not in {"L","I;16","I;16B","I"}
                or len(extremes)!=2 or extremes[0]==extremes[1]):
            raise ValueError("Unexpected or uniform SDO browse image")
        mode=image.mode
    return {"browse_verified":True,"browse_media_type":"image/jp2","browse_mode":mode,
            "browse_bytes":len(raw),"browse_sha256":hashlib.sha256(raw).hexdigest(),
            "embedded_metadata_sha256":hashlib.sha256(xml).hexdigest()}


def get_sdo_observation(when:datetime,channel:Literal["335"]="335",max_delta_seconds:int=90,
                        verify_browse:bool=False)->dict[str,Any]:
    """Find a time-bounded SDO AIA 335 Å browse frame, optionally verifying the original Helioviewer JP2."""
    if when.tzinfo is None or when.utcoffset() is None or channel!="335":
        raise ValueError("Supply a timezone-aware observation timestamp and the AIA 335 channel")
    if type(max_delta_seconds) is not int or not 0<=max_delta_seconds<=900:
        raise ValueError("Use max_delta_seconds from 0 to 900")
    utc=when.astimezone(timezone.utc)
    req={"date":utc.strftime("%Y-%m-%dT%H:%M:%SZ"),"sourceId":CHANNEL_ID}
    warnings=["Helioviewer emits an intermediary browse image, not a calibrated FITS science product.",
              "NASA SDO browse products are not for scientific analysis or publication without PI consent."]
    try:
        info=http_json(BASE+"getClosestImage/",params=req,cap=48_000)
        if not info:
            return result("empty",source="sdo",results=[])
        ident,rounded,scale,correction=image_metadata(info)
        if abs((rounded-utc).total_seconds())>max_delta_seconds+1:
            return result("empty",source="sdo",results=[],warnings=["Nearest available browse frame exceeds time tolerance."])
        raw_header=http_bytes(BASE+"getJP2Header/",params={"id":ident},cap=32_000)
        fields=header(raw_header)
        observed=official_time(fields["observed_at"])
        delta=(observed-utc).total_seconds()
        if abs((rounded-observed).total_seconds())>1.1 or abs(scale*correction-fields["source_pixel_scale_arcsec"][0])>.02:
            raise ValueError("Helioviewer catalogue and exact FITS-derived header disagree")
        if abs(delta)>max_delta_seconds:
            return result("empty",source="sdo",results=[],warnings=["Nearest available browse frame exceeds time tolerance."])
        browse_req={"date":stamp(rounded),"sourceId":CHANNEL_ID}
        proof={"browse_verified":False}
        if verify_browse:
            try:
                data=http_bytes(BASE+"getJP2Image/",params=browse_req,cap=9_000_000,timeout=20)
                proof=verify_jp2(data,fields)
            except (UpstreamError,ValueError,ParseError,DefusedXmlException,OSError,TypeError):
                warnings.append("Browse bytes could not be independently checked. Only the exact-id metadata was verified.")
        row={"source":"sdo","product_id":ident,"observation_id":ident,"dataset_id":"SDO AIA 335",
             "provider_route":"helioviewer_preview","kind":"browse_metadata","product_kind":"rendered_browse",
             "wavelength_angstrom":335,"requested_at":stamp(utc),"offset_seconds":delta,
             "width_pixels":4096,"height_pixels":4096,"catalogue_time_utc":stamp(rounded),
             "source_url":BASE+"getJP2Header/?"+urlencode({"id":ident}),
             "browse_source_url":BASE+"getJP2Image/?"+urlencode(browse_req),
             "documentation":DOC,"rights_reference":POLICY,"attribution":CREDIT,
             "science_archive":ACCESS,"calibrated_fits_retrieved":False,
             "header_sha256":hashlib.sha256(raw_header).hexdigest(),**fields,**proof}
        row["record_id"]=remember("sdo",ident,{k:v for k,v in row.items() if k not in {"requested_at","offset_seconds"}})
        return result("partial" if verify_browse and not proof["browse_verified"] else "success",
                      source="sdo",results=[row],warnings=warnings)
    except UpstreamError as e:return upstream_result(e,"sdo")
    except (ValueError,KeyError,TypeError,ParseError,DefusedXmlException):
        return result("unexpected_response",source="sdo",results=[],warnings=["Solar browse metadata did not match the expected AIA 335 observation."])
