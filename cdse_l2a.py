"""Copernicus Data Space Sentinel-2 L2A discovery and source-package access facts."""
from datetime import datetime, timezone
import math
import re

SOURCE="copernicus"
COLLECTION="sentinel-2-l2a"
COLLECTION_URL="https://stac.dataspace.copernicus.eu/v1/collections/"+COLLECTION
ACCESS_DOC="https://documentation.dataspace.copernicus.eu/notebook-samples/sentinelhub/getting_started/migration_from_scihub_guide.html"
NOTICE="https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice"
DOWNLOAD_PREFIX="https://download.dataspace.copernicus.eu/odata/v1/Products("
UUID="[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
PRODUCT_LINK=re.compile(re.escape(DOWNLOAD_PREFIX)+r"("+UUID+r")\)/\$value\Z")
NATIVE=re.compile(r"S2(?P<platform>[ABC])_MSIL2A_(?P<start>\d{8}T\d{6})_N(?P<baseline>\d{4})_R\d{3}_T(?P<tile>\d{2}[A-Z]{3})_\d{8}T\d{6}\Z")


def _bounded_number(value, lower, upper):
    return type(value) in (int,float) and lower <= value <= upper and math.isfinite(value)


def protected_facts(item):
    """Describe the named native package without copying upstream asset URLs."""
    name=item.get("id")
    match=NATIVE.fullmatch(name) if isinstance(name,str) else None
    props=item["properties"]
    observed=props["datetime"]
    if not isinstance(observed,str) or len(observed)>40 or "T" not in observed:
        raise ValueError("Missing Sentinel-2 sensing timestamp")
    ts=datetime.fromisoformat(observed.replace("Z","+00:00"))
    if (match is None or ts.tzinfo is None or
            ts.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S")!=match["start"] or
            props.get("platform")!="sentinel-2"+match["platform"].lower() or
            props.get("grid:code")!="MGRS-"+match["tile"] or
            props.get("processing:level") not in {"L2","L2A"} or
            not _bounded_number(props.get("eo:cloud_cover"),0,100)):
        raise ValueError("Inconsistent Sentinel-2 L2A scene identity")
    box=item["bbox"]
    if (not isinstance(box,list) or len(box)!=4 or
            not all(_bounded_number(v,-bound,bound) for v,bound in zip(box,(180,90,180,90))) or
            not(box[0]<box[2] and box[1]<box[3])):
        raise ValueError("Invalid Sentinel-2 geographic bounds")
    package=item["assets"]["Product"]
    link=package.get("href")
    endpoint=PRODUCT_LINK.fullmatch(link) if isinstance(link,str) else None
    size=package.get("file:size")
    if (not endpoint or package.get("type")!="application/zip" or
            package.get("auth:refs")!=["oidc"] or type(size) is not int or not 0<size<20_000_000_000 or
            package.get("file:local_path")!=name+".SAFE.zip"):
        raise ValueError("Unexpected official Sentinel-2 product declaration")
    baseline=match["baseline"]
    return {
        "provider_route":"stac",
        "rights_reference":NOTICE,"licence":NOTICE,"collection_reference":COLLECTION_URL,
        "policy_scope":"Copernicus Data Space Sentinel-2 Level-2A product metadata and official OData SAFE package access",
        "attribution":f"Copernicus Sentinel data {ts.astimezone(timezone.utc).year}",
        "mgrs_tile":match["tile"],"processing_baseline":baseline[:2]+"."+baseline[2:],
        "product_level":"L2A",
        "access":"metadata_public_download_requires_account",
        "access_note":"Public Sentinel-2 Level-2A metadata. The CDSE OData SAFE package requires a Copernicus account and an access token; use the provider workflow. No imagery was downloaded.",
        "science_file_access":{
            "mode":"official_odata_safe_package","status":"sign_in_required","fetched":False,
            "product_uuid":endpoint[1],"size_bytes":size,
            "provider_guide":ACCESS_DOC,
        },
    }


def native_band(asset, key):
    """Translate current STAC raster/bands fields from named CDSE JP2 assets."""
    if asset.get("type")!="image/jp2" or not re.fullmatch(r"(B[0-9A-Z]{2}|SCL)_(10|20|60)m",key):
        return None
    gsd=int(key.rsplit("_",1)[1][:-1])
    if type(asset.get("gsd")) is not int or asset["gsd"]!=gsd:
        return None
    out={"spatial_resolution":gsd}
    if asset.get("data_type") in {"uint8","uint16"}:
        out["data_type"]=asset["data_type"]
    for sk,dk,lo,hi in (("raster:scale","scale",1e-9,1),("raster:offset","offset",-1,1),("nodata","nodata",0,65535)):
        if _bounded_number(asset.get(sk),lo,hi):
            out[dk]=asset[sk]
    return out
