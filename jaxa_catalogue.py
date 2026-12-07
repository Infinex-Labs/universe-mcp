"""Public JAXA G-Portal CSW collection discovery. No login or asset fetch."""
import re
from typing import Any
from urllib.parse import urlencode
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from core import UpstreamError, http_bytes, remember, result, upstream_result

SOURCE = "jaxa_gportal"
DOCS = "https://eolp.jaxa.jp/webapi/references/csw.html"
PORTAL = "https://www.gportal.jaxa.jp/gpr/?lang=en"
# Fixed, provider-verified citation; never construct links from arbitrary CSW fields.
REFERENCES = {
    "ADEOS_OCTS_L2_RTC_SST": (
        "10.57746/EO.01gs73ap5hwekq1tbqc58m3k41",
        "https://eolp.jaxa.jp/ADEOS_OCTS_L2_RTC_SST.html",
    ),
}
ENDPOINT = "https://gpwos1.jaxa.jp/examind/api/WS/csw/preview/opensearch"
CSW3 = "{http://www.opengis.net/cat/csw/3.0}"
CSW2 = "{http://www.opengis.net/cat/csw/2.0.2}"
DC = "{http://purl.org/dc/elements/1.1/}"
DCT = "{http://purl.org/dc/terms/}"
TOKEN = re.compile(r"[A-Za-z0-9_.+-]{1,180}", re.ASCII)


def clean_text(value, cap):
    if not isinstance(value, str):
        return None
    return " ".join(value.split())[:cap] or None


def nonnegative(value):
    return int(value) if isinstance(value, str) and re.fullmatch(r"[0-9]{1,9}", value, re.ASCII) else None


def search_jaxa_collections(query: str, limit: int = 5, start_position: int = 1) -> dict[str, Any]:
    """Search public JAXA dataset collection metadata by plain keywords. Not a granule query or a download."""
    term = " ".join(query.split())
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _().-]{1,59}", term, re.ASCII):
        raise ValueError("Use 2–60 plain English catalogue keyword characters")
    if type(limit) is not int or type(start_position) is not int or not (1 <= limit <= 10 and 1 <= start_position <= 200):
        raise ValueError("Use 1–10 results and a 1-indexed starting position of at most 200")
    params = {"service":"CSW","version":"3.0.0","q":term,"maxRecords":limit,"startPosition":start_position}
    try:
        raw = http_bytes(ENDPOINT, params=params, headers={"Accept":"application/xml"}, cap=600_000)
        root = fromstring(raw)
    except UpstreamError as exc:
        return upstream_result(exc, SOURCE)
    except (ParseError, DefusedXmlException):
        return result("unexpected_response", source=SOURCE, results=[])
    if root.tag != CSW3+"GetRecordsResponse":
        return result("unexpected_response", source=SOURCE, results=[])
    matches = root.find(CSW3+"SearchResults")
    if matches is None:
        return result("unexpected_response", source=SOURCE, results=[])
    response_url = ENDPOINT+"?"+urlencode(params)
    rows, seen = [], set()
    candidates = list(matches)
    for record in candidates[:limit]:
        if record.tag not in (CSW2+"Record", CSW3+"Record"):
            continue
        identity = clean_text(record.findtext(DC+"identifier"), 181)
        title = clean_text(record.findtext(DC+"title"), 300)
        if not identity or not TOKEN.fullmatch(identity) or identity in (".","..") or identity in seen or not title:
            continue
        seen.add(identity)
        row = {"source":SOURCE,"provider_route":"gportal","product_kind":"collection_metadata",
               "product_id":identity,"dataset_id":identity,"title":title,
               "metadata_modified":clean_text(record.findtext(DCT+"modified"),64),
               "source_url":response_url,"portal_url":PORTAL,"access":"public_metadata_only"}
        if identity in REFERENCES:
            row["doi"], row["citation_url"] = REFERENCES[identity]
        row["record_id"] = remember(SOURCE, identity, row)
        rows.append(row)
    after = nonnegative(matches.get("nextRecord"))
    total = nonnegative(matches.get("numberOfRecordsMatched"))
    if rows:
        status = "success" if len(rows) == min(len(candidates),limit) else "partial"
    else:
        status = "empty" if not candidates and total is not None else "unexpected_response"
    return result(status, source=SOURCE, results=rows, total_matches_reported=total,
                  next_position=after if after and start_position < after <= 200 else None,
                  warnings=["Collection metadata only. Granule availability, download authorization and product reuse terms are separate."],
                  documentation=DOCS)


def register(mcp):
    mcp.tool(structured_output=True)(search_jaxa_collections)
