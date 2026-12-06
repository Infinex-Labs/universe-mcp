"""Bounded NOAA CDO daily observations using the local server's authorized token."""
import math
import os
import re
from datetime import date
from typing import Any, Literal

from auth_rules import provider_access
from request_scope import local_credentials_enabled
from ghcn_daily import DOC as GHCN_DOC, STATION_SEARCH
from core import UpstreamError, http_json, result, upstream_result

SOURCE = "noaa_ncei"
ROUTE = "cdo_v2"
DOCS = "https://www.ncei.noaa.gov/cdo-web/webservices/v2"
ENDPOINT = "https://www.ncei.noaa.gov/cdo-web/api/v2/data"
TOKEN_ENV = "UNIVERSE_NOAA_CDO_TOKEN"
GHCND = re.compile(r"GHCND:[A-Z0-9]{11}", re.ASCII)
FIELD = Literal["TMAX", "TMIN", "PRCP"]
UNITS = {"TMAX": "degrees Celsius", "TMIN": "degrees Celsius", "PRCP": "mm"}


def _access_error(status, code=None):
    access = provider_access(SOURCE, "search", ROUTE)
    messages = {
        "credential_required": "Configure an authorized NOAA CDO token in the local server’s secret environment, never in Claude or a prompt.",
        "invalid_credential": "NOAA CDO credentials are malformed or were rejected. Check the local configuration, not the chat.",
        "access_denied": "NOAA denied this operation. Check the applicable account access before retrying.",
        "rate_limited": "NOAA CDO throttled the request. Retry after the provider’s quota window resets.",
    }
    access["status"] = status
    access["message"] = messages[status]
    return result(status, source=SOURCE, route=ROUTE, upstream_status=code, access=access, results=[])


def search_noaa_cdo_daily(station: str, start: date, end: date,
                          datatypes: list[FIELD] | None = None,
                          limit: int = 20, offset: int = 1) -> dict[str, Any]:
    """Get NOAA CDO v2 GHCN Daily measurements for one station. Requires secure local configuration, not a token argument."""
    if not GHCND.fullmatch(station) or not 0 <= (end-start).days <= 31:
        raise ValueError("Use one GHCND: station ID and an interval of at most 32 days")
    if type(limit) is not int or type(offset) is not int or not 1 <= limit <= 50 or not 1 <= offset <= 100:
        raise ValueError("Use a 1–50 limit and a 1-indexed offset of at most 100")
    if datatypes is not None and (not 1 <= len(datatypes) <= 3 or any(x not in UNITS for x in datatypes)):
        raise ValueError("Select TMAX, TMIN or PRCP")
    fields = list(dict.fromkeys(datatypes or UNITS))
    if not local_credentials_enabled():
        return result("provider_credentials_disabled", source=SOURCE, route=ROUTE, results=[],
                      warnings=["The private staging service does not use local provider credentials."])
    if not station.startswith("GHCND:US"):
        return result("rights_restricted",source=SOURCE,route=ROUTE,results=[],source_url=STATION_SEARCH,
                      rights_reference=GHCN_DOC,warnings=["Use the NCEI portal for eligible direct access to non-U.S. stations. A local token does not grant redistribution rights."])
    key = os.environ.get(TOKEN_ENV, "").strip()
    if not key:
        return _access_error("credential_required")
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", key, re.ASCII):
        return _access_error("invalid_credential")
    try:
        body = http_json(ENDPOINT, params={"datasetid": "GHCND", "stationid": station,
            "datatypeid": fields, "startdate": start.isoformat(), "enddate": end.isoformat(),
            "units": "metric", "limit": limit, "offset": offset},
            headers={"token": key}, cap=350_000)
    except UpstreamError as exc:
        if exc.http_status in (401, 403, 429):
            return _access_error({401:"invalid_credential",403:"access_denied",429:"rate_limited"}[exc.http_status],
                                 exc.http_status)
        return upstream_result(exc, SOURCE)
    # NOAA documents an empty dictionary when no data matches.
    if not isinstance(body, dict) or (body and not isinstance(body.get("results"), list)):
        return result("unexpected_response", source=SOURCE, route=ROUTE, results=[])
    rows = []
    broken = 0
    for item in body.get("results", [])[:limit]:
        if not isinstance(item, dict):
            broken += 1
            continue
        kind, value = item.get("datatype"), item.get("value")
        timestamp = item.get("date")
        day = None
        if isinstance(timestamp, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}(?:Z)?)?", timestamp, re.ASCII):
            try:
                day = date.fromisoformat(timestamp[:10])
            except ValueError:
                pass
        if (not isinstance(kind, str) or kind not in fields or item.get("station") != station
                or day is None or not start <= day <= end
                or type(value) not in (int, float) or not -1e9 <= value <= 1e9 or not math.isfinite(value)):
            broken += 1
            continue
        attrs = item.get("attributes")
        rows.append({"source": SOURCE, "dataset_id": "GHCND", "station_id": station, "date": day.isoformat(),
                     "datatype": kind, "value": value, "units": UNITS[kind],
                     "provider_attributes": attrs[:80] if isinstance(attrs, str) and key not in attrs else None,
                     "source_url": "https://www.ncei.noaa.gov/products/land-based-station/global-historical-climatology-network-daily"})
    metadata = body.get("metadata")
    resultset = metadata.get("resultset") if isinstance(metadata, dict) else None
    count = resultset.get("count") if isinstance(resultset, dict) else None
    after = offset + len(body.get("results", [])[:limit])
    status = ("partial" if rows else "unexpected_response") if broken else ("success" if rows else "empty")
    return result(status, source=SOURCE, route=ROUTE, results=rows, documentation=DOCS,
                  next_offset=after if rows and type(count) is int and after <= min(count, 100) else None,
                  warnings=["Dates are reported as station daily labels. Provider quality flags are retained and must be reviewed before use."])


def register(mcp):
    mcp.tool(structured_output=True)(search_noaa_cdo_daily)
