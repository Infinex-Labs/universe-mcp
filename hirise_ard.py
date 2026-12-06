"""Bounded native raster pixel sample from public USGS MRO HiRISE ARD."""
import hashlib
import json
import math
import re
from datetime import datetime, timedelta
from typing import Any

from core import http_bytes, http_json, remember, result, UpstreamError, upstream_result
from cog_access import open_bounded_cog
from science_worker import ScienceError

SOURCE="usgs_astrogeology"
COLL="mro_hirise_uncontrolled_observations"
STAC=f"https://stac.astrogeology.usgs.gov/api/collections/{COLL}/items/"
ASSET_BASE="https://astrogeo-ard.s3-us-west-2.amazonaws.com/mars/mro/hirise/uncontrolled/"
DOC="https://www.usgs.gov/centers/astrogeology-science-center/science/analysis-ready-data"


def raster_sample(url,shape,col,row,side,nodata):
    import numpy as np
    import rasterio
    from rasterio.windows import Window
    with open_bounded_cog(url,byte_budget=3_145_728) as (ds,raw):
        if ((ds.height,ds.width)!=shape or not 1<=ds.count<=4 or ds.count!=1 or ds.dtypes!=("uint16",) or
            float(ds.nodata)!=nodata or not ds.crs or "Mars" not in ds.crs.to_wkt()):
            raise ValueError("COG identity or raster profile differs from STAC")
        try:
            a=ds.read(1,window=Window(col,row,side,side),masked=True)
        except rasterio.errors.RasterioError:
            if raw.read_error:
                raise raw.read_error from None
            raise
        if raw.read_error:
            raise raw.read_error
        mask=np.ma.getmaskarray(a)
        vals=[[None if bool(mask[r,c]) else int(a.data[r,c]) for c in range(side)] for r in range(side)]
        return vals, ds.crs.to_wkt(), raw.total, raw.bytes_fetched


def get_hirise_ard_sample(item_id:str,col:int|None=None,row:int|None=None,side:int=4)->dict[str,Any]:
    """Read up to 8×8 original USGS HiRISE uncontrolled red ARD COG pixels by Mars raster indices."""
    if (not re.fullmatch(r"(?:ESP|PSP|TRA)_[0-9]{6}_[0-9]{4}_RED",item_id) or
        type(side) is not int or not 1<=side<=8 or (col is None)!=(row is None) or
        any(type(v) is not int or not 0<=v<=100000 for v in (col,row) if v is not None)):
        raise ValueError("Use a USGS HiRISE red observation ID, both optional pixel coordinates, and a side of 1–8.")
    url=STAC+item_id
    stem=ASSET_BASE+item_id+"/"+item_id
    data_url=stem+".tif"
    try:
        obj=http_json(url,cap=110_000)
        p=obj["properties"]
        if (obj["id"]!=item_id or obj["collection"]!=COLL or obj["type"]!="Feature"
                or p["ssys:targets"]!=["Mars"] or p["license"]!="CC0-1.0"):
            raise ValueError("STAC record is not a verified Mars public profile")
        observed_at=p["datetime"]
        if (not isinstance(observed_at,str) or len(observed_at)>40 or
                datetime.fromisoformat(observed_at).utcoffset()!=timedelta(0)):
            raise ValueError("Invalid native UTC observation time")
        asset=obj["assets"]["image"]
        if asset["href"]!=data_url or asset.get("roles")!=["data"] or "profile=cloud-optimized" not in asset["type"]:
            raise ValueError("Source raster does not match approved USGS asset")
        shape=tuple(p["proj:shape"])
        if len(shape)!=2 or any(type(v) is not int or not 1<=v<=100000 for v in shape):
            raise ValueError("Invalid native STAC dimensions")
        if col is None:
            col,row=(shape[1]-side)//2,(shape[0]-side)//2
        if not 0<=col<=shape[1]-side or not 0<=row<=shape[0]-side:
            return result("invalid_request",source=SOURCE,results=[],shape_rc=shape,message="Pixel window is outside the native raster.")
        band,=asset["raster:bands"]
        nodata,scale,offset=(band[k] for k in ("nodata","scale","offset"))
        if (band["unit"]!="DN" or band["data_type"]!="uint16" or nodata!=0 or
            any(type(v) not in (int,float) or not math.isfinite(v) for v in (scale,offset))):
            raise ValueError("Invalid source band metadata")
        pixels,wkt,total,fetched=raster_sample(data_url,shape,col,row,side,nodata)
        doc_sha=hashlib.sha256(json.dumps(obj,sort_keys=True,allow_nan=False,separators=(",",":")).encode()).hexdigest()
        sample_sha=hashlib.sha256(json.dumps({"row":row,"col":col,"dn":pixels},separators=(",",":")).encode()).hexdigest()
    except UpstreamError as exc:
        return upstream_result(exc,SOURCE)
    except ScienceError as exc:
        return result("unsupported_asset",source=SOURCE,results=[],message=str(exc))
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError,OSError):
        return result("unexpected_response",source=SOURCE,results=[],message="Provider did not match the public HiRISE ARD profile.")
    key=f"{COLL}/{item_id}/{doc_sha}"
    product={"source":SOURCE,"dataset_id":COLL,"product_id":key,"item_id":item_id,"body":"Mars","source_url":url,
             "asset_url":data_url,"license":"CC0-1.0","rights_reference":DOC,"documentation_url":DOC,
             "attribution":"USGS Astrogeology; NASA/JPL/University of Arizona HiRISE",
             "source_record_sha256":doc_sha,"observed_at":observed_at,"native_shape_rows_columns":shape,
             "native_crs_wkt":wkt,"source_asset_bytes":total,"native_band_scale_offset":{"scale":scale,"offset":offset}}
    ref=remember(SOURCE,key,product)
    return result("success",source=SOURCE,results=[{**product,"record_id":ref,"row":row,"col":col,"sample_side":side,
                  "native_values_dn":pixels,"sample_sha256":sample_sha,"ranged_bytes_read":fetched}],
                  warnings=["USGS reprojected observation, uncontrolled geolocation, not raw sensor or elevation. Numeric sample is stored DN; scale/offset are not applied.",
                            "Pixel coordinates are native raster indices, not Earth coordinates or navigation data."])
