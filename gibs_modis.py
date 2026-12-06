"""Checked geographic WMTS browser tiles for two public GIBS MODIS layers."""
from dataclasses import dataclass
from datetime import date
import hashlib
import io
import math
from threading import Lock
import time
from typing import Any, Literal
from xml.etree.ElementTree import ParseError

from defusedxml.ElementTree import fromstring
from defusedxml.common import DefusedXmlException
from PIL import Image

from core import UpstreamError, http_bytes, remember, result, upstream_result

SOURCE = "nasa_gibs"
BASE = "https://gibs.earthdata.nasa.gov/wmts/epsg4326/best"
CAPABILITIES = BASE + "/1.0.0/WMTSCapabilities.xml"
DOC = "https://nasa-gibs.github.io/gibs-api-docs/access-basics/"
CREDIT = "https://gis.earthdata.nasa.gov/portal/home/item.html?id="
LAYERS = {
    "terra": ("MODIS_Terra_CorrectedReflectance_TrueColor", CREDIT+"780c03ffe3dc42e8bb03ca3b07bb283e", date(2000,2,24)),
    "aqua": ("MODIS_Aqua_CorrectedReflectance_TrueColor", CREDIT+"7e2b03d9331b4df785f7c64959df8fd8", date(2002,7,3)),
}
NS = {"w":"http://www.opengis.net/wmts/1.0","o":"http://www.opengis.net/ows/1.1"}
CRS = "urn:ogc:def:crs:OGC:1.3:CRS84"
MATRIX = "250m"
TILE_SIZE = 512
# This particular geographic GIBS matrix has a 288-degree Level 0 span and
# pads its right/bottom edges. It is not the usual 2^(z+1) by 2^z grid.
SCALE0 = 223632905.6114871
_TTL = 15 * 60
_LOCK = Lock()
_cached = None


@dataclass(frozen=True)
class Layer:
    title: str
    template: str
    ranges: tuple[tuple[date,date], ...]


def _grid(level):
    span = 288 / 2**level
    return math.ceil(360/span), math.ceil(180/span), span


def _template(layer):
    return BASE + "/" + layer + "/default/{Time}/{TileMatrixSet}/{TileMatrix}/{TileRow}/{TileCol}.jpeg"


def _text(node, path):
    return (node.findtext(path, "", NS) or "").strip()


def _one(nodes):
    if len(nodes)!=1:
        raise ValueError("Expected a unique official WMTS resource.")
    return nodes[0]


def _parse(raw):
    tree=fromstring(raw)
    if tree.tag != "{"+NS["w"]+"}Capabilities" or tree.get("version")!="1.0.0":
        raise ValueError("Unexpected WMTS version.")
    matrix=_one([n for n in tree.findall("w:Contents/w:TileMatrixSet", NS) if _text(n,"o:Identifier")==MATRIX])
    if _text(matrix,"o:SupportedCRS")!=CRS:
        raise ValueError("WMTS coordinate system changed.")
    all_levels=matrix.findall("w:TileMatrix", NS)
    for z in range(9):
        item=_one([n for n in all_levels if _text(n,"o:Identifier")==str(z)])
        w,h,_=_grid(z)
        fields=("w:MatrixWidth","w:MatrixHeight","w:TileWidth","w:TileHeight")
        if (tuple(int(_text(item,key)) for key in fields)!=(w,h,TILE_SIZE,TILE_SIZE) or
                tuple(map(float,_text(item,"w:TopLeftCorner").split()))!=(-180,90) or
                not math.isclose(float(_text(item,"w:ScaleDenominator")),SCALE0/2**z,rel_tol=1e-10)):
            raise ValueError("WMTS grid profile changed.")
    mapped={}
    for key,(name,_,_) in LAYERS.items():
        layer=_one([n for n in tree.findall("w:Contents/w:Layer",NS) if _text(n,"o:Identifier")==name])
        limits=layer.findall("w:TileMatrixSetLink/w:TileMatrixSetLimits",NS)
        if (limits or _text(layer,"w:TileMatrixSetLink/w:TileMatrixSet")!=MATRIX or
                _text(layer,"w:Style/o:Identifier")!="default" or _text(layer,"w:Format")!="image/jpeg" or
                _text(layer,"o:WGS84BoundingBox/o:LowerCorner")!="-180 -90" or
                _text(layer,"o:WGS84BoundingBox/o:UpperCorner")!="180 90"):
            raise ValueError("Layer bounding box, style, matrix or format changed.")
        templates=[v.get("template","") for v in layer.findall("w:ResourceURL",NS)
                   if v.get("resourceType")=="tile" and v.get("format")=="image/jpeg" and "{Time}" in v.get("template","")]
        if _one(templates)!=_template(name):
            raise ValueError("Official dated template changed.")
        dim=_one([n for n in layer.findall("w:Dimension",NS) if _text(n,"o:Identifier")=="Time"])
        values=dim.findall("w:Value",NS)
        ranges=[]
        if not 1<=len(values)<=120 or _text(dim,"o:UOM")!="ISO8601":
            raise ValueError("Time profile is not the expected bounded daily list.")
        for node in values:
            parts=(node.text or "").strip().split("/")
            if len(parts)==1:
                start=end=date.fromisoformat(parts[0])
            elif len(parts)==3 and parts[-1]=="P1D":
                start,end=map(date.fromisoformat,parts[:2])
            else:
                raise ValueError("Unexpected GIBS time cadence.")
            if start>end or ranges and start<=ranges[-1][1]:
                raise ValueError("Unexpected overlapping or unsorted intervals.")
            ranges.append((start,end))
        mapped[key]=Layer(_text(layer,"o:Title"),templates[0],tuple(ranges))
    return mapped


def _capabilities():
    global _cached
    # Only the small parsed public metadata and its digest are held in memory.
    with _LOCK:
        now=time.monotonic()
        if _cached and now-_cached[0] < _TTL:
            return _cached[1:]
        raw=http_bytes(CAPABILITIES,cap=8_000_000)
        data=_parse(raw)
        _cached=(now,data,hashlib.sha256(raw).hexdigest())
        return _cached[1:]


def get_gibs_tile(day:date,row:int,col:int,zoom:int=1,
                  sensor:Literal["terra","aqua"]="terra",verify_bytes:bool=False)->dict[str,Any]:
    """Get a NASA GIBS Terra/Aqua MODIS true-color Earth tile as a source link. Verification decodes JPEG and checks advertised daily coverage and CRS84 grid."""
    if (type(day) is not date or sensor not in LAYERS or type(verify_bytes) is not bool or
            any(type(v) is not int for v in (row,col,zoom)) or not 0<=zoom<=8):
        raise ValueError("Use a MODIS platform, ISO date, and integer GIBS matrix indices at levels 0–8.")
    width,height,span=_grid(zoom)
    if not 0<=row<height or not 0<=col<width:
        raise ValueError("Tile indices outside the GIBS CRS84 matrix.")
    layer,credit,first=LAYERS[sensor]
    if day<first:
        return result("date_not_advertised",source=SOURCE,results=[],
                      warnings=["The date predates the documented MODIS layer. No other date was substituted."])
    link=_template(layer).format(Time=day.isoformat(),TileMatrixSet=MATRIX,TileMatrix=zoom,TileRow=row,TileCol=col)
    native_hash=cap_hash=tile_length=None
    try:
        if verify_bytes:
            profiles,cap_hash=_capabilities()
            profile=profiles[sensor]
            if not any(start<=day<=end for start,end in profile.ranges):
                return result("date_not_advertised",source=SOURCE,results=[],capabilities_url=CAPABILITIES,
                              warnings=["The date is not in the current advertised daily intervals. No nearby date was substituted."])
            tile=http_bytes(link,cap=700_000)
            if not tile.startswith(b"\xff\xd8\xff") or not tile.endswith(b"\xff\xd9"):
                raise ValueError("Invalid JPEG framing.")
            with Image.open(io.BytesIO(tile),formats=("JPEG",)) as image:
                if image.size!=(TILE_SIZE,TILE_SIZE) or image.mode!="RGB" or image.format!="JPEG":
                    raise ValueError("Unexpected native tile profile.")
                image.load()
                # An opaque placeholder JPEG can be syntactically valid.
                if all(lo==hi for lo,hi in image.getextrema()):
                    return result("empty_tile",source=SOURCE,results=[],
                                  warnings=["Provider returned a uniform browse tile, not verified imagery."])
            tile_length=len(tile)
            native_hash=hashlib.sha256(tile).hexdigest()
    except UpstreamError as exc:
        return upstream_result(exc,SOURCE)
    except (ValueError,TypeError,ParseError,DefusedXmlException,OSError,Image.DecompressionBombError):
        return result("unexpected_response",source=SOURCE,results=[],
                      warnings=["The official capabilities or JPEG did not match this MODIS rendered WMTS profile."])
    west,north=-180+col*span,90-row*span
    matrix_bounds=[west,north-span,west+span,north]
    coverage=[west,max(-90,north-span),min(180,west+span),north]
    key=f"{layer}/{day.isoformat()}/{zoom}/{row}/{col}"
    item={
        "source":SOURCE,"product_id":key,"provider_route":"modis_truecolor_wmts","title":layer,"source_url":link,"dataset_id":layer,
        "requested_tile_date":day.isoformat(),"product_kind":"rendered","crs":"EPSG:4326",
        "wmts_crs":CRS,"bbox_order":"west south east north (longitude latitude degrees)",
        "tile_matrix_set":MATRIX,"zoom":zoom,"tile_row":row,"tile_col":col,
        "matrix_width":width,"matrix_height":height,"pixel_size_deg":span/TILE_SIZE,
        "matrix_tile_bbox_deg":matrix_bounds,"nominal_earth_bbox_deg":coverage,"tile_format":"jpeg",
        "width_pixels":TILE_SIZE,"height_pixels":TILE_SIZE,
        "tile_bytes_verified":True if verify_bytes else None,"day_advertised":True if verify_bytes else None,
        "tile_byte_length":tile_length,"native_jpeg_sha256":native_hash,
        "capabilities_sha256":cap_hash,"capabilities_url":CAPABILITIES,"protocol_documentation":DOC,
        "layer_attribution_url":credit,"credit":"NASA EOSDIS Global Imagery Browse Services (GIBS); MODIS/"+sensor.title(),
    }
    ref=remember(SOURCE,f"{key}/{native_hash or 'link-only'}",item)
    return result("success",source=SOURCE,results=[{**item,"record_id":ref}],warnings=[
        "Rendered MODIS true color, not original radiance, surface reflectance science values, cloud mask, or precise acquisition time.",
        "A day can be advertised without valid imagery at every location. The bbox is the nominal WMTS coverage, not current observation or guaranteed cloud-free pixels.",
        "Use the named GIBS layer attribution; no reuse claim for other layers. Original files stay on NASA's server.",
    ])
