"""Bounded FIRMS Area API adapter. A key is loaded only from local secret configuration."""
import csv
import io
import math
import os
import re
from datetime import date
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from auth_rules import provider_access
from verify import NoRedirect
from request_scope import local_credentials_enabled

UPSTREAM = "https://firms.modaps.eosdis.nasa.gov/api/area/csv/"
REFERENCE = "https://firms.modaps.eosdis.nasa.gov/api/area/"
MAX_BYTES = 500_000

def credential_problem(status: str):
    rule=provider_access("nasa_firms","search")
    rule["status"]=status
    messages={
       "credential_required":"NASA FIRMS needs a MAP_KEY. Create one at NASA, add it in local secret configuration, then retry. Do not paste it here.",
       "invalid_credential":"The FIRMS key was rejected or is not in the expected format. Replace it through local secret configuration, not chat.",
       "rate_limited":"The FIRMS quota was reached. Retry after the quota window resets.",
       "access_denied":"NASA denied this request. Review provider access; do not assume a replacement key grants permission."
    }
    rule["message"]=messages[status]
    return {"status":status,"source":"nasa_firms","access":rule,"results":[]}

def get_hotspots(west: float, south: float, east: float, north: float,
                 days: int, limit: int, start: date | None):
    if not all(map(math.isfinite,(west,south,east,north))) or not (
        -180<=west<east<=180 and -90<=south<north<=90 and east-west<=3 and north-south<=3):
        raise ValueError("Use a finite, non-wrapping bounding box no larger than 3 by 3 degrees")
    if not 1<=days<=5 or not 1<=limit<=50:
        raise ValueError("Use 1–5 days and 1–50 results")
    if not local_credentials_enabled():
        return {"status":"provider_credentials_disabled","source":"nasa_firms","results":[],
                "warnings":["The private staging service does not use local provider credentials."]}
    key=os.environ.get("UNIVERSE_FIRMS_MAP_KEY","").strip()
    if not key:
        return credential_problem("credential_required")
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}",key):
        return credential_problem("invalid_credential")
    coords=",".join(f"{x:.5f}" for x in (west,south,east,north))
    product="VIIRS_NOAA20_NRT"
    path=f"{key}/{product}/{coords}/{days}" + (f"/{start.isoformat()}" if start else "")
    req=Request(UPSTREAM + path,headers={"Accept":"text/csv","User-Agent":"UniverseMCPPrototype/0.2"})
    try:
        with build_opener(NoRedirect()).open(req,timeout=10) as response:
            raw=response.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:
            return {"status":"error","source":"nasa_firms","message":"Response too large. Narrow the region or time window."}
        body=raw.decode("utf-8-sig")
        prefix=body[:1000].lower()
        if "map key" in prefix or "map_key" in prefix or "mapkey" in prefix:
            if "limit" in prefix or "quota" in prefix:
                return credential_problem("rate_limited")
            if "invalid" in prefix or "not valid" in prefix or "not found" in prefix:
                return credential_problem("invalid_credential")
        reader=csv.DictReader(io.StringIO(body))
        if not {"latitude","longitude","acq_date","acq_time"}.issubset(reader.fieldnames or []):
            return {"status":"error","source":"nasa_firms","message":"FIRMS returned an unexpected format."}
        results=[]
        truncated=False
        for row in reader:
            if len(results)==limit:
                truncated=True
                break
            results.append({k:row.get(k) for k in ("latitude","longitude","acq_date","acq_time","confidence","frp","satellite")})
        return {"status":"partial" if truncated else ("success" if results else "empty"),
                "source":"nasa_firms","dataset_id":product,"source_url":REFERENCE,"results":results,
                "warnings":["Near-real-time satellite hotspot detections are not independent confirmation of a fire. Acquisition time is UTC."]}
    except HTTPError as err:
        with err:
            if err.code==400 and err.fp is not None:
                try:
                    reason = err.read(129)
                    invalid_key = len(reason) <= 128 and reason.strip() == b"Invalid MAP_KEY."
                except (URLError, OSError, HTTPException):
                    invalid_key = False
                if invalid_key:
                    return credential_problem("invalid_credential")
            if err.code==401: return credential_problem("invalid_credential")
            if err.code==403: return credential_problem("access_denied")
            if err.code==429: return credential_problem("rate_limited")
        return {"status":"error","source":"nasa_firms","upstream_status":err.code,
                "message":"Unexpected FIRMS response; use official documentation to review access."}
    except (URLError, OSError, UnicodeError, ValueError):
        return {"status":"error","source":"nasa_firms","message":"FIRMS request unavailable or invalid response."}
