"""Pinned NASA LP DAAC MOD13Q1 v061 CMR granule metadata and access facts."""
from datetime import datetime, timedelta, timezone
import math
import re

SHORT_NAME="MOD13Q1"
VERSION="061"
COLLECTION="C1748066515-LPCLOUD"
PROVIDER="LPCLOUD"
DOI="10.5067/MODIS/MOD13Q1.061"
COLLECTION_REFERENCE=f"https://cmr.earthdata.nasa.gov/search/concepts/{COLLECTION}.html"
SEARCH_PORTAL=f"https://search.earthdata.nasa.gov/search/granules?p={COLLECTION}"
ACCESS_DOC="https://git.earthdata.nasa.gov/projects/LPDUR/repos/lpdaac_cloud_data_access/browse"
EARTHDATA_LOGIN="https://urs.earthdata.nasa.gov/"
ROUTE="lpcloud_mod13q1_v061"
DAAC="https://data.lpdaac.earthdatacloud.nasa.gov"
NATIVE=re.compile(r"MOD13Q1\.A(?P<year>\d{4})(?P<day>\d{3})\.h(?P<h>\d{2})v(?P<v>\d{2})\.061\.\d{13}\Z")


def timestamp(value):
    if not isinstance(value,str) or len(value)>40 or "T" not in value:
        raise ValueError("Missing MOD13Q1 time.")
    parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Missing MOD13Q1 time zone.")
    return parsed.astimezone(timezone.utc)


def _footprint(product):
    geometry=product["SpatialExtent"]["HorizontalSpatialDomain"]["Geometry"]
    polygons=geometry.get("GPolygons")
    if not isinstance(polygons,list) or not 1<=len(polygons)<=2:
        raise ValueError("Unexpected polygon count.")
    out=[]
    for polygon in polygons:
        points=polygon["Boundary"]["Points"]
        if not isinstance(points,list) or not 4<=len(points)<=40 or polygon.get("ExclusiveZone"):
            raise ValueError("Unexpected MOD13Q1 polygon layout.")
        coordinates=[]
        for p in points:
            xy=[p["Longitude"],p["Latitude"]]
            if (any(type(v) not in (int,float) or not math.isfinite(v) for v in xy) or
                    not -180<=xy[0]<=180 or not -90<=xy[1]<=90):
                raise ValueError("Unexpected point coordinates.")
            coordinates.append(xy)
        if coordinates[0]!=coordinates[-1]:
            coordinates.append(coordinates[0])
        if len({tuple(x) for x in coordinates})<3:
            raise ValueError("Empty MOD13Q1 footprint.")
        out.append([coordinates])
    return {"type":"Polygon","coordinates":out[0]} if len(out)==1 else {"type":"MultiPolygon","coordinates":out}


def mod13_fields(meta,product):
    ref=product["CollectionReference"]
    if (meta.get("collection-concept-id")!=COLLECTION or meta.get("provider-id")!=PROVIDER or
            (ref.get("ShortName"),ref.get("Version"))!=(SHORT_NAME,VERSION)):
        raise ValueError("Returned granule is not the pinned LP DAAC version.")
    name=product.get("GranuleUR","")
    m=NATIVE.fullmatch(name)
    if not m or meta.get("native-id")!=name or not 0<=int(m["h"])<=35 or not 0<=int(m["v"])<=17:
        raise ValueError("Unexpected native MOD13Q1 granule or tile.")
    tr=product["TemporalExtent"]["RangeDateTime"]
    start=timestamp(tr["BeginningDateTime"])
    end=timestamp(tr["EndingDateTime"])
    origin=datetime(int(m["year"]),1,1,tzinfo=timezone.utc)
    doy=int(m["day"])
    if not (1<=doy<=366 and start==origin+timedelta(days=doy-1) and origin.year==start.year
            and start<end<start+timedelta(days=16)):
        raise ValueError("Unexpected MOD13Q1 composite interval.")
    archive=product["DataGranule"]
    if not any(i.get("IdentifierType")=="ProducerGranuleId" and i.get("Identifier")==name
               for i in archive["Identifiers"]):
        raise ValueError("Returned LP DAAC producer identifier differs.")
    revision=meta.get("revision-id")
    if type(revision) is not int or revision<1:
        raise ValueError("Missing CMR granule revision.")
    protected=f"{DAAC}/lp-prod-protected/{SHORT_NAME}.{VERSION}/{name}/{name}.hdf"
    links=product.get("RelatedUrls")
    if (not isinstance(links,list) or not 1<=len(links)<=30 or not
            any(link.get("Type")=="GET DATA" and link.get("URL")==protected for link in links)):
        raise ValueError("Original science file does not match the documented protected LP DAAC route.")
    safe_previews=[]
    for num in (1,2):
        url=f"{DAAC}/lp-prod-public/{SHORT_NAME}.{VERSION}/{name}/BROWSE.{name}.{num}.jpg"
        if any(link.get("Type")=="GET RELATED VISUALIZATION" and link.get("URL")==url for link in links):
            safe_previews.append({"asset_id":f"browse_{num}","url":url,"roles":["overview"],"media_type":"image/jpeg",
                                  "access":"provider_link_unverified","product_kind":"rendered_browse"})
    return {
        "provider_route":ROUTE,"dataset_version":VERSION,"collection_concept_id":COLLECTION,
        "collection_reference":COLLECTION_REFERENCE,"cmr_revision":revision,"archive":"NASA LP DAAC",
        "platform":"Terra","instrument":["MODIS"],"nominal_resolution_m":250,
        "composite_cadence_days":16,"tile_id":f"h{m['h']}v{m['v']}",
        "observed_at":tr["BeginningDateTime"],"observed_until":tr["EndingDateTime"],"footprint":_footprint(product),
        "data_kind":"16_day_vegetation_index_composite_metadata","doi":DOI,"citation":"https://doi.org/"+DOI,
        "asset_ids":[p["asset_id"] for p in safe_previews],"assets":safe_previews,
        "access":"public_granule_metadata","access_note":"LP DAAC requires Earthdata Login for the original archived HDF.",
        "science_file_access":{"status":"sign_in_required","media_type":"application/x-hdf",
                               "access_documentation":ACCESS_DOC,"account_url":EARTHDATA_LOGIN,
                               "official_search":SEARCH_PORTAL,"fetched":False,"file_name":name+".hdf"},
    }
