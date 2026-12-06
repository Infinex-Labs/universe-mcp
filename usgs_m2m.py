"""Bounded USGS M2M scene metadata for a separately authorized local account."""
from __future__ import annotations

from datetime import date, datetime
import math
import os
import re
from threading import BoundedSemaphore
from typing import Any

from auth_rules import provider_access
from core import UpstreamError, http_json, result
from request_scope import local_credentials_enabled

SOURCE = "usgs_earthexplorer"
ROUTE = "m2m"
BASE = "https://m2m.cr.usgs.gov/api/api/json/stable/"
PROVIDER_HOME = "https://m2m.cr.usgs.gov/"
MANUAL = "https://www.usgs.gov/software/everything-scene-search-machine-machine"
DATASET = "landsat_ot_c2_l2"
OP_ENV = "UNIVERSE_USGS_M2M_ENABLED"
USER_ENV = "UNIVERSE_USGS_M2M_USERNAME"
TOKEN_ENV = "UNIVERSE_USGS_M2M_APP_TOKEN"
LIMIT = BoundedSemaphore(2)
DISPLAY = re.compile(r"LC0[89]_L2S[PR]_\d{6}_\d{8}_\d{8}_02_(?:T1|T2|RT)", re.ASCII)
ENTITY = re.compile(r"L(?P<instrument>[COT])0?(?P<satellite>[89])(?P<wrs>\d{6})(?P<year>\d{4})(?P<doy>\d{3})[0-9A-Z]{0,8}", re.ASCII)
AUTH_ERRORS = {"AUTH_INVALID", "AUTH_REQUIRED", "AUTH_KEY_INVALID", "AUTH_TOKEN_INVALID", "INVALID_CREDENTIALS", "AUTH_TOKEN_EXPIRED"}
PERMISSION_ERRORS = {"ACCESS_DENIED", "AUTH_UNAUTHORIZED", "UNAUTHORIZED", "PERMISSION_DENIED"}


class ProviderFailure(Exception):
    def __init__(self, status: str, http_status: int | None = None):
        self.status = status
        self.http_status = http_status


def _call(operation: str, payload: dict, api_key: str | None = None) -> dict | str | None:
    # Callers never choose a URL. Never cache even login POSTs (the secret is in
    # JSON, not a header), and do not forward any response error message.
    if operation not in {"login-token", "scene-search", "logout"}:
        raise ValueError("Unknown local operation")
    try:
        data = http_json(BASE + operation, payload=payload,
                         headers={"X-Auth-Token": api_key} if api_key else None,
                         cap=450_000 if operation == "scene-search" else 12000, cache=False)
    except UpstreamError as exc:
        status = exc.status
        if exc.http_status in (401, 403):
            status = ("invalid_credential" if operation == "login-token" and exc.http_status == 401 else
                      "session_rejected_or_expired" if exc.http_status == 401 else "access_denied")
        raise ProviderFailure(status, exc.http_status) from None
    if not isinstance(data, dict) or "errorCode" not in data:
        raise ProviderFailure("unexpected_response")
    code = data["errorCode"]
    if code is not None:
        if isinstance(code, str) and code in AUTH_ERRORS:
            status = "invalid_credential" if operation == "login-token" else "session_rejected_or_expired"
        elif isinstance(code, str) and code in PERMISSION_ERRORS:
            status = "access_denied"
        elif code in ("RATE_LIMIT", "RATE_LIMIT_EXCEEDED", "TOO_MANY_REQUESTS"):
            status = "rate_limited"
        else:
            status = "provider_rejected"
        raise ProviderFailure(status)
    if "data" not in data:
        raise ProviderFailure("unexpected_response")
    return data["data"]


def _day(text: object) -> date | None:
    if not isinstance(text, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,7})?(?:Z)?)?", text):
        return None
    try:
        return datetime.fromisoformat(text).date() if len(text) > 10 else date.fromisoformat(text)
    except ValueError:
        return None


def _row(value: object, start: date, end: date, max_cloud: float) -> dict | None:
    if not isinstance(value, dict):
        return None
    entity, display = value.get("entityId"), value.get("displayId")
    identity = ENTITY.fullmatch(entity) if isinstance(entity, str) else None
    if not identity or not isinstance(display, str) or not DISPLAY.fullmatch(display):
        return None
    try:
        day = datetime.strptime(display.split("_")[3], "%Y%m%d").date()
    except ValueError:
        return None
    temporal = value.get("temporalCoverage")
    upstream_day = _day(temporal.get("startDate") if isinstance(temporal, dict) else value.get("acquisitionDate"))
    if (not start <= day <= end or upstream_day != day or display[3] != identity["satellite"]
            or display[1] != identity["instrument"] or display.split("_")[2] != identity["wrs"]
            or day.strftime("%Y%j") != identity["year"] + identity["doy"]):
        return None
    cloud = value.get("cloudCover")
    if type(cloud) not in (float, int) or not math.isfinite(cloud) or not 0 <= cloud <= max_cloud:
        # Do not call an unknown cloud percentage 'clear'. Cloud cover is a
        # provider scene statistic, not a measurement over the requested bbox.
        return None
    return {"source": SOURCE, "dataset_id": DATASET, "product_id": display,
            "native_entity_id": entity, "acquired_date": day.isoformat(),
            "scene_cloud_cover_percent": cloud, "source_url": PROVIDER_HOME}


def _page(data: object, start: date, end: date, max_cloud: float, offset: int, limit: int):
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise ProviderFailure("unexpected_response")
    items = data["results"]
    if len(items) > limit:
        raise ProviderFailure("unexpected_response")
    if type(data.get("recordsReturned")) is not int or data["recordsReturned"] != len(items):
        raise ProviderFailure("unexpected_response")
    next_start = data.get("nextRecord")
    if next_start is not None and (type(next_start) is not int or next_start < 0 or
                                   next_start > 0 and (not items or next_start != offset + len(items))):
        raise ProviderFailure("unexpected_response")
    # Do not blindly follow an upstream URL or cursor; M2M documents a numeric nextRecord.
    next_offset = next_start if next_start is not None and 0 < next_start <= 500 else None
    rows = []
    seen = set()
    for item in items:
        row = _row(item, start, end, max_cloud)
        if row and row["product_id"] not in seen:
            seen.add(row["product_id"])
            rows.append(row)
    return rows, len(items)-len(rows), next_offset


def _no_access(status: str, upstream_status=None):
    public = provider_access(SOURCE, "search", ROUTE)
    return result(status, source=SOURCE, route=ROUTE, results=[], access=public, upstream_status=upstream_status)


def search_usgs_m2m_landsat(west: float, south: float, east: float, north: float, start: date, end: date,
                            max_cloud: float = 30, offset: int = 1, limit: int = 10) -> dict[str, Any]:
    """Search Landsat 8/9 Level-2 metadata using an authorized local USGS M2M account. No token fields or downloads."""
    if (not all(math.isfinite(v) for v in (west,south,east,north,max_cloud))
            or not (-180 <= west < east <= 180 and -90 <= south < north <= 90)
            or not (east-west <= 5 and north-south <= 5 and 0 <= max_cloud <= 100)
            or not (date(2013, 2, 11) <= start <= end and (end-start).days <= 366)
            or type(limit) is not int or type(offset) is not int
            or not (1 <= limit <= 25 and 1 <= offset <= 500)):
        return result("invalid_request", source=SOURCE, route=ROUTE, results=[],
                      message="Use a nonwrapping WGS84 box up to 5° by 5°, up to one year since Landsat 8 began, and 1–25 rows.")
    if not local_credentials_enabled():
        return _no_access("provider_credentials_disabled")
    if os.environ.get(OP_ENV, "") != "1":
        return _no_access("provider_not_enabled")
    username, token = os.environ.get(USER_ENV, ""), os.environ.get(TOKEN_ENV, "")
    if not username or not token:
        return _no_access("credential_required")
    if not re.fullmatch(r"[!-~]{1,128}", username, re.ASCII) or not re.fullmatch(r"[!-~]{16,256}", token, re.ASCII):
        return _no_access("invalid_credential")
    if not LIMIT.acquire(timeout=2):
        return _no_access("server_busy")
    key = None
    cleanup = "no_session_issued"
    try:
        candidate = _call("login-token", {"username": username, "token": token})
        if not isinstance(candidate, str) or not re.fullmatch(r"[A-Za-z0-9._~+/=-]{16,256}", candidate, re.ASCII):
            raise ProviderFailure("unexpected_response")
        key = candidate
        payload = {"datasetName": DATASET, "maxResults": limit, "startingNumber": offset,
                   "metadataType": "summary",
                   "sceneFilter": {
                       "spatialFilter": {"filterType":"mbr","lowerLeft":{"latitude":south,"longitude":west},
                                         "upperRight":{"latitude":north,"longitude":east}},
                       "acquisitionFilter": {"start":start.isoformat(),"end":end.isoformat()},
                       "cloudCoverFilter":{"min":0,"max":max_cloud,"includeUnknown":False},
                   }}
        rows, malformed, next_offset = _page(_call("scene-search", payload, key), start, end, max_cloud, offset, limit)
        status = ("partial" if rows else "unexpected_response") if malformed else ("success" if rows else "empty")
        answer = result(status, source=SOURCE, route=ROUTE, dataset_id=DATASET,
                        results=rows, next_offset=next_offset, omitted_rows=malformed, documentation=MANUAL,
                        warnings=["Reported cloud cover is for the scene. No cloud fraction over the requested box, private archive storage or download is performed."])
    except ProviderFailure as exc:
        answer = _no_access(exc.status, exc.http_status)
    finally:
        try:
            if key is not None:
                try:
                    _call("logout", {}, key)
                    cleanup = "completed"
                except ProviderFailure:
                    cleanup = "logout_unverified"
        finally:
            LIMIT.release()
    answer["session_cleanup"] = cleanup
    return answer


def register(mcp):
    mcp.tool(structured_output=True)(search_usgs_m2m_landsat)
