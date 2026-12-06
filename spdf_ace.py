"""Bounded original CDAWeb HAPI observations from ACE MAG (AC_H0_MFI only)."""
from datetime import datetime, timezone
import hashlib
import json
import math
import re
from typing import Any, Literal

from core import http_bytes, remember, result, UpstreamError, upstream_result

SOURCE = "spdf"
ENDPOINT = "https://cdaweb.gsfc.nasa.gov/hapi/data"
DOI = "10.48322/e0dc-0h53"
DOC = "https://spase-metadata.org/NASA/NumericalData/ACE/MAG/L2/PT16S"
POLICY = "https://izw1.caltech.edu/ACE/ASC/level2/policy_lvl2.html"
ARCHIVE_POLICY = "https://spdf.gsfc.nasa.gov/data_use_policy.html"
ORIGINALS = "https://spdf.gsfc.nasa.gov/pub/data/ace/mag/level_2_cdaweb/mfi_h0/"
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z")
FILL = -1e31
# The producer currently leaves its data array open on empty requests. Recognize only
# this exact bounded known tail, then validate the complete remaining header normally.
EMPTY_TAIL = re.compile(rb'"data"\s*:\s*\[\s*,\s*"status"\s*:\s*\{\s*"code"\s*:\s*1201\s*,\s*"message"\s*:\s*"OK - no data for time range"\s*\}\s*\}\s*\Z')


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON field")
        obj[key] = value
    return obj


def _no_constant(_):
    raise ValueError("Non-finite JSON constant")


def _number(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("Invalid ACE measurement")
    return None if value == FILL else value


def _parse(raw, start, end, vector):
    patched, n = EMPTY_TAIL.subn(b'"data":[]}', raw)
    body = json.loads(patched, object_pairs_hook=_unique, parse_constant=_no_constant)
    status = body["status"]["code"]
    if body["HAPI"] != "2.0" or body.get("format") != "json" or status not in (1200, 1201) or (n and status != 1200):
        raise ValueError("Unexpected HAPI envelope")
    params = body["parameters"]
    if len(params) != (3 if vector else 2):
        raise ValueError("Unexpected HAPI column count")
    t = params[0]
    if (t["name"],t["units"],t["type"],t["length"],t["fill"]) != ("Time","UTC","isotime",24,None):
        raise ValueError("Unexpected HAPI time format")
    for p, name, size in zip(params[1:], ("Magnitude","BGSEc"), (None,[3])):
        if (p["name"],p["units"],p["type"],p.get("size")) != (name,"nT","double",size) or float(p["fill"]) != FILL:
            raise ValueError("Unexpected ACE units, fill or shape")
    rows = body.get("data", [] if status == 1201 else None)
    if not isinstance(rows,list) or len(rows) > 64 or (status == 1201 and rows):
        raise ValueError("Unexpected ACE data shape")
    samples = []
    last = None
    for row in rows:
        if not isinstance(row,list) or len(row) != len(params) or not TIME.fullmatch(row[0]):
            raise ValueError("Unexpected ACE row")
        timestamp = datetime.fromisoformat(row[0])
        if not start <= timestamp < end or (last is not None and timestamp <= last):
            raise ValueError("Out-of-range or duplicated ACE time")
        mag = _number(row[1])
        sample = {"observed_at":row[0],"magnitude":mag,
                  "magnitude_quality":"fill" if mag is None else ("out_of_provider_valid_range" if not 0<=mag<=500 else "not_flagged_by_range_check")}
        if vector:
            if not isinstance(row[2],list) or len(row[2]) != 3:
                raise ValueError("Invalid ACE vector shape")
            sample["gse_xyz_nt"] = [_number(v) for v in row[2]]
        samples.append(sample)
        last = timestamp
    return samples, 1201 if n else status


def get_space_plasma_timeseries(start:datetime,end:datetime,
                               dataset:Literal["AC_H0_MFI"]="AC_H0_MFI",limit:int=100,
                               include_gse_vector:bool=False)->dict[str,Any]:
    """Get observed 16-second ACE magnetic-field magnitude and optionally GSE XYZ, not plasma density or a forecast."""
    if not (start.utcoffset() is not None and end.utcoffset() is not None and
            type(limit) is int and 1<=limit<=300 and dataset=="AC_H0_MFI" and
            type(include_gse_vector) is bool):
        raise ValueError("Specify timezone-aware bounds, AC_H0_MFI, and 1–300 samples")
    start,end = start.astimezone(timezone.utc),end.astimezone(timezone.utc)
    if not 0 < (end-start).total_seconds() <= 600 or start.microsecond%1000 or end.microsecond%1000:
        raise ValueError("Specify at most ten minutes with millisecond or coarser bounds")
    s,e = (x.isoformat(timespec="milliseconds").replace("+00:00","Z") for x in (start,end))
    try:
        columns="Magnitude,BGSEc" if include_gse_vector else "Magnitude"
        raw=http_bytes(ENDPOINT,params={"id":dataset,"parameters":columns,"time.min":s,"time.max":e,
                                       "format":"json","include":"header"},
                       headers={"Accept":"application/json"},cap=65_536)
        rows, code = _parse(raw,start,end,include_gse_vector)
    except UpstreamError as exc:
        return upstream_result(exc,SOURCE)
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        return result("unexpected_response",source=SOURCE,results=[],message="CDAWeb reply did not match the bounded ACE MAG HAPI profile.")
    digest=hashlib.sha256(raw).hexdigest()
    common={"dataset_id":dataset,"source_url":DOC,"archive_endpoint":ENDPOINT,"dataset_doi":DOI,"original_cdf_directory":ORIGINALS,
            "rights_reference":POLICY,"archive_data_policy":ARCHIVE_POLICY,
            "citation":"ACE MAG instrument team and NASA SPDF/CDAWeb; ACE Level 2 dataset DOI 10.48322/e0dc-0h53.",
            "query_response_sha256":digest,"hapi_status_code":code,"interval_utc":{"start_inclusive":s,"end_exclusive":e}}
    values=[]
    if rows:
        key=f"{dataset}/{s}/{e}/{columns}/{limit}/{digest}"
        row={"source":SOURCE,"product_id":key,"title":"ACE MAG level-2 observed magnetic field",
             **common,"time_scale":"UTC","time_reference":"start_of_averaging_interval","cadence_seconds":16,"measured_units":"nT",
             "quantity":"Magnitude","vector_frame":"GSE" if include_gse_vector else None,"samples":rows[:limit]}
        row["record_id"]=remember(SOURCE,key,row)
        values.append(row)
    return result("success" if rows else "empty",source=SOURCE,results=values,
                  truncated=len(rows)>limit,provider_sample_count=len(rows),**common,
                  warnings=["ACE spacecraft observations, not Earth-surface magnetometer data, plasma density or a forecast.",
                            "Missing provider fill values are null; samples are not interpolated, and the native Q_FLAG is not included. Magnitude and the norm of the averaged vector need not agree.",
                            "See ACE Science Center acknowledgement and pre-publication guidance before publishing."])
