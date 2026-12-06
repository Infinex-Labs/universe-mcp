"""Bounded NOAA/NCEI daily climate observations and native quality attributes."""
from datetime import date
import hashlib
import json
import re
from typing import Any

from core import UpstreamError, http_bytes, remember, result, upstream_result

SOURCE="noaa_ncei"
ROUTE="access_data_service"
URL="https://www.ncei.noaa.gov/access/services/data/v1"
DOC="https://www.ncei.noaa.gov/pub/data/cdo/documentation/GHCND_documentation.pdf"
DATASET="https://www.ncei.noaa.gov/metadata/geoportal/rest/metadata/item/gov.noaa.ncdc:C00861/html"
STATION_SEARCH="https://www.ncei.noaa.gov/access/search/find-a-station/"
UNITS={"TMAX":"degrees Celsius","TMIN":"degrees Celsius","PRCP":"mm"}
DOI="10.7289/V5D21VHZ"


def _decode(value, raw_attrs, name):
    if value is None or value=="":
        if raw_attrs not in ("",None):
            raise ValueError("Attributes without a value")
        return None, None
    if (not isinstance(value,str) or not re.fullmatch(r"-?[0-9]{1,5}(?:\.[0-9]{1,3})?",value) or
            not isinstance(raw_attrs,str)):
        raise ValueError("Unexpected NOAA measurement/attribute types")
    attrs=raw_attrs.split(",")
    if len(attrs) not in (3,4) or any(not re.fullmatch(r"[A-Za-z0-9 ]?",x) for x in attrs[:3]):
        raise ValueError("Unexpected NOAA flag format")
    code=None
    if len(attrs)==4 and attrs[3]:
        code=attrs[3]
        if not re.fullmatch(r"(?:[01][0-9]|2[0-3])[0-5][0-9]|2400",code):
            raise ValueError("Invalid native observation time")
    val=float(value)
    if (name=="PRCP" and not 0<=val<=3000) or (name!="PRCP" and not -100<=val<=100):
        raise ValueError("Unusable or missing-sentinel NOAA value")
    m,q,s=(x.strip() or None for x in attrs[:3])
    return value, {"measurement_flag":m,"quality_flag":q,"source_flag":s,
                   "observation_time_code":code,"is_trace":m=="T","provider_raw":raw_attrs}


def search_noaa_climate(station: str, start: date, end: date, limit: int=10) -> dict[str,Any]:
    """Get public GHCN-Daily station-date observations and flags for a U.S. station. Non-U.S. routes are link-out."""
    if not re.fullmatch(r"[A-Z0-9]{11}",station) or not 0 <= (end-start).days <= 31 or type(limit) is not int or not 1<=limit<=20:
        raise ValueError("Use an eleven-character GHCN station ID, at most 32 dates, and a limit of 1–20.")
    if not station.startswith("US"):
        return result("rights_restricted",source=SOURCE,route=ROUTE,results=[],source_url=STATION_SEARCH,
                      rights_reference=DOC,warnings=["NCEI flags redistribution limits for non-U.S. stations. Use the supplied official station search link for eligible direct access."])
    try:
        wire=http_bytes(URL,params={"dataset":"daily-summaries","stations":station,"startDate":start.isoformat(),
                "endDate":end.isoformat(),"format":"json","units":"metric","dataTypes":"TMAX,TMIN,PRCP","includeAttributes":"true"},
                headers={"Accept":"application/json"},cap=80_000)
        value=json.loads(wire)
        if not isinstance(value,list) or len(value)>1+(end-start).days:
            raise ValueError("Unexpected NCEI daily row count")
        days={}
        seen=set()
        for row in value:
            day=date.fromisoformat(row["DATE"])
            if row["STATION"]!=station or row["DATE"]!=day.isoformat() or not start<=day<=end or day in seen:
                raise ValueError("Unexpected station, date, or duplicate NOAA observation")
            seen.add(day)
            decoded={key:_decode(row.get(key),row.get(key+"_ATTRIBUTES"),key) for key in UNITS}
            native={k:v[0] for k,v in decoded.items()}
            if all(v is None for v in native.values()):
                continue
            flags={k:v[1] for k,v in decoded.items()}
            days[day]=(native,flags)
    except UpstreamError as exc:
        return upstream_result(exc,SOURCE)
    except (ValueError,KeyError,TypeError,AttributeError,RecursionError):
        return result("unexpected_response",source=SOURCE,route=ROUTE,results=[],warnings=["NOAA response did not match the selected domestic GHCN-Daily profile."])
    rows=[]
    for day,(native,flags) in sorted(days.items())[:limit]:
        revision=hashlib.sha256(json.dumps([native,flags],sort_keys=True,separators=(",",":")).encode()).hexdigest()
        pid=f"{station}/{day}/{revision}"
        row={"source":SOURCE,"station":station,"observed_at":day.isoformat(),"observation_date":day.isoformat(),
             "time_reference":"station_daily_label_not_utc_timestamp","native":native,"quality_attributes":flags,
             "dataset_id":"GHCND/v3","dataset_doi":DOI,"source_url":DATASET,"rights_reference":DOC,
             "product_id":pid}
        rows.append({**row,"record_id":remember(SOURCE,pid,row)})
    return result("success" if rows else "empty",source=SOURCE,route=ROUTE,results=rows,units=UNITS,
                  truncated=len(days)>limit,query_response_sha256=hashlib.sha256(wire).hexdigest(),
                  original_station_file=f"https://www.ncei.noaa.gov/pub/data/ghcn/daily/all/{station}.dly",
                  warnings=["Trace precipitation is not an exact zero; consult the trace and quality flags. Station dates and HHMM codes are native labels, not UTC timestamps. Cite the named GHCN-Daily dataset and subset."])
