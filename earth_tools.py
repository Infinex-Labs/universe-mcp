"""Bounded Earth-observation adapters. Product links are not a grant to redistribute."""
from __future__ import annotations

import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from typing import Any, Literal
from urllib.parse import quote, urlencode, urlsplit

from core import UpstreamError, http_json, lookup, remember, result
import cmr_mod13
import cdse_l2a

Source = Literal["earth_search", "copernicus", "planetary_computer", "earthdata_cmr", "asf", "usgs_earthexplorer"]
BASES = {
    "earth_search": "https://earth-search.aws.element84.com/v1",
    "copernicus": "https://stac.dataspace.copernicus.eu/v1",
    "planetary_computer": "https://planetarycomputer.microsoft.com/api/stac/v1",
    "usgs_earthexplorer": "https://landsatlook.usgs.gov/stac-server",
}
DEFAULT_COLLECTION = {
    "earth_search": "sentinel-2-c1-l2a",
    "copernicus": "sentinel-2-l2a",
    "planetary_computer": "sentinel-2-l2a",
    "earthdata_cmr": "MOD13Q1",
    "asf": "Sentinel-1",
    "usgs_earthexplorer": "landsat-c2l2-sr",
}
# Explicit collection list. Expand only after recording fixture, coverage and rights.
COLLECTIONS = {
    "earth_search": {"sentinel-2-c1-l2a", "sentinel-2-l2a", "landsat-c2-l2", "sentinel-1-grd", "cop-dem-glo-30"},
    "copernicus": {"sentinel-2-l2a", "sentinel-1-grd", "sentinel-1-slc", "sentinel-3-olci-2-lfr"},
    "planetary_computer": {"sentinel-2-l2a", "landsat-c2-l2", "sentinel-1-rtc", "cop-dem-glo-30"},
    "earthdata_cmr": {"MOD13Q1", "MOD11A1", "MYD13Q1", "VNP46A2", "GPM_3IMERGHH", "ATL03"},
    "usgs_earthexplorer": {"landsat-c2l2-sr", "landsat-c2l2-st"},
    "asf": {"Sentinel-1", "Sentinel-1A", "Sentinel-1B", "NISAR", "ALOS", "SMAP"},
}
CLOUD_COLLECTIONS = {"sentinel-2-c1-l2a", "sentinel-2-l2a", "landsat-c2-l2", "landsat-c2l2-sr", "landsat-c2l2-st"}
CMR = "https://cmr.earthdata.nasa.gov/search/granules.umm_json"
ASF = "https://api.daac.asf.alaska.edu/services/search/param"
ASF_LOGIN_GUIDE = "https://docs.asf.alaska.edu/asf_search/downloading/"
ASF_GRD_HD_SCENE = re.compile(r"S1A_IW_GRDH_1S[A-Z]{2}_[0-9]{8}T[0-9]{6}_[0-9]{8}T[0-9]{6}_[0-9]{6}_[0-9A-F]{6}_[0-9A-F]{4}")
SAFETY = {
    "earth_search": ("public_subset", "See the upstream collection licence. An asset may use requester-pays or require credentials."),
    "copernicus": ("metadata_public_download_may_require_account", "Product downloads can require a Copernicus account and OAuth token; verify collection licence."),
    "planetary_computer": ("metadata_public_signed_download", "Protected files require an upstream Shared Access Signature. No signed URLs are issued by this adapter."),
    "earthdata_cmr": ("metadata_public_download_varies", "Earthdata Login and individual data policies may apply; check the authoritative collection."),
    "usgs_earthexplorer": ("metadata_public_only", "LandsatLook STAC metadata only, not EarthExplorer M2M or an authenticated download. Data access routes may require separate authorization or incur cloud egress costs."),
    "asf": ("metadata_public_download_requires_earthdata_login", "Earthdata Login generally required. JERS-1 and RADARSAT-1 have additional agreement requirements."),
}
PUBLIC_IMAGES = {"earth_search": {"sentinel-2-c1-l2a", "sentinel-2-l2a"}}
EARTH_OPEN_HOSTS = {"e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com",
                    "e84-earth-search-sentinel-data.s3.amazonaws.com",
                    "sentinel-cogs.s3.us-west-2.amazonaws.com", "sentinel-cogs.s3.amazonaws.com"}
STABLE = re.compile(r"[a-z][a-z0-9_]{0,63}:[a-f0-9]{24}\Z")
CMR_GRANULE = re.compile(r"G[0-9]{1,20}-[A-Za-z0-9_.-]{1,96}\Z")

S2_C1 = "sentinel-2-c1-l2a"
S2_COG_REGISTRY = "https://registry.opendata.aws/sentinel-2-l2a-cogs/"
S2_DATA_NOTICE = "https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice"
S2_C1_COLLECTION = BASES["earth_search"] + "/collections/" + S2_C1
PC_S2_COLLECTION = BASES["planetary_computer"] + "/collections/sentinel-2-l2a"


def _sentinel_attribution(observed_at, modified=False):
    try:
        if not isinstance(observed_at, str) or len(observed_at) > 40 or "T" not in observed_at:
            return {}
        stamp = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
        if stamp.tzinfo is None or not 2015 <= stamp.astimezone(timezone.utc).year <= 2099:
            return {}
        credit = "Contains modified Copernicus Sentinel data" if modified else "Copernicus Sentinel data"
        return {"attribution": f"{credit} {stamp.astimezone(timezone.utc).year}"}
    except (ValueError, OverflowError):
        return {}


def sentinel_c1_rights(source, collection, observed_at, *, modified=False):
    """Product-specific dataset policy, distinct from the catalog's access mode."""
    if source!="earth_search" or collection!=S2_C1:
        return {}
    return {"rights_reference": S2_DATA_NOTICE, "archive_reference": S2_COG_REGISTRY,
            "collection_reference": S2_C1_COLLECTION,
            "policy_scope": "Earth Search Sentinel-2 Collection 1 Level-2A only",
            **_sentinel_attribution(observed_at, modified)}


def _token(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_:.+-]{1,240}", value) or value in (".", ".."):
        raise ValueError("Use a provider-native identifier, not a URL or path.")
    return value

def _url(value: Any, allowed: set[str], allow_query: bool = False) -> str | None:
    if not isinstance(value, str) or len(value) > 4096 or "\\" in value or any(ord(c) <= 32 for c in value):
        return None
    try:
        p = urlsplit(value)
        if (p.scheme == "https" and p.hostname in allowed and p.port in (None, 443)
                and p.username is None and p.password is None and not p.fragment
                and (allow_query or not p.query)):
            return value
    except ValueError:
        pass
    return None

def _collection(source: str, name: str | None) -> str:
    if source not in COLLECTIONS:
        raise ValueError("Unsupported Earth-adapter source. Use discover_datasets to view full scope.")
    name = name or DEFAULT_COLLECTION[source]
    if name not in COLLECTIONS[source]:
        raise ValueError("Collection is not configured for this provider; choose a registered collection.")
    return name

def _saved(source: str, native_id: str, record: dict[str, Any]) -> dict[str, Any]:
    # Include the collection in the lookup namespace when native feature IDs may overlap.
    namespace = f"{record['dataset_id']}:{native_id}" if source in BASES else native_id
    ref = remember(source, namespace, record)
    return {**record, "product_ref": ref, "record_id": ref}

def _stac_record(source: str, collection: str, item: dict[str, Any]) -> dict[str, Any]:
    native_id = _token(item["id"])
    props = item.get("properties") or {}
    api = BASES[source]
    landing = f"{api}/collections/{quote(collection, safe='')}/items/{quote(native_id, safe='')}"
    cdse = cdse_l2a.protected_facts(item) if (source, collection)==(cdse_l2a.SOURCE, cdse_l2a.COLLECTION) else {}
    assets = []
    for key, asset in (item.get("assets") or {}).items():
        if not isinstance(asset, dict):
            continue
        url = (_url(asset.get("href"), EARTH_OPEN_HOSTS)
               if collection in PUBLIC_IMAGES.get(source, set()) else None)
        # No signed URL, bulk proxy, undocumented permission, or user-controlled upstream fetch.
        raster = asset.get("raster:bands")
        bands = []
        for entry in raster[:16] if isinstance(raster, list) else []:
            if not isinstance(entry, dict):
                continue
            band = {field: entry[field] for field in ("scale", "offset", "nodata", "spatial_resolution")
                    if type(entry.get(field)) in (int, float) and -1e20 <= entry[field] <= 1e20}
            for field in ("data_type", "unit"):
                if isinstance(entry.get(field), str) and len(entry[field]) <= 40:
                    band[field] = entry[field]
            bands.append(band)
        if cdse:
            native=cdse_l2a.native_band(asset,key)
            if native:
                bands=[native]
        assets.append({"asset_id": key, "media_type": asset.get("type"), "roles": asset.get("roles", []),
                       "title": asset.get("title"), "native_resolution": asset.get("gsd"),
                       "raster_bands": bands, "size_bytes": asset.get("file:size"), "url": url,
                       "access": "public_asset_link" if url else SAFETY[source][0]})
    observed_at = props.get("datetime") or props.get("start_datetime")
    rights = sentinel_c1_rights(source, collection, observed_at)
    if (source, collection) == ("planetary_computer", "sentinel-2-l2a"):
        rights = {"rights_reference": S2_DATA_NOTICE, "collection_reference": PC_S2_COLLECTION,
                  "policy_scope": "Planetary Computer Sentinel-2 Level-2A only; asset access is separate.",
                  **_sentinel_attribution(observed_at)}
    record = {
        "source": source, "dataset_id": collection, "product_id": native_id, **rights,
        **({"provider_route": "landsatlook_stac"} if source=="usgs_earthexplorer" else
           {"provider_route":"sentinel2_c1_public_cog"} if rights and source=="earth_search" else
           {"provider_route":"planetary_computer_sentinel2_stac"} if rights and source=="planetary_computer" else {}),
        "source_url": landing, "citation": landing,
        "observed_at": observed_at,
        "observed_until": props.get("end_datetime"), "published_at": props.get("published"),
        "footprint": item.get("geometry"), "bbox": item.get("bbox"),
        "cloud_cover_percent": props.get("eo:cloud_cover"), "instrument": props.get("instruments"),
        "platform": props.get("platform"), "product_level": props.get("processing:level"),
        "native_resolution": props.get("gsd"), "asset_ids": [x["asset_id"] for x in assets],
        "assets": assets, "access": SAFETY[source][0],
        "licence": (S2_DATA_NOTICE if rights else
                    "https://www.usgs.gov/landsat-missions/landsat-collection-2-level-2-science-products"
                    if source=="usgs_earthexplorer" else "https://registry.opendata.aws/sentinel-2-l2a-cogs/"
                    if collection in PUBLIC_IMAGES.get(source, set()) else None),
        "access_note": SAFETY[source][1],
    }
    return {**record, **cdse}

def _cmr_record(entry: dict[str, Any]) -> dict[str, Any]:
    meta, product = entry["meta"], entry["umm"]
    native_id = _token(meta["concept-id"])
    if not CMR_GRANULE.fullmatch(native_id):
        raise ValueError("Invalid Earthdata granule concept ID")
    url = CMR + "?" + urlencode({"concept_id": native_id})
    short_name=product.get("CollectionReference",{}).get("ShortName")
    record={"source": "earthdata_cmr", "dataset_id": short_name,
            "product_id": native_id, "provider_product_id": product.get("GranuleUR"),
            "source_url": url, "citation": url,
            "observed_at": product.get("TemporalExtent", {}).get("RangeDateTime", {}).get("BeginningDateTime"),
            "footprint": product.get("SpatialExtent"), "cloud_cover_percent": None,
            "asset_ids": [], "assets": [], "access": SAFETY["earthdata_cmr"][0],
            "access_note": SAFETY["earthdata_cmr"][1]}
    if short_name==cmr_mod13.SHORT_NAME:
        record.update(cmr_mod13.mod13_fields(meta,product))
    return record

def _asf_record(item: dict[str, Any]) -> dict[str, Any]:
    props = item.get("properties") or {}
    scene = _token(props["sceneName"])
    native_id = _token(props.get("fileID") or scene)
    url = ASF + "?" + urlencode({"product_list" if props.get("fileID") else "granule_list": native_id,
                                 "output": "geojson"})
    download = _url(props.get("url"), {"asf.alaska.edu", "datapool.asf.alaska.edu",
                                     "uavsar.asf.alaska.edu", "nisar.asf.alaska.edu"})
    scope = {}
    if props.get("platform") == "Sentinel-1A" and props.get("processingLevel") == "GRD_HD":
        expected = f"https://datapool.asf.alaska.edu/GRD_HD/SA/{scene}.zip"
        if not ASF_GRD_HD_SCENE.fullmatch(scene) or native_id != scene + "-GRD_HD" or download != expected:
            download = None
        else:
            scope = {"download_policy_scope": "ASF Sentinel-1A IW GRD_HD product ZIP",
                     "download_guide": ASF_LOGIN_GUIDE, "rights_reference": S2_DATA_NOTICE,
                     "distributor": "Alaska Satellite Facility DAAC"}
            acquired = props.get("startTime")
            stamp = scene.split("_")[4]
            same_timestamp = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}T{stamp[9:11]}:{stamp[11:13]}:{stamp[13:15]}Z"
            if acquired == same_timestamp and 2014 <= int(stamp[:4]) <= 2099:
                scope["attribution"] = f"Copernicus Sentinel data {acquired[:4]}"
    assets = [{"asset_id": "product", "url": download, "access": "earthdata_login"}] if download else []
    return {"source": "asf", "dataset_id": props.get("platform"), "product_id": native_id, "scene_id": scene,
            "source_url": url, "citation": url, "observed_at": props.get("startTime"),
            "footprint": item.get("geometry"), "cloud_cover_percent": None,
            "instrument": props.get("sensor"), "product_level": props.get("processingLevel"),
            "polarization": props.get("polarization"), "orbit_direction": props.get("flightDirection"),
            "asset_ids": [x["asset_id"] for x in assets], "assets": assets, "access": SAFETY["asf"][0],
            "access_note": SAFETY["asf"][1], **scope}

def _search_one(source, collection, bounds, interval, cloud, limit):
    if source in BASES:
        payload = {"collections": [collection], "bbox": bounds, "datetime": interval, "limit": limit}
        if collection in CLOUD_COLLECTIONS and source != "usgs_earthexplorer":
            if source == "copernicus":
                payload.update({"filter-lang": "cql2-json",
                                "filter": {"op": "<=", "args": [{"property": "eo:cloud_cover"}, cloud]}})
            else:
                payload["query"] = {"eo:cloud_cover": {"lte": cloud}}
        if source=="usgs_earthexplorer":
            body = http_json(BASES[source] + "/search", params={"collections":collection,
                "bbox":",".join(map(str,bounds)), "datetime":interval, "limit":limit})
        else:
            body = http_json(BASES[source] + "/search", payload=payload)
        features = body["features"]
        records = []
        for item in features[:limit]:
            if item.get("collection") != collection:
                continue
            record = _stac_record(source, collection, item)
            cover = record["cloud_cover_percent"]
            if collection in CLOUD_COLLECTIONS and (
                type(cover) not in (int, float) or not 0 <= cover <= cloud
            ):
                continue
            records.append(record)
        return records, any(link.get("rel") == "next" for link in body.get("links", []))
    since, until = interval.split("/")
    bbox = ",".join(map(str, bounds))
    if source == "earthdata_cmr":
        query={"short_name":collection,"bounding_box":bbox,"temporal":f"{since},{until}","page_size":limit}
        if collection==cmr_mod13.SHORT_NAME:
            query.update(collection_concept_id=cmr_mod13.COLLECTION,provider=cmr_mod13.PROVIDER,version=cmr_mod13.VERSION)
        body=http_json(CMR,params=query,headers={"Client-Id":"UniverseMCP"})
        records=[]
        for entry in body["items"][:limit]:
            row=_cmr_record(entry)
            if row["dataset_id"]!=collection:
                raise ValueError("CMR returned a different collection.")
            if collection==cmr_mod13.SHORT_NAME and (
                    cmr_mod13.timestamp(row["observed_until"]) < cmr_mod13.timestamp(since) or
                    cmr_mod13.timestamp(row["observed_at"]) > cmr_mod13.timestamp(until)):
                raise ValueError("CMR returned a non-overlapping composite interval.")
            records.append(row)
        return records, int(body.get("hits",0))>limit
    w,s,e,n = bounds
    geom = f"POLYGON(({w} {s},{e} {s},{e} {n},{w} {n},{w} {s}))"
    data = http_json(ASF, params={"platform": collection, "intersectsWith": geom, "start": since,
        "end": until, "maxResults": limit, "output": "geojson"})
    return [_asf_record(x) for x in data["features"][:limit]], len(data["features"]) >= limit

def search_earth_observations(west: float, south: float, east: float, north: float, start: date, end: date,
                              max_cloud_percent: float = 30, limit: int = 5,
                              source: Source | None = None, providers: list[Source] | None = None,
                              collection: str | None = None) -> dict[str, Any]:
    """Search Earth observations by AOI/date. USGS returns public LandsatLook STAC metadata, not M2M results. Cloud is a scene-level filter."""
    if not 1 <= limit <= 10:
        raise ValueError("limit must be in 1..10")
    if not all(math.isfinite(v) for v in (west, south, east, north, max_cloud_percent)):
        raise ValueError("Use finite bounding coordinates and percentage")
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90 and
            east - west <= 4 and north - south <= 4):
        raise ValueError("Use a non-wrapping bounding box no wider or taller than 4 degrees")
    if not 0 <= max_cloud_percent <= 100 or not 0 <= (end - start).days <= 366:
        raise ValueError("Use 0–100% cloud and an inclusive range of at most 367 days")
    if source and providers is not None:
        raise ValueError("Choose either one source or a providers list")
    chosen = [source] if source else (providers if providers is not None else ["earth_search"])
    if not 1 <= len(chosen) <= 5 or len(set(chosen)) != len(chosen):
        raise ValueError("Provide one to five distinct providers")
    if collection and len(chosen) != 1:
        raise ValueError("Choose one provider when specifying a provider-native collection")
    products = [(p, _collection(p, collection)) for p in chosen]
    interval = f"{start}T00:00:00Z/{end}T23:59:59.999Z"
    warnings = ["Scene cloud cover is not AOI cloud cover."]
    successes, failures, truncated = [], [], False
    with ThreadPoolExecutor(max_workers=len(products)) as executor:
        futures = []
        for p, col in products:
            if p=="usgs_earthexplorer":
                warnings.append("USGS LandsatLook STAC search filters scene cloud locally within the returned page; narrow dates for additional matches. No M2M request was made.")
            if col not in CLOUD_COLLECTIONS:
                warnings.append(f"{p}/{col}: no comparable optical cloud filter; cloud cover is not enforced.")
            futures.append((p, executor.submit(_search_one, p, col, [west, south, east, north],
                                                interval, max_cloud_percent, limit)))
        for p, future in futures:
            try:
                matched, more = future.result()
                successes.append(matched)
                truncated |= more
            except (UpstreamError, KeyError, TypeError, ValueError, AttributeError) as exc:
                failures.append({"source": p, "status": getattr(exc, "status", "unexpected_response"),
                                 "upstream_status": getattr(exc, "http_status", None)})
    merged = [records[i] for i in range(limit) for records in successes if i < len(records)]
    if len(merged) > limit:
        truncated = True
    selected = [_saved(r["source"], r["product_id"], r) for r in merged[:limit]]
    if truncated:
        warnings.append("Limited batch. Narrow the dates, area or source for more complete results.")
    if failures:
        warnings.append("One or more upstream searches failed; no unlisted source was substituted.")
    status = ("error" if not successes else "partial" if failures or truncated else
              "success" if selected else "empty")
    return result(status, source=chosen[0] if len(chosen) == 1 else None, providers=chosen,
                  results=selected, failures=failures, warnings=warnings)

def _imagery_result(source: str, record: dict[str, Any]) -> dict[str, Any]:
    previews = [a["url"] for a in record.get("assets", []) if a.get("url") and
                ({"thumbnail", "overview", "visual"} & set(a.get("roles") or []))]
    return result("success", source=source, product=record, preview_urls=previews,
                  warnings=[record.get("access_note") or SAFETY[source][1], "Metadata and links only. No raw imagery bytes were downloaded."])

def get_earth_imagery(product_id: str, source: Source | None = None,
                      dataset_id: str | None = None) -> dict[str, Any]:
    """Resolve a stable product_ref or fetch an exact native Earth product; returns metadata and permitted links."""
    native_id = _token(product_id)
    if STABLE.fullmatch(native_id) and native_id.split(":", 1)[0] in COLLECTIONS:
        cached = lookup(native_id)
        if not cached:
            return result("empty", warnings=["Earth product reference expired; rerun search or use the native ID with its provider."])
        cached_source = cached.get("source")
        if cached_source not in COLLECTIONS or (source and source != cached_source) or (
            dataset_id and dataset_id != cached.get("dataset_id")
        ):
            raise ValueError("The stable reference does not match the requested Earth provider or collection.")
        return _imagery_result(cached_source, {**cached, "product_ref": native_id})
    source = source or "earth_search"
    collection = _collection(source, dataset_id)
    if source == "earthdata_cmr" and not CMR_GRANULE.fullmatch(native_id):
        raise ValueError("Use a CMR granule concept ID (G…-PROVIDER)")
    try:
        if source in BASES:
            item = http_json(f"{BASES[source]}/collections/{quote(collection, safe='')}/items/{quote(native_id, safe='')}")
            if item.get("id") != native_id or item.get("collection") != collection:
                raise ValueError("Upstream identifier mismatch")
            record = _stac_record(source, collection, item)
        elif source == "earthdata_cmr":
            body = http_json(CMR, params={"concept_id": native_id, "page_size": 1},
                             headers={"Client-Id": "UniverseMCP"})
            if not body["items"]:
                return result("empty", source=source, warnings=["No exact CMR granule match."])
            if len(body["items"])!=1:
                raise ValueError("Expected one exact CMR granule.")
            record = _cmr_record(body["items"][0])
            if dataset_id and dataset_id!=record["dataset_id"]:
                raise ValueError("The CMR granule belongs to a different collection.")
        else:
            body = http_json(ASF, params={"product_list": native_id, "output": "geojson"})
            records = [_asf_record(feature) for feature in body["features"]
                       if (feature.get("properties") or {}).get("fileID") == native_id]
            if not records:
                body = http_json(ASF, params={"granule_list": native_id, "output": "geojson"})
                records = [_asf_record(feature) for feature in body["features"]
                           if (feature.get("properties") or {}).get("sceneName") == native_id]
                if not records:
                    return result("empty", source=source, warnings=["No exact ASF product or scene match."])
                if len(records) > 1:
                    return result("partial", source=source, results=[
                        _saved(source, r["product_id"], r) for r in records[:10]
                    ], warnings=["Multiple ASF products for this exact scene; choose a product ID."])
            record = records[0]
        if record["product_id"] != native_id and not (source == "asf" and record.get("scene_id") == native_id):
            raise ValueError("Upstream identifier mismatch")
        return _imagery_result(source, _saved(source, record["product_id"], record))
    except (UpstreamError, KeyError, TypeError, ValueError, AttributeError) as exc:
        code = getattr(exc, "http_status", None)
        status = "empty" if code == 404 else "error"
        return result(status, source=source, upstream_status=code,
                      warnings=["No exact product returned." if code == 404 else "Upstream unavailable or unexpected response."])

def register(mcp) -> None:
    mcp.tool(structured_output=True)(search_earth_observations)
    mcp.tool(structured_output=True)(get_earth_imagery)
