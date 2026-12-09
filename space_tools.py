"""Bounded read-only planetary, heliophysics, natural-body and mission tools."""
import csv
import hashlib
import json
import math
import re
from datetime import date, datetime, timedelta
from threading import Lock
from typing import Any, Literal
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from core import UpstreamError, http_bytes, http_json, remember, result

PDS = "https://pds.mcp.nasa.gov/api/search/1/products"
ASTROGEO = "https://stac.astrogeology.usgs.gov/api/search"
DONKI = "https://ccmc.gsfc.nasa.gov/DONKI-API/get"
DONKI_SITE = "https://ccmc.gsfc.nasa.gov"
DONKI_RULES = DONKI_SITE + "/tools/DONKI/#donki-rules-of-the-road"
SWPC = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json"
SBDB = "https://ssd-api.jpl.nasa.gov/sbdb.api"
SBQ = "https://ssd-api.jpl.nasa.gov/sbdb_query.api"
HORIZONS = "https://ssd.jpl.nasa.gov/api/horizons.api"
LL2 = "https://ll.thespacedevs.com/2.3.0"
LL2_LAUNCH_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.ASCII)
NTRS_BASE = "https://ntrs.nasa.gov"
NTRS = NTRS_BASE + "/api/citations/search"
NTRS_APOLLO_SCIENCE = "19700000726"
_NTRS_LPI_INDEX = "https://www.lpi.usra.edu/lunar/documents/"
_NTRS_LPI_PDF = _NTRS_LPI_INDEX + "NASA-SP-214.pdf"
JPL_LOCK = Lock()
BODIES = {"mercury": "199", "venus": "299", "moon": "301", "mars": "499", "jupiter": "599",
          "saturn": "699", "uranus": "799", "neptune": "899", "pluto": "999", "sun": "10"}
PLANET_STAC = {"mars": "mars", "moon": "moon", "mercury": "mercury", "venus": "venus",
               "europa": "europa", "jupiter": "jupiter", "enceladus": "enceladus", "titan": "titan",
               "io": "io", "ganymede": "ganymede", "callisto": "callisto"}
WEAPON_TERMS = re.compile(
    r"\b(?:weapon\w*|warhead\w*|missile\w*|munitions?|fire.control|"
    r"targeting system|military|defen[cs]e|attack drones?|ICBM|ASAT|anti.satellite|"
    r"NROL(?:[- ]\d+)?|national reconnaissance|classified payload|counterspace)\b", re.I
)


def _bounded(limit, offset=0):
    if not (1 <= limit <= 20 and 0 <= offset <= 500):
        raise ValueError("limit must be 1–20 and offset 0–500")
    return limit


def _window(start, end, days):
    if not 0 <= (end-start).days <= days:
        raise ValueError(f"End must be on or after start and no more than {days} days later")


def _text(value, bound=100):
    value = value.strip()
    if len(value) > bound or any(ord(c) < 32 for c in value):
        raise ValueError("Search text is too long or contains control characters")
    return value


def _jpl(url, params):
    with JPL_LOCK:  # Provider fair use requires serial requests.
        return http_json(url, params=params)


def _error(source, exc):
    return result("error", source=source, warnings=[f"Could not validate {source} upstream response."],
                  upstream_status=getattr(exc, "http_status", None),
                  failure=getattr(exc, "status", "unexpected_response"), results=[])


def _record(source, native_id, source_url, **fields):
    row = {"source": source, "product_id": str(native_id), "source_url": source_url, **fields}
    return {**row, "record_id": remember(source, str(native_id), row)}


def _response(source, rows, next_cursor=None, **fields):
    return result("partial" if next_cursor is not None else ("success" if rows else "empty"),
                  source=source, results=rows, next_cursor=next_cursor, **fields)



def _https_asset(value, role, media_type=None):
    """Return public asset references, without fetching content or forwarding credentials."""
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        parts = urlsplit(value)
        if not (parts.scheme == "https" and parts.hostname and not parts.username and
                not parts.password and not parts.query and not parts.fragment and parts.port in (None, 443)):
            return None
    except ValueError:
        return None
    return {"href": value, "role": role, "media_type": media_type}

def get_planetary_data(body: str = "mars", product_id: str = "", collection: str = "",
                       start: date | None = None, end: date | None = None, limit: int = 5, cursor: str = "") -> dict[str, Any]:
    """Search USGS planetary STAC, or resolve a known NASA PDS4 URN. Dates are UTC."""
    _bounded(limit)
    if product_id:
        identifier = product_id.strip()
        if not re.fullmatch(r"urn:nasa:pds:[A-Za-z0-9._:-]{1,200}", identifier):
            raise ValueError("Use a NASA PDS4 logical identifier (urn:nasa:pds:...)")
        url = PDS + "/" + quote(identifier, safe=":._-")
        try:
            obj = http_json(url)
            properties = obj.get("properties") or {}
            raw_links = properties.get("ops:Data_File_Info.ops:file_ref") or []
            if not isinstance(raw_links, list):
                raw_links = [raw_links]
            label = (obj.get("metadata") or {}).get("label_url")
            assets = [_https_asset(label, "metadata", "application/xml")] + [
                _https_asset(x, "data") for x in raw_links[:10]
            ]
            row = _record("nasa_pds", obj["id"], url, title=obj.get("title"),
                          assets=[a for a in assets if a],
                          product_type=obj.get("type"), observed_at=obj.get("start_date_time"),
                          observation_end=obj.get("stop_date_time"), targets=obj.get("targets"),
                          missions=obj.get("investigations"),
                          instruments=obj.get("observing_system_components"))
            return _response("nasa_pds", [row])
        except (UpstreamError, KeyError, TypeError, AttributeError) as exc:
            return _error("nasa_pds", exc)
    body = body.strip().lower()
    if body not in PLANET_STAC:
        raise ValueError("Unsupported body; use a known PDS4 identifier for other bodies")
    if (start is None) != (end is None):
        raise ValueError("Provide both start and end, or neither")
    params = {"limit": limit}
    if cursor:
        if not re.fullmatch(r"[A-Za-z0-9_.~+=/,:-]{1,500}", cursor):
            raise ValueError("Invalid planetary continuation token")
        params["next"] = cursor
    defaults = {"mars": "mro_hirise_uncontrolled_observations",
                "moon": "lunar_orbiter_laser_altimeter",
                "europa": "galileo_usgs_photogrammetrically_controlled_observations"}
    if not collection and body in defaults:
        collection = defaults[body]
    if not collection:
        return result("empty", source="usgs_astrogeology", results=[],
                      warnings=["No preconfigured USGS collection for that body. Supply a collection identifier or NASA PDS4 product ID."])
    if collection:
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", collection):
            raise ValueError("Invalid collection ID")
        params["collections"] = collection
    if start is not None:
        _window(start, end, 3660)
        params["datetime"] = f"{start}T00:00:00Z/{end}T23:59:59Z"
    try:
        # The public catalogue exposes target metadata but does not guarantee filter support
        # for every archive. Only exact-target records are returned; no silent substitution.
        obj = http_json(ASTROGEO, params=params)
        rows = []
        for item in obj["features"]:
            p = item.get("properties", {})
            targets = p.get("ssys:targets") or p.get("targets") or p.get("target") or []
            if isinstance(targets, str):
                targets = [targets]
            if not any(str(target).lower() == body for target in targets):
                continue
            coll = item.get("collection")
            native_id = item["id"]
            if not isinstance(coll, str) or not isinstance(native_id, str):
                continue
            href = (ASTROGEO.rsplit("/", 1)[0] + "/collections/" + quote(coll, safe="")
                    + "/items/" + quote(native_id, safe=""))
            assets = []
            for key, entry in list((item.get("assets") or {}).items())[:15]:
                roles = entry.get("roles") or ["data"]
                a = _https_asset(entry.get("href"), roles[0], entry.get("type"))
                if a:
                    assets.append({"asset_id": key, **a})
            rows.append(_record("usgs_astrogeology", native_id, href, dataset_id=coll, title=p.get("title"),
                                targets=targets, observed_at=p.get("datetime") or p.get("start_datetime"),
                                observation_end=p.get("end_datetime"), instruments=p.get("instruments"),
                                missions=p.get("missions"), resolution_m=p.get("gsd"), licence=p.get("license"),
                                footprint=item.get("geometry"), assets=assets))
            if len(rows) == limit:
                break
        continuation = None
        more = False
        for link in obj.get("links", []):
            if isinstance(link, dict) and link.get("rel") == "next":
                more = True
                t = parse_qs(urlsplit(link.get("href", "")).query).get("next", [])
                if t and re.fullmatch(r"[A-Za-z0-9_.~+=/,:-]{1,500}", t[0]):
                    continuation = t[0]
                break
        return result("partial" if more else ("success" if rows else "empty"), source="usgs_astrogeology",
                      results=rows, next_cursor=continuation,
                      warnings=["Search covers the selected USGS collection, not all planetary imagery. Supply a different collection ID for other archives."])
    except (UpstreamError, KeyError, TypeError, AttributeError) as exc:
        return _error("usgs_astrogeology", exc)


def get_solar_activity(start: date, end: date,
                       kind: Literal["FLR", "CME", "GST", "SEP"] = "FLR", limit: int = 10) -> dict[str, Any]:
    """Retrieve bounded NASA CCMC DONKI historical research records, not operational forecasts."""
    _bounded(limit)
    _window(start, end, 30)
    keys = {"FLR": ("flrID", "beginTime"), "CME": ("activityID", "startTime"),
            "GST": ("gstID", "startTime"), "SEP": ("sepID", "eventTime")}
    if kind not in keys:
        raise ValueError("Unsupported DONKI event type")
    url = DONKI + "/" + kind
    try:
        raw = http_json(url, params={"startDate": str(start), "endDate": str(end)})
        if not isinstance(raw, list):
            raise TypeError("Expected solar event list")
        id_key, time_key = keys[kind]
        query_url = url + "?" + urlencode({"startDate": str(start), "endDate": str(end)})
        rows = []
        for x in raw[:limit]:
            if not isinstance(x, dict) or not isinstance(x.get(id_key), str) or not x[id_key]:
                raise TypeError("Expected a native solar event identifier")
            fields = {}
            event_url = query_url
            if kind == "FLR":
                # Only construct links for this exact NASA origin and native event/version.
                link = x.get("link")
                match = re.fullmatch(re.escape(DONKI_SITE) + r"/DONKI/view/FLR/([1-9][0-9]{0,11})/-1",
                                     link) if isinstance(link, str) else None
                version = x.get("versionId")
                if match and type(version) is int and 0 < version <= 999999:
                    event_url = f"{DONKI_SITE}/DONKI/events/{match[1]}/{version}/"
                    fields["native_version"] = version
                fields.update(catalog=x.get("catalog"), end_at=x.get("endTime"),
                              source_location=x.get("sourceLocation"),
                              active_region_number=x.get("activeRegionNum"))
            rows.append(_record("nasa_donki", x[id_key], event_url, event_type=kind,
                                event_status="historical_research_catalogue", observed_at=x.get(time_key),
                                instrument=x.get("instruments"), class_type=x.get("classType"),
                                peak_at=x.get("peakTime"), access_policy_url=DONKI_RULES,
                                credit="NASA CCMC DONKI", **fields))
        warnings = ["Historical research catalogue, not an operational alert or original instrument data."]
        if len(raw) > limit:
            warnings.append("Results truncated; request a narrower time window.")
        return result("partial" if len(raw)>limit else ("success" if rows else "empty"),
                      source="nasa_donki", results=rows,
                      warnings=warnings)
    except (UpstreamError, KeyError, TypeError, AttributeError) as exc:
        return _error("nasa_donki", exc)


def get_space_weather(kind: Literal["all", "observed", "estimated", "predicted"] = "all",
                      limit: int = 10) -> dict[str, Any]:
    """Return recent NOAA Kp values with observed, estimated and predicted rows explicitly distinct."""
    _bounded(limit)
    if kind not in ("all", "observed", "estimated", "predicted"):
        raise ValueError("Unsupported Kp record type")
    try:
        wire = http_bytes(SWPC, headers={"Accept":"application/json"}, cap=40_000)
        raw = json.loads(wire)
        if not isinstance(raw, list) or len(raw)>400:
            raise ValueError("Expected bounded NOAA records")
        valid, seen = [], set()
        for x in raw:
            tag, status, kp, scale = (x[k] for k in ("time_tag","observed","kp","noaa_scale"))
            if (not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:00|03|06|09|12|15|18|21):00:00",tag) or
                    status not in ("observed","estimated","predicted") or type(kp) not in (int,float) or
                    not math.isfinite(kp) or not 0<=kp<=9 or
                    (scale is not None and scale not in ("G1","G2","G3","G4","G5"))):
                raise ValueError("Unexpected NOAA Kp row")
            datetime.fromisoformat(tag)  # reject dates impossible in the Gregorian calendar
            if (tag,status) in seen:
                raise ValueError("Duplicate NOAA slot and status")
            seen.add((tag,status))
            if kind=="all" or status==kind:
                valid.append((tag,status,kp,scale))
        ordered = lambda rows, reverse: sorted(rows, key=lambda x: (x[0], x[1]=="observed"), reverse=reverse)
        if kind == "all":
            recent = ordered((x for x in valid if x[1] != "predicted"), True)
            forecasts = ordered((x for x in valid if x[1] == "predicted"), False)
            chosen = recent[:(limit+1)//2] + forecasts[:limit//2]
            chosen += (recent[(limit+1)//2:] if len(forecasts) < limit//2 else forecasts[limit//2:])[:limit-len(chosen)]
        else:
            chosen = ordered(valid, kind != "predicted")[:limit]
        rows = []
        for tag,status,kp,scale in chosen:
            version = hashlib.sha256(json.dumps([tag,status,float(kp),scale],separators=(",",":")).encode()).hexdigest()
            rows.append(_record("noaa_swpc", f"Kp:{tag}:{status}:{version}", SWPC, observation_type=status,
                observed_at=tag+"Z" if status=="observed" else None, valid_at=tag+"Z", kp=kp,
                noaa_scale=scale, time_scale="UTC", interval_hours=3,
                attribution="NOAA/NWS Space Weather Prediction Center",
                rights_reference="https://www.weather.gov/disclaimer"))
        return _response("noaa_swpc", rows, query_response_sha256=hashlib.sha256(wire).hexdigest(),
                         provider_row_count=len(raw), forecast_issuance_time_available=False,
                         warnings=["Kp is a dimensionless 3-hour index. Estimated and predicted values are not observations.",
                                   "Time is the feed's UTC validity slot, not model issuance time. This is not an operational alert feed."])
    except (UpstreamError, KeyError, TypeError, AttributeError, ValueError, OverflowError, RecursionError) as exc:
        return _error("noaa_swpc", exc)


def search_asteroids(name: str = "", near_earth_only: bool = False,
                     limit: int = 5, offset: int = 0) -> dict[str, Any]:
    """Find public natural asteroid records by name/designation or a bounded asteroid catalogue list."""
    _bounded(limit, offset)
    name = _text(name, 64)
    try:
        if name:
            if offset:
                raise ValueError("Named-object lookups do not support offsets")
            if not re.fullmatch(r"[A-Za-z0-9 ()_.-]+", name):
                raise ValueError("Use a single asteroid name or designation; no wildcards")
            obj = _jpl(SBDB, {"sstr": name, "phys-par": "true"})
            target = obj.get("object") or {}
            if not str(target.get("kind", "")).startswith("a") or (near_earth_only and not target.get("neo")):
                return _response("jpl_small_bodies", [], warnings=["No matching asteroid. Use a unique designation if the name is ambiguous."])
            orbit = obj.get("orbit", {})
            elements = [{"name": x.get("name"), "value": x.get("value"),
                         "units": x.get("units"), "uncertainty": x.get("sigma")}
                        for x in orbit.get("elements", [])]
            row = _record("jpl_small_bodies", target.get("spkid") or target["des"],
                          SBDB + "?" + urlencode({"sstr": target["des"]}),
                          name=target.get("fullname"), designation=target.get("des"),
                          near_earth=target.get("neo"), orbit_epoch=orbit.get("epoch"),
                          orbit_epoch_time_scale="TDB", orbit_elements=elements,
                          physical_parameters=obj.get("phys_par"))
            return _response("jpl_small_bodies", [row])
        request = {"fields": "spkid,full_name,epoch,a,e,i,neo", "sb-kind": "a",
                   "limit": limit, "limit-from": offset, "sort": "spkid"}
        if near_earth_only:
            request["sb-group"] = "neo"
        obj = _jpl(SBQ, request)
        native_fields = obj.get("fields") or []
        raw = obj.get("data") or []
        rows = []
        for item in raw[:limit]:
            x = dict(zip(native_fields, item))
            rows.append(_record("jpl_small_bodies", x["spkid"], SBQ, name=x.get("full_name"),
                                orbit_epoch=x.get("epoch"), orbit_epoch_time_scale="TDB",
                                semimajor_axis_au=x.get("a"), eccentricity=x.get("e"),
                                inclination_deg=x.get("i"), near_earth=({"Y": True, "N": False}.get(x.get("neo"), x.get("neo")))))
        count = int(obj.get("count") or len(raw))
        continuation = offset + len(rows) if rows and offset + len(rows) < min(count, 501) else None
        return _response("jpl_small_bodies", rows, continuation)
    except (UpstreamError, KeyError, TypeError, AttributeError) as exc:
        return _error("jpl_small_bodies", exc)


_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
_HORIZONS_COLS = ["Date__(UT)__HR:MN", "", "", "R.A._(a-app)", "DEC_(a-app)", ""]


def _horizons_observer_rows(report, target_id, start, end, step):
    before, begin, rest = report.partition("$$SOE")
    table, finish, _ = rest.partition("$$EOE")
    if not begin or not finish or "$$SOE" in rest:
        raise ValueError("Missing or ambiguous observer table markers")
    if not re.search(r"^Target body name: [^\n]*?\(" + target_id + r"\)(?:\s|$)", before, re.M):
        raise ValueError("Unexpected target in Horizons response")
    if not re.search(r"^Center body name: Earth \(399\)(?:\s|$)", before, re.M) or not re.search(
        r"^Center-site name: GEOCENTRIC\s*$", before, re.M
    ):
        raise ValueError("Unexpected observing origin")
    heading = next((line for line in reversed(before.splitlines()) if "Date__" in line), "")
    columns = [cell.strip() for cell in next(csv.reader([heading]))]
    if columns != _HORIZONS_COLS:
        raise ValueError("Unexpected Horizons observer columns")
    rows = [list(map(str.strip, row)) for row in csv.reader(table.strip().splitlines())]
    schedule = [start + timedelta(days=k) for k in range(0, (end - start).days + 2, step)]
    if len(rows) != len(schedule):
        raise ValueError("Horizons interval is incomplete or unexpectedly long")
    values = []
    for row, sample in zip(rows, schedule):
        expected = f"{sample.year:04d}-{_MONTHS[sample.month - 1]}-{sample.day:02d} 00:00"
        if len(row) != 6 or row[0] != expected or row[1] or row[2] or row[5]:
            raise ValueError("Unexpected Horizons sample date or layout")
        if row[3:5] == ["n.a.", "n.a."]:
            continue
        ra, dec = float(row[3]), float(row[4])
        if not (math.isfinite(ra) and math.isfinite(dec) and 0 <= ra < 360 and -90 <= dec <= 90):
            raise ValueError("Invalid apparent coordinate")
        if sample <= end:
            values.append({"valid_at": row[0], "ra_deg": ra, "dec_deg": dec})
    return values, columns


def get_ephemeris(body: str, start: date, end: date, step_days: int = 1) -> dict[str, Any]:
    """Get geocentric apparent RA/Dec for natural Solar System bodies; not spacecraft tracking."""
    _window(start, end, 60)
    if not 1 <= step_days <= 30:
        raise ValueError("step_days must be in [1, 30]")
    if end == date.max:
        raise ValueError("The end date must allow a one-day query boundary")
    body = body.strip().lower()
    if body not in BODIES:
        raise ValueError("Choose an allowed natural solar-system body")
    params = {"format": "json", "COMMAND": f"'{BODIES[body]}'", "OBJ_DATA": "NO",
              "MAKE_EPHEM": "YES", "EPHEM_TYPE": "OBSERVER", "CENTER": "'500@399'",
              "START_TIME": str(start), "STOP_TIME": str(end + timedelta(days=1)),
              "STEP_SIZE": f"'{step_days} d'", "QUANTITIES": "'2'",
              "ANG_FORMAT": "DEG", "CSV_FORMAT": "YES", "CAL_TYPE": "GREGORIAN",
              "TIME_DIGITS": "MINUTES"}
    try:
        obj = _jpl(HORIZONS, params)
        report = obj["result"]
        signature = obj["signature"]
        if signature.get("source") != "NASA/JPL Horizons API":
            raise ValueError("Unexpected Horizons response signature")
        values, columns = _horizons_observer_rows(report, BODIES[body], start, end, step_days)
        return result("success" if values else "empty", source="jpl_horizons", body=body, frame="geocentric apparent",
                      observer="Earth geocentre (399)", calendar="Gregorian", angle_units="deg",
                      time_scale="UT (Horizons observer output)", source_url=HORIZONS+"?"+urlencode(params),
                      upstream_columns=columns, results=values, upstream_signature=signature,
                      credit="NASA/JPL Horizons",
                      warnings=["Apparent sky position of a natural body, not a ground-based pointing solution."])
    except (UpstreamError, KeyError, TypeError, AttributeError, ValueError) as exc:
        return _error("jpl_horizons", exc)


def _launch_list(path, kind, name, limit, offset, params=None):
    _bounded(limit, offset)
    name = _text(name)
    if WEAPON_TERMS.search(name):
        raise ValueError("This tool is for civilian spaceflight records")
    url = LL2 + path
    params = {"limit": limit, **({"offset": offset} if offset else {}), **(params or {})}
    if name:
        params["search"] = name
    try:
        raw = http_json(url, params=params)
        rows = []
        for x in raw["results"][:limit]:
            mission = x.get("mission") or {}
            source_name = x.get("name") or ""
            desc = mission.get("description") or x.get("description") or ""
            if WEAPON_TERMS.search(" ".join((source_name, str(mission.get("name") or ""), str(desc)))):
                continue
            native_id = x["id"]
            if kind == "launch":
                if not isinstance(native_id, str) or not LL2_LAUNCH_ID.fullmatch(native_id):
                    continue
                # List routes (previous/upcoming) are not canonical detail routes.
                # Build the citation from the validated ID, not an upstream URL.
                canonical = LL2 + "/launches/" + native_id + "/"
            else:
                canonical = url + quote(str(native_id), safe="") + "/"
            row = _record("launch_library", native_id, canonical,
                          record_type=kind, name=source_name,
                          mission_name=mission.get("name"), mission_type=mission.get("type"),
                          time=x.get("net") or x.get("start"), end_time=x.get("end"),
                          time_status=(x.get("status") or {}).get("name"))
            rows.append(row)
        continuation = offset+limit if raw.get("next") and offset+limit <= 500 else None
        return _response("launch_library", rows, continuation,
                         warnings=["Public civilian catalog metadata, not an operational schedule or telemetry feed. Credit: The Space Devs."])
    except (UpstreamError, KeyError, TypeError, AttributeError) as exc:
        return _error("launch_library", exc)


def search_missions(name: str = "", kind: Literal["expeditions", "spacecraft"] = "expeditions",
                    limit: int = 5, offset: int = 0) -> dict[str, Any]:
    """Search public expedition or spacecraft catalogue summaries from Launch Library."""
    if kind not in ("expeditions", "spacecraft"):
        raise ValueError("Unsupported mission record type")
    return _launch_list(f"/{kind}/", kind, name, limit, offset)


def search_launches(name: str = "", period: Literal["past", "upcoming", "all"] = "past",
                    limit: int = 5, offset: int = 0) -> dict[str, Any]:
    """Search Launch Library public civilian launch summaries; future dates are tentative."""
    if period not in ("past", "upcoming", "all"):
        raise ValueError("Unsupported launch period")
    path = {"past": "/launches/previous/", "upcoming": "/launches/upcoming/", "all": "/launches/"}[period]
    return _launch_list(path, "launch", name, limit, offset)


def _ntrs_lunar_report():
    native_id = NTRS_APOLLO_SCIENCE
    landing = f"{NTRS_BASE}/citations/{native_id}"
    raw = http_json(f"{NTRS_BASE}/api/citations/{native_id}")
    if str(raw.get("id")) != native_id or "NASA-SP-214" not in (raw.get("otherReportNumbers") or []):
        raise ValueError("Expected the exact NTRS lunar science report")
    rights = raw.get("copyright") or {}
    if (raw.get("distribution") != "PUBLIC" or raw.get("disseminated") != "DOCUMENT_AND_METADATA"
        or rights.get("determinationType") != "GOV_PUBLIC_USE_PERMITTED"
        or rights.get("containsThirdPartyMaterial") is not False):
        return result("rights_restricted", source="nasa_ntrs", source_url=landing, results=[],
                      warnings=["The exact citation does not confirm public-use clearance for this PDF."])
    expected = f"/api/citations/{native_id}/downloads/{native_id}.pdf"
    entries = raw.get("downloads") or []
    pdf_available = any(x.get("name") == native_id + ".pdf" and x.get("draft") is False
                        and x.get("mimetype") == "application/pdf"
                        and (x.get("links") or {}).get("original") == expected for x in entries)
    pubs = raw.get("publications") or []
    archive = ({"provider": "Lunar and Planetary Institute", "kind": "separate_archive_copy",
                "source_url": _NTRS_LPI_INDEX, "pdf_url": _NTRS_LPI_PDF}
               if pdf_available else None)
    metadata = _record("nasa_ntrs", native_id, landing, title=raw.get("title"),
                       document_type=raw.get("stiType"), distribution="PUBLIC",
                       published_at=pubs[0].get("publicationDate") if pubs else None,
                       report_number="NASA-SP-214", copyright_status="GOV_PUBLIC_USE_PERMITTED",
                       pdf_catalogued=pdf_available, archive_copy=archive, credit="NASA Technical Reports Server")
    return _response("nasa_ntrs", [metadata],
                     warnings=["Use the NASA citation for the original; the MCP did not retrieve PDF bytes.",
                               "The LPI link, when present, is a separate archived scan, not the NTRS original."])


def search_technical_reports(query: str = "", limit: int = 5, offset: int = 0,
                             citation_id: str | None = None) -> dict[str, Any]:
    """Search public civilian NASA NTRS reports, or resolve the verified lunar science citation 19700000726."""
    _bounded(limit, offset)
    query = _text(query, 160)
    if citation_id is not None:
        if citation_id != NTRS_APOLLO_SCIENCE or query or offset:
            raise ValueError("Exact citation mode currently supports 19700000726 without a query or offset")
        try:
            return _ntrs_lunar_report()
        except (UpstreamError, KeyError, TypeError, AttributeError, ValueError) as exc:
            return _error("nasa_ntrs", exc)
    if not query or WEAPON_TERMS.search(query):
        raise ValueError("Supply a civilian scientific or engineering topic")
    if offset % limit:
        raise ValueError("offset must be a multiple of limit")
    try:
        raw = http_json(NTRS, params={"q":query, "page.size":limit, "page.from":offset})
        rows = []
        for x in raw["results"][:limit]:
            title = x.get("title") or ""
            abstract = x.get("abstract") or ""
            if WEAPON_TERMS.search(title + " " + abstract):
                continue
            native_id = x.get("id")
            if native_id is None or not str(native_id).isdigit():
                continue
            copyright_status = x.get("copyright")
            rows.append(_record("nasa_ntrs", native_id, f"https://ntrs.nasa.gov/citations/{native_id}",
                                title=title, document_type=x.get("stiType"),
                                published_at=x.get("publicationDate") or (x.get("publication") or {}).get("publicationDate"),
                                copyright=copyright_status, distribution=x.get("distribution")))
        count = int((raw.get("stats") or {}).get("total") or 0)
        continuation = offset + limit if offset+limit < min(count, 501) else None
        return _response("nasa_ntrs", rows, continuation,
                         warnings=["Public metadata and landing links only; check each report’s rights and availability."])
    except (UpstreamError, KeyError, TypeError, AttributeError) as exc:
        return _error("nasa_ntrs", exc)


def register(mcp):
    for fn in (get_planetary_data, get_solar_activity, get_space_weather, search_asteroids,
               get_ephemeris, search_missions, search_launches, search_technical_reports):
        mcp.tool(structured_output=True)(fn)
