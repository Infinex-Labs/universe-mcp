"""Bounded astronomy discovery, retrieval links and public radio catalogues."""
from __future__ import annotations
from alma_dsharp import get_alma_dsharp_continuum
from typing import Any

import csv
import io
import json
import math
import re
from datetime import date
from urllib.parse import urlencode

from core import UpstreamError, http_bytes, http_json, remember, result
from simbad_provenance import SIMBAD_GUIDANCE, provenance as simbad_provenance

SIMBAD = "https://simbad.cds.unistra.fr/simbad/sim-tap/sync"
SIMBAD_MIRROR = "https://simbad.idia.ac.za/simbad/sim-tap/sync"
NED = "https://ned.ipac.caltech.edu/tap/sync"
MAST = "https://mast.stsci.edu/api/v0/invoke"
ALMA = "https://almascience.nrao.edu/tap/sync"
DSS = "https://archive.stsci.edu/cgi-bin/dss_search"
HIPS = "https://alasky.cds.unistra.fr/hips-image-services/hips2fits"
MAST_DOWNLOAD = "https://mast.stsci.edu/api/v0.1/Download/file"
MAST_URI = re.compile(r"mast:[A-Za-z0-9_./+@-]{4,250}\Z")
DSS_RIGHTS = "https://archive.stsci.edu/publishing/data-use"
DSS_LICENSE = "https://creativecommons.org/licenses/by-nc-sa/4.0/"
DSS_DOC = "https://gsss.stsci.edu/Software/WebServices.htm"
SETI = "https://breakthroughinitiatives.org/opendatasearch"
SURVEYS = {
    "dss2_red": ("poss2ukstu_red", "optical red"),
    "dss2_blue": ("poss2ukstu_blue", "optical blue"),
    "dss2_ir": ("poss2ukstu_ir", "near-infrared"),
}
HIPS_SURVEYS = {
    "2mass_color": ("CDS/P/2MASS/color", "near-infrared J/H/K composite"),
    "dss2_color": ("CDS/P/DSS2/color", "photographic optical composite"),
}
LABEL = re.compile(r"[\w\s .+'()/,:#&*−-]{1,100}\Z", re.UNICODE)


def _string(value: str) -> str:
    value = value.strip()
    if not LABEL.fullmatch(value) or any(ord(c) < 32 for c in value):
        raise ValueError("Use a short astronomical designation or filter value, without special query characters.")
    return "'" + value.replace("'", "''") + "'"


def _limit(limit: int, max_limit: int = 50) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= max_limit:
        raise ValueError(f"limit must be an integer between 1 and {max_limit}.")
    return limit


def _coords(ra_deg: float | None, dec_deg: float | None, radius_deg: float) -> tuple[float, float, float] | None:
    if not math.isfinite(radius_deg) or not 0 < radius_deg <= 1:
        raise ValueError("radius_deg must be greater than zero and at most 1 degree.")
    if ra_deg is None and dec_deg is None:
        return None
    if ra_deg is None or dec_deg is None or not (
        math.isfinite(ra_deg) and math.isfinite(dec_deg) and 0 <= ra_deg < 360 and -90 <= dec_deg <= 90
    ):
        raise ValueError("Provide both ICRS coordinates: 0 <= RA < 360, and -90 <= Dec <= 90.")
    return float(ra_deg), float(dec_deg), float(radius_deg)


def _mjd(value: str | None) -> float | None:
    if value is None:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Use an ISO date (YYYY-MM-DD).")
    return float((date.fromisoformat(value) - date(1858, 11, 17)).days)


def _mjd_range(start_date: str | None, end_date: str | None) -> tuple[float | None, float | None]:
    start, end = _mjd(start_date), _mjd(end_date)
    if start is not None and end is not None and start > end:
        raise ValueError("start_date must not be after end_date.")
    return start, end + 1 if end is not None else None


def _tap(endpoint: str, query: str, limit: int) -> list[dict]:
    payload = http_bytes(endpoint, params={
        "REQUEST": "doQuery", "LANG": "ADQL", "QUERY": query, "MAXREC": limit, "FORMAT": "csv",
    }, cap=480_000)
    text = payload.decode("utf-8-sig", errors="replace")
    if not text.strip() or text.lstrip().startswith("<"):
        raise ValueError("TAP did not return CSV. This may indicate service degradation or a rejected provider query.")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or any(not f or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9.]*", f.strip()) for f in reader.fieldnames):
        raise ValueError("TAP response did not contain a valid CSV schema.")
    rows = [{k.lower(): v for k, v in row.items() if k is not None} for row in reader]
    return rows[:limit]


def _simbad_tap(query: str, limit: int) -> tuple[list[dict], str, list[str]]:
    try:
        return _tap(SIMBAD, query, limit), SIMBAD, []
    except (UpstreamError, ValueError):
        rows = _tap(SIMBAD_MIRROR, query, limit)
        return rows, SIMBAD_MIRROR, ["SIMBAD Strasbourg query failed; returned records came from CDS's IDIA mirror. Mirror freshness may differ."]


def _float(value: object) -> float | None:
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def _record(source: str, native: str, row: dict, url: str, **derived: object) -> dict[str, Any]:
    item = {"source": source, "native_id": native, "product_id": native, "source_url": url, "original": row, **derived}
    item["record_id"] = remember(source, native, item.copy())
    return item


def _response(items: list[dict], source: str, **fields: object) -> dict[str, Any]:
    return result("success" if items else "empty", source=source, results=items, **fields)


def _error(exc: Exception, source: str) -> dict[str, Any]:
    # Core may include request details or a provider URL in exceptions. Return a concise
    # failure classification rather than echoing the entire transport error or query.
    if isinstance(exc, UpstreamError):
        return result("error", source=source, code=exc.status, upstream_status=exc.http_status, message="The provider did not return a usable response. Try a narrower query or retry later.")
    return result("error", source=source, code="invalid_request_or_payload", message=str(exc))


def _simbad(name: str | None, object_class: str | None, cone: tuple | None, limit: int, aliases: bool = False) -> dict[str, Any]:
    where: list[str] = []
    join = ""
    if name:
        # Basic web lookup normalizes Messier IDs, but TAP ident uses fixed-width names.
        messier = re.fullmatch(r"(?i:M)[ ]*([0-9]{1,3})", name.strip())
        if messier and 1 <= int(messier[1]) <= 110:
            name = f"M {int(messier[1]):3d}"
        ident = _string(name)
        join = " JOIN ident AS i ON i.oidref=b.oid"
        where.append(f"i.id={ident}")
    if object_class:
        where.append(f"b.otype={_string(object_class)}")
    if cone:
        ra, dec, radius = cone
        where.append(f"1=CONTAINS(POINT('ICRS',b.ra,b.dec),CIRCLE('ICRS',{ra},{dec},{radius}))")
    if not where:
        raise ValueError("Specify a name, SIMBAD object class, or sky coordinate cone.")
    columns = "b.oid,b.main_id,b.ra,b.dec,b.otype,b.coo_err_maj,b.coo_err_min,b.coo_bibcode,b.plx_value,b.plx_err,b.pmra,b.pmdec,b.pm_err_maj,b.pm_err_min,b.rvz_radvel,b.rvz_err"
    rows, endpoint, warnings = _simbad_tap(
        f"SELECT TOP {limit} {columns} FROM basic AS b{join} WHERE " + " AND ".join(where) + " ORDER BY oid", limit
    )
    items = []
    for row in rows:
        oid, designation = row.get("oid"), row.get("main_id")
        if not oid or not designation:
            continue
        item_aliases: list[str] = []
        if aliases and oid.isdigit():
            try:
                alias_rows = _tap(endpoint, f"SELECT TOP 24 id FROM ident WHERE oidref={oid} ORDER BY id", 24)
                item_aliases = [x["id"] for x in alias_rows if x.get("id")]
            except (UpstreamError, ValueError):
                warnings.append("Alias lookup failed; the primary designation is still available.")
        items.append(_record("simbad", oid, row,
            endpoint.split("/sim-tap/")[0] + "/sim-id?" + urlencode({"Ident": designation}),
            designation=designation, ra_deg=_float(row.get("ra")), dec_deg=_float(row.get("dec")), frame="ICRS",
            aliases=item_aliases, aliases_may_be_truncated=aliases and len(item_aliases) == 24,
            object_class=row.get("otype"), service_url=endpoint,
            attribution=simbad_provenance(row.get("coo_bibcode")),
            units={"ra": "deg", "dec": "deg", "coo_err_maj": "mas", "coo_err_min": "mas",
                   "plx_value": "mas", "plx_err": "mas", "pmra": "mas/yr", "pmdec": "mas/yr",
                   "rvz_radvel": "km/s"}))
    return _response(items, "simbad", warnings=warnings+list(SIMBAD_GUIDANCE), possible_truncation=len(rows) == limit)


def _ned(name: str | None, object_class: str | None, cone: tuple | None, limit: int) -> dict[str, Any]:
    where: list[str] = []
    if name:
        where.append(f"prefname={_string(name)}")
    if object_class:
        where.append(f"prefphytype={_string(object_class)}")
    if cone:
        ra, dec, radius = cone
        where.append(f"1=CONTAINS(POINT('J2000',ra,dec),CIRCLE('J2000',{ra},{dec},{radius}))")
    if not where:
        raise ValueError("Specify a NED preferred name, object class, or sky coordinate cone.")
    cols = "*"
    rows = _tap(NED, f"SELECT TOP {limit} {cols} FROM NEDTAP.objdir WHERE " + " AND ".join(where) + " ORDER BY prefname", limit)
    items = []
    for row in rows:
        designation = row.get("prefname")
        if not designation:
            continue
        items.append(_record("ned", row.get("objid") or designation, row, "https://ned.ipac.caltech.edu/byname?" + urlencode({"objname": designation}),
            designation=designation, ra_deg=_float(row.get("ra")), dec_deg=_float(row.get("dec")), frame="J2000",
            object_class=row.get("prefphytype") or row.get("pretype"), redshift=_float(row.get("z")), redshift_uncertainty=_float(row.get("zunc") or row.get("z_unc") or row.get("z_err"))))
    return _response(items, "ned", possible_truncation=len(rows) == limit,
                     warnings=["NED queries use preferred extragalactic object names; alias resolution is provided by SIMBAD."])


def search_astronomical_objects(name: str | None = None, object_class: str | None = None, ra_deg: float | None = None,
    dec_deg: float | None = None, radius_deg: float = 0.1, source: str = "simbad", limit: int = 12) -> dict[str, Any]:
    """Find an object by exact name, provider class code, or bounded ICRS coordinate cone (SIMBAD or NED)."""
    try:
        limit = _limit(limit)
        cone = _coords(ra_deg, dec_deg, radius_deg)
        if source.lower() == "simbad":
            return _simbad(name, object_class, cone, limit)
        if source.lower() == "ned":
            return _ned(name, object_class, cone, limit)
        raise ValueError("Choose source 'simbad' or 'ned'; the two catalogues have different class codes.")
    except (UpstreamError, ValueError) as exc:
        return _error(exc, source)


def get_object_details(name: str, source: str = "simbad", limit: int = 5) -> dict[str, Any]:
    """Resolve an exact object name and retrieve catalogue metadata, aliases (SIMBAD), and available measurements."""
    try:
        limit = _limit(limit, 12)
        if source.lower() == "simbad":
            return _simbad(name, None, None, limit, aliases=True)
        if source.lower() == "ned":
            return _ned(name, None, None, limit)
        raise ValueError("Choose source 'simbad' or 'ned'.")
    except (UpstreamError, ValueError) as exc:
        return _error(exc, source)


def _region(target: str | None, ra: float | None, dec: float | None, radius: float) -> tuple[tuple, list[str]]:
    cone = _coords(ra, dec, radius)
    if cone is not None:
        if target:
            raise ValueError("Specify target or coordinates, not both.")
        return cone, []
    if not target:
        raise ValueError("Specify a target name or both coordinates.")
    resolved = _simbad(target, None, None, 2)
    hits = resolved.get("results", [])
    if len(hits) != 1 or hits[0]["ra_deg"] is None or hits[0]["dec_deg"] is None:
        raise ValueError("Target did not resolve to exactly one coordinate; supply right ascension and declination directly.")
    return (hits[0]["ra_deg"], hits[0]["dec_deg"], radius), resolved.get("warnings", [])


def _mast_products(obsid: str, limit: int) -> list[dict]:
    if not obsid.isdigit():
        return []
    raw = http_json(MAST, form={"request": json.dumps({
        "service": "Mast.Caom.Products", "params": {"obsid": obsid},
        "format": "json", "pagesize": 30, "page": 1,
    })}, cap=600_000)
    if not isinstance(raw, dict) or raw.get("status") != "COMPLETE" or not isinstance(raw.get("data"), list):
        raise ValueError("MAST product query did not return a complete page.")
    products = []
    for row in raw["data"]:
        if not isinstance(row, dict):
            continue
        uri = row.get("dataURI")
        if not isinstance(uri, str) or not MAST_URI.fullmatch(uri) or ".." in uri:
            continue
        rights = str(row.get("dataRights") or "PUBLIC").upper()
        if rights != "PUBLIC" or str(row.get("productType")).upper() != "SCIENCE":
            continue
        url = MAST_DOWNLOAD + "?" + urlencode({"uri": uri})
        media_type = "application/fits" if uri.lower().endswith((".fits", ".fits.gz")) else "application/octet-stream"
        products.append(_record("mast", uri, row, url, access="public", observation_mast_id=obsid,
            assets=[{"kind": "science", "url": url, "media_type": media_type, "size_bytes": row.get("size")}]))
        if len(products) >= limit:
            break
    return products


def search_telescope_observations(target: str | None = None, ra_deg: float | None = None, dec_deg: float | None = None,
    radius_deg: float = 0.08, instrument: str | None = None, mission: str | None = None,
    wavelength_region: str | None = None, start_date: str | None = None, end_date: str | None = None,
    source: str = "mast", limit: int = 10, page: int = 1, include_products: bool = False) -> dict[str, Any]:
    """Search MAST CAOM. Dates are UTC YYYY-MM-DD. Set include_products to list science assets for the first public result."""
    try:
        if source.lower() != "mast":
            raise ValueError("This tool's implemented telescope adapter is MAST; use mission or instrument to narrow the catalogue.")
        _limit(limit, 25)
        _limit(page, 100)
        (ra, dec, radius), warnings = _region(target, ra_deg, dec_deg, radius_deg)
        start, end = _mjd_range(start_date, end_date)
        filters = []
        for field, value in (("instrument_name", instrument), ("obs_collection", mission), ("wavelength_region", wavelength_region)):
            if value:
                _string(value)
                filters.append({"paramName": field, "values": [value.strip()]})
        if start is not None or end is not None:
            filters.append({"paramName": "t_min", "values": [{"min": start if start is not None else -100000,
                                                             "max": end if end is not None else 150000}]})
        service = "Mast.Caom.Filtered.Position" if filters else "Mast.Caom.Cone"
        params = {"columns": "*", "filters": filters, "position": f"{ra}, {dec}, {radius}"} if filters else {
            "ra": ra, "dec": dec, "radius": radius}
        raw = http_json(MAST, form={"request": json.dumps({
            "service": service, "params": params, "format": "json", "pagesize": limit, "page": page,
        })}, cap=800_000)
        if not isinstance(raw, dict) or raw.get("status") != "COMPLETE" or not isinstance(raw.get("data"), list):
            return result("error", source="mast", code="query_not_complete", message="MAST did not return a complete data page; narrow the search or retry.")
        items = []
        product_query_attempted = False
        for row in raw["data"][:limit]:
            if not isinstance(row, dict):
                continue
            oid = row.get("obsid")
            if oid is None:
                continue
            rights = str(row.get("dataRights") or "").upper()
            products = []
            if include_products and rights == "PUBLIC" and not product_query_attempted:
                product_query_attempted = True
                try:
                    products = _mast_products(str(oid), 5)
                except (UpstreamError, ValueError):
                    warnings.append("MAST observations loaded, but science assets could not be listed for the first public record.")
            items.append(_record("mast", str(oid), row, "https://mast.stsci.edu/portal/Mashup/Clients/Mast/Portal.html",
                dataset_id=row.get("obs_collection"), observation_id=row.get("obs_id"), instrument=row.get("instrument_name"),
                wavelength_region=row.get("wavelength_region"), filters=row.get("filters"),
                observed_start_mjd=row.get("t_min"), observed_end_mjd=row.get("t_max"), product_level=row.get("calib_level"),
                access="public" if rights == "PUBLIC" else "restricted_or_unknown", products=products))
        pages = (raw.get("paging") or {}).get("pagesFiltered")
        next_page = page + 1 if page < 100 and ((isinstance(pages, int) and page < pages) or (pages is None and len(items) == limit)) else None
        return _response(items, "mast", next_page=next_page, next_cursor=str(next_page) if next_page else None, warnings=warnings)
    except (UpstreamError, ValueError) as exc:
        return _error(exc, source)


def _sexagesimal(value: float, wrap: int | None = None) -> str:
    v = round(value * 3_600_000)
    if wrap is not None:
        v %= wrap * 3_600_000
    whole, remainder = divmod(v, 3_600_000)
    minutes, millisecond_seconds = divmod(remainder, 60_000)
    return f"{whole:02d} {minutes:02d} {millisecond_seconds / 1000:06.3f}"


def get_sky_imagery(target: str | None = None, ra_deg: float | None = None, dec_deg: float | None = None,
                    survey: str = "dss2_red", angular_size_arcmin: float = 8.0, check_preview: bool = False) -> dict[str, Any]:
    """Return vetted survey preview and original-format cutout links, not bulk files. Size is in arcminutes."""
    source = "mast" if survey in SURVEYS else "cds_hips"
    try:
        if not math.isfinite(angular_size_arcmin) or not 0.3 <= angular_size_arcmin <= 30:
            raise ValueError("angular_size_arcmin must be between 0.3 and 30.")
        if survey not in SURVEYS and survey not in HIPS_SURVEYS:
            raise ValueError("Choose survey dss2_red, dss2_blue, dss2_ir, dss2_color, or 2mass_color.")
        (ra, dec, _), warnings = _region(target, ra_deg, dec_deg, 0.1)
        rights = {}
        if survey in SURVEYS or survey == "dss2_color":
            rights = {"license": "CC BY-NC-SA 4.0", "license_url": DSS_LICENSE,
                      "use_policy": DSS_RIGHTS, "commercial_reuse_permitted": False,
                      "delivery": "provider links only, not rehosted",
                      "credit": "STScI Digitized Sky Survey and the applicable original survey plate rights holders"}
            warnings.append("Digitized Sky Survey imagery is not cleared for commercial reuse. Follow STScI’s plate-specific attribution and noncommercial share-alike terms.")
        if survey in SURVEYS:
            band, wavelength = SURVEYS[survey]
            size = angular_size_arcmin
            # STScI documents sexagesimal coordinates. Positive Dec sign remains encoded.
            hms = _sexagesimal(ra / 15, wrap=24)
            dms = ("-" if dec < 0 else "+") + _sexagesimal(abs(dec))
            params = {"v": band, "r": hms, "d": dms, "e": "J2000", "h": size, "w": size, "c": "none", "fov": "NONE"}
            preview, science = (DSS + "?" + urlencode({**params, "f": fmt}) for fmt in ("gif", "fits"))
            source_url, preview_type = DSS_DOC, "image/gif"
        else:
            hips, wavelength = HIPS_SURVEYS[survey]
            params = {"hips": hips, "width": 500, "height": 500, "fov": angular_size_arcmin/60,
                      "projection": "TAN", "coordsys": "icrs", "rotation_angle": 0, "ra": ra, "dec": dec}
            preview = HIPS + "?" + urlencode({**params, "format": "jpg"})
            science = None
            source_url, preview_type = HIPS, "image/jpeg"
            warnings.append("Composite HiPS is a rendered quicklook; do not use these pixels as calibrated photometry.")
        assets = [{"kind": "preview", "url": preview, "media_type": preview_type}]
        if science:
            assets.append({"kind": "survey_fits_cutout", "url": science, "media_type": "application/fits"})
        verified = False
        if check_preview:
            try:
                raw = http_bytes(preview, cap=1_000_000)
                verified = raw.startswith((b"GIF87a", b"GIF89a")) if preview_type == "image/gif" else raw.startswith(b"\xff\xd8\xff")
            except UpstreamError:
                warnings.append("Preview could not be fetched within the access or byte limits.")
        if not verified:
            warnings.append("Preview coverage and bytes were not verified. Links point to the requested survey and pointing.")
        native = f"{survey}:{ra:.8f}:{dec:.8f}:{angular_size_arcmin:.5f}"
        item = _record(source, native, {}, source_url, survey=survey, band=wavelength, ra_deg=ra, dec_deg=dec,
                       angular_size_arcmin=angular_size_arcmin, frame="ICRS/J2000", assets=assets,
                       product_type="upstream_generated_survey_cutout", preview_verified=verified, **rights)
        if check_preview and not verified:
            return result("partial", source=source, results=[item], warnings=warnings)
        return _response([item], source, warnings=warnings)
    except (UpstreamError, ValueError) as exc:
        return _error(exc, source)


def search_radio_observations(target: str | None = None, ra_deg: float | None = None, dec_deg: float | None = None,
    radius_deg: float = 0.12, min_frequency_ghz: float | None = None, max_frequency_ghz: float | None = None,
    band: int | None = None, instrument: str | None = None, start_date: str | None = None, end_date: str | None = None,
    source: str = "alma", limit: int = 10) -> dict[str, Any]:
    """Search public ALMA observation metadata by sky region, frequency GHz, ALMA band, instrument or date."""
    try:
        _limit(limit, 30)
        if source.lower() in {"seti", "breakthrough_listen"}:
            return result("partial", source="breakthrough_listen", results=[], source_url=SETI,
                          warnings=["Official public archive search is available at the link. No supported machine query API has been verified; filters were not submitted. For the one released FRB 121102 table, use get_frb121102_bursts."])
        if source.lower() != "alma":
            raise ValueError("Choose 'alma' or 'breakthrough_listen'.")
        (ra, dec, radius), warnings = _region(target, ra_deg, dec_deg, radius_deg)
        start, end = _mjd_range(start_date, end_date)
        filters = ["data_rights='Public'", f"INTERSECTS(CIRCLE('ICRS',{ra},{dec},{radius}),s_region)=1"]
        for value in (min_frequency_ghz, max_frequency_ghz):
            if value is not None and (not math.isfinite(value) or not 0.01 <= value <= 3000):
                raise ValueError("Frequency limits must be finite and between 0.01 and 3000 GHz.")
        if min_frequency_ghz is not None and max_frequency_ghz is not None and min_frequency_ghz > max_frequency_ghz:
            raise ValueError("min_frequency_ghz cannot exceed max_frequency_ghz.")
        if min_frequency_ghz is not None:
            filters.append(f"em_min<={0.299792458 / min_frequency_ghz:.12g}")
        if max_frequency_ghz is not None:
            filters.append(f"em_max>={0.299792458 / max_frequency_ghz:.12g}")
        if band is not None:
            if isinstance(band, bool) or not isinstance(band, int) or not 1 <= band <= 10:
                raise ValueError("ALMA band must be an integer from 1 to 10.")
            filters.append(f"band_list='{band}'")
        if instrument:
            filters.append("instrument_name=" + _string(instrument))
        if start is not None:
            filters.append(f"t_max>={start}")
        if end is not None:
            filters.append(f"t_min<{end}")
        cols = "obs_publisher_did,member_ous_uid,proposal_id,target_name,s_ra,s_dec,t_min,t_max,em_min,em_max,instrument_name,band_list,data_rights"
        rows = _tap(ALMA, f"SELECT TOP {limit} {cols} FROM ivoa.obscore WHERE " + " AND ".join(filters) + " ORDER BY t_min DESC", limit)
        items = []
        for row in rows:
            if row.get("data_rights")!="Public":
                continue
            native = row.get("member_ous_uid") or row.get("obs_publisher_did")
            if not native:
                continue
            items.append(_record("alma", native, row, "https://almascience.nrao.edu/aq/?" + urlencode({"member_ous_id": native}),
                                 dataset_id=row.get("proposal_id"), instrument=row.get("instrument_name"),
                                 observed_start_mjd=_float(row.get("t_min")), observed_end_mjd=_float(row.get("t_max")),
                                 wavelength_min_m=_float(row.get("em_min")), wavelength_max_m=_float(row.get("em_max")),
                                 band=row.get("band_list"), access="public"))
        return _response(items, "alma", possible_truncation=len(rows) == limit, warnings=warnings)
    except (UpstreamError, ValueError) as exc:
        return _error(exc, source)


def register(mcp) -> None:
    """Register the bounded domain tools with the shared FastMCP instance."""
    for fn in (search_astronomical_objects, get_object_details, search_telescope_observations,
               get_sky_imagery, search_radio_observations, get_alma_dsharp_continuum):
        mcp.tool(structured_output=True)(fn)

