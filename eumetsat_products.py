"""EUMETSAT anonymous OpenSearch/REST product metadata; no gated product download."""
from datetime import datetime, timezone, timedelta
import re
from typing import Any
from urllib.parse import quote

from auth_rules import provider_access
from core import UpstreamError, http_json, remember, result, upstream_result

SOURCE = "eumetsat"
SEARCH = "https://api.eumetsat.int/data/search-products/2.0.0/os"
BROWSE = "https://api.eumetsat.int/data/browse/2.0.0/collections/"
DOCS = "https://user.eumetsat.int/api-definitions/data-store-browse-api"
COLL = re.compile(r"EO:EUM:DAT:[A-Z0-9:_-]{1,48}", re.ASCII)
PROD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:+-]{0,239}", re.ASCII)


def utc(value):
    if not isinstance(value,str) or len(value)>40:
        return None
    try:
        day=datetime.fromisoformat(value)
        return day.astimezone(timezone.utc) if day.utcoffset() is not None else None
    except (ValueError,OverflowError):
        return None


def iso(dt):
    return dt.isoformat().replace("+00:00","Z")


def string(value, limit=80):
    return value if isinstance(value,str) and len(value)<=limit and all(ord(c)>=32 for c in value) else None


def detail_url(coll, product):
    return BROWSE+quote(coll,safe="")+"/products/"+quote(product,safe="")


def _parse_feature(row, coll, expected_id=None):
    if not isinstance(row,dict) or row.get("type")!="Feature" or not isinstance(row.get("properties"),dict):
        return None
    prop=row["properties"]
    pid=row.get("id")
    if (not isinstance(pid,str) or not PROD.fullmatch(pid) or prop.get("identifier")!=pid
            or prop.get("parentIdentifier")!=coll or (expected_id is not None and pid!=expected_id)):
        return None
    window=prop.get("date")
    if not isinstance(window,str) or len(window)>81 or window.count("/")!=1:
        return None
    start,end=map(utc,window.split("/"))
    if start is None or end is None or start>end:
        return None
    acquisition=prop.get("acquisitionInformation")
    first=acquisition[0] if isinstance(acquisition,list) and acquisition and isinstance(acquisition[0],dict) else {}
    platform=first.get("platform")
    instrument=first.get("instrument")
    product=prop.get("productInformation")
    modified=utc(prop.get("updated"))
    out={"source":SOURCE,"dataset_id":coll,"product_id":pid,"observed_at":iso(start),
         "observed_until":iso(end),"catalogue_updated_at":iso(modified) if modified else None,
         "product_title":string(prop.get("title"),240),"product_type":string(product.get("productType")) if isinstance(product,dict) else None,
         "platform":string(platform.get("platformShortName")) if isinstance(platform,dict) else None,
         "instrument":string(instrument.get("instrumentShortName")) if isinstance(instrument,dict) else None,
         "source_url":detail_url(coll,pid)+"?format=json","product_kind":"metadata_only"}
    return out,start,end


def _remember(row):
    row["record_id"]=remember(SOURCE,row["dataset_id"]+"/"+row["product_id"],row)
    return row


def search_eumetsat_products(collection_id:str,start:datetime,end:datetime,
                             limit:int=5,start_index:int=0)->dict[str,Any]:
    """Discover public EUMETSAT product metadata for a collection and exact UTC time interval. No downloads."""
    if not COLL.fullmatch(collection_id):
        raise ValueError("Use an exact EUMETSAT collection ID")
    if start.utcoffset() is None or end.utcoffset() is None:
        raise ValueError("Use timezone-aware timestamps")
    start,end=start.astimezone(timezone.utc),end.astimezone(timezone.utc)
    if not timedelta(0)<end-start<=timedelta(days=7) or not 1<=limit<=10 or not 0<=start_index<=200:
        raise ValueError("Use a positive interval of at most 7 days; 1–10 results, index 0–200")
    try:
        body=http_json(SEARCH, params={"pi":collection_id,"dtstart":iso(start),"dtend":iso(end),
                                      "c":limit,"si":start_index,"format":"json"},cap=1_300_000)
    except UpstreamError as exc:
        return upstream_result(exc,SOURCE)
    if (not isinstance(body,dict) or body.get("type")!="FeatureCollection"
            or not isinstance(body.get("features"),list) or type(body.get("startIndex")) is not int
            or body["startIndex"]!=start_index):
        return result("unexpected_response",source=SOURCE,results=[])
    features=body["features"][:limit]
    rows=[]
    seen=set()
    for feature in features:
        hit=_parse_feature(feature,collection_id)
        if not hit:
            continue
        row,actual_start,actual_end=hit
        # OpenSearch uses interval overlap: a product can end after the requested interval.
        if actual_end<start or actual_start>end or row["product_id"] in seen:
            continue
        seen.add(row["product_id"])
        rows.append(_remember(row))
    total=body.get("totalResults")
    total=total if type(total) is int and total>=0 else None
    after=start_index+len(features)
    cursor=after if features and after<=200 and total is not None and after<total else None
    status=("partial" if cursor is not None or len(rows)<len(features) else "success") if rows else (
        "partial" if cursor is not None else "empty" if not features else "unexpected_response")
    return result(status,source=SOURCE,results=rows,next_start_index=cursor,total_matches_reported=total,
                  query_interval_utc=[iso(start),iso(end)],documentation=DOCS,
                  product_access=provider_access(SOURCE,"download"),
                  warnings=["Public metadata only. Product time can overlap rather than fit entirely inside the requested interval. Download eligibility and data reuse are separate."])


def get_eumetsat_product(collection_id:str,product_id:str)->dict[str,Any]:
    """Resolve one exact EUMETSAT product's public metadata, without using asset URLs or credentials."""
    if not COLL.fullmatch(collection_id) or not PROD.fullmatch(product_id):
        raise ValueError("Use exact EUMETSAT collection and native product IDs, not URLs")
    try:
        body=http_json(detail_url(collection_id,product_id),params={"format":"json"},cap=1_000_000)
    except UpstreamError as exc:
        return upstream_result(exc,SOURCE)
    hit=_parse_feature(body,collection_id,product_id)
    if not hit:
        return result("unexpected_response",source=SOURCE,results=[])
    return result("success",source=SOURCE,results=[_remember(hit[0])],product_access=provider_access(SOURCE,"download"),
                  warnings=["This is an official Browse metadata record, not the downloadable data product."])


def register(mcp):
    for fn in (search_eumetsat_products,get_eumetsat_product):
        mcp.tool(structured_output=True)(fn)
