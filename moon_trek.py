"""A bounded, provenance-preserving Moon Trek WMTS rendered tile adapter."""
from decimal import Decimal, InvalidOperation
import hashlib
import io
from typing import Any
from xml.etree.ElementTree import ParseError

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from PIL import Image, UnidentifiedImageError

from core import http_bytes, remember, result, UpstreamError, upstream_result

SOURCE="moon_trek"
LAYER="LRO_WAC_Mosaic_Global_303ppd_v02"
BASE=f"https://trek.nasa.gov/tiles/Moon/EQ/{LAYER}/1.0.0"
CAPABILITIES=BASE+"/WMTSCapabilities.xml"
DOC="https://trek.nasa.gov/tiles/apidoc/trekAPI.html"
PUBLIC_ACCESS="https://trek.nasa.gov/moon/"
NS={"w":"http://www.opengis.net/wmts/1.0","o":"http://www.opengis.net/ows/1.1"}
CRS="urn:ogc:def:crs:EPSG::104903"
MATRIX="default028mm"


def _matrix(raw:bytes,zoom:int):
    tree=fromstring(raw)
    if tree.tag!="{"+NS["w"]+"}Capabilities" or tree.attrib.get("version")!="1.0.0":
        raise ValueError("Not a supported WMTS service description")
    layers=tree.findall("w:Contents/w:Layer",NS)
    mats=tree.findall("w:Contents/w:TileMatrixSet",NS)
    if len(layers)!=1 or len(mats)!=1:
        raise ValueError("Unexpected WMTS layer count")
    layer,mat=layers[0],mats[0]
    def txt(element,path):
        return (element.findtext(path,"",NS) or "").strip()
    if (txt(layer,"o:Identifier")!=LAYER or txt(layer,"w:Format")!="image/jpeg" or
        txt(layer,"w:Style/o:Identifier")!="default" or txt(layer,"w:TileMatrixSetLink/w:TileMatrixSet")!=MATRIX or
        txt(mat,"o:Identifier")!=MATRIX or txt(mat,"o:SupportedCRS")!=CRS):
        raise ValueError("WMTS product, CRS or style changed")
    if (tuple(Decimal(x) for x in txt(layer,"o:BoundingBox/o:LowerCorner").split())!=(-180,-90) or
        tuple(Decimal(x) for x in txt(layer,"o:BoundingBox/o:UpperCorner").split())!=(180,90)):
        raise ValueError("Unexpected lunar global bounds")
    matches=[item for item in mat.findall("w:TileMatrix",NS) if txt(item,"o:Identifier")==str(zoom)]
    if len(matches)!=1:
        raise ValueError("Matrix level not uniquely present")
    item=matches[0]
    names=("w:MatrixWidth","w:MatrixHeight","w:TileWidth","w:TileHeight")
    if tuple(Decimal(txt(item,n)) for n in names)!=(2**(zoom+1),2**zoom,256,256) or tuple(
        Decimal(x) for x in txt(item,"w:TopLeftCorner").split())!=(-180,90):
        raise ValueError("Unexpected lunar matrix scaling or origin")


def get_moon_trek_tile(zoom:int=0,row:int=0,col:int=0,verify_bytes:bool=True)->dict[str,Any]:
    """Inspect a rendered Moon Trek LRO WAC mosaic tile, not instrument radiance or elevation."""
    if (any(type(v) is not int for v in (zoom,row,col)) or not 0<=zoom<=6 or
            not 0<=row<2**zoom or not 0<=col<2**(zoom+1) or type(verify_bytes) is not bool):
        raise ValueError("Invalid Moon Trek tile matrix position")
    url=f"{BASE}/default/{MATRIX}/{zoom}/{row}/{col}.jpg"
    caps_hash=jpeg_hash=None
    try:
        if verify_bytes:
            cap=http_bytes(CAPABILITIES,cap=70_000)
            _matrix(cap,zoom)
            caps_hash=hashlib.sha256(cap).hexdigest()
            jpeg=http_bytes(url,cap=600_000)
            with Image.open(io.BytesIO(jpeg),formats=("JPEG",)) as im:
                if im.size!=(256,256) or im.mode not in ("L","RGB") or im.format!="JPEG":
                    raise ValueError("Unexpected dimensions or JPEG format")
                im.load()
            if not jpeg.endswith(b"\xff\xd9"):
                raise ValueError("Invalid JPEG terminator")
            jpeg_hash=hashlib.sha256(jpeg).hexdigest()
    except UpstreamError as e:
        return upstream_result(e,SOURCE)
    except (ParseError,DefusedXmlException,InvalidOperation,UnidentifiedImageError,ValueError,OSError,
            Image.DecompressionBombError):
        return result("unexpected_response",source=SOURCE,results=[],warnings=["Provider response did not match the supported Luna WAC WMTS profile."])
    span=180/2**zoom
    north,west=90-row*span,-180+col*span
    key=f"lro-wac/{zoom}/{row}/{col}"
    product={"source":SOURCE,"product_id":key,"source_url":url,"product_kind":"rendered","body":"Moon",
            "dataset_id":LAYER,"tile_matrix_id":MATRIX,"wmts_provider_crs":CRS,
            "lunar_bounds_lonlat_deg":[west,north-span,west+span,north] if verify_bytes else None,
            "width_pixels":256 if verify_bytes else None,"height_pixels":256 if verify_bytes else None,
            "tile_bytes_verified":True if verify_bytes else None,"native_jpeg_sha256":jpeg_hash,
            "native_capabilities_sha256":caps_hash,"capabilities_url":CAPABILITIES,
            "credits":"NASA/JPL Solar System Treks; NASA LRO/LROC WAC team","documentation_url":DOC,"public_access_reference":PUBLIC_ACCESS}
    ref=remember(SOURCE,f"{key}/{jpeg_hash or 'link_only'}",product)
    return result("success",source=SOURCE,results=[{**product,"record_id":ref}],warnings=[
        "Rendered lunar mosaic JPEG, not calibrated radiance, original sensor pixels or elevation. Bounds are nominal WMTS lunar tiles, not Earth coordinates.",
        "NASA Trek documents anonymous access to basic data. Credit the instrument and publisher; do not infer rights for other layers or advanced tools."])
