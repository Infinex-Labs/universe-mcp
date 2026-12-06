"""Typed MCP contracts for bounded science, manifests, and resource artifacts."""
import csv
import hashlib
import io
import json
import re
import time
from datetime import datetime, timezone
from threading import BoundedSemaphore,Lock
from typing import Any, Literal
from urllib.parse import urlsplit
from core import DATA_DIR, http_bytes, lookup, result, remember, UpstreamError
from science_worker import ScienceError, execute
from earth_tools import sentinel_c1_rights
from request_scope import scoped_dir

_FRAME=Literal["icrs","galactic","fk5"]
_SCALE=Literal["utc","tai","tt","tdb"]
_LIMIT=BoundedSemaphore(2)
_STORE=Lock()
_PLANETS={"earth_search","planetary_computer","copernicus","usgs_astrogeology","nasa_pds"}
_ASSET_PATHS={
 "e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com":"/sentinel-2-c1-l2a/",
 "e84-earth-search-sentinel-data.s3.amazonaws.com":"/sentinel-2-c1-l2a/",
 "s3.us-west-2.amazonaws.com":"/e84-earth-search-sentinel-data/sentinel-2-c1-l2a/",
 "lambda.gsfc.nasa.gov":"/data/",
 "archive.stsci.edu":"/hlsps/glass-jwst/nirspec/",
 "gwosc.org":"/s/events/GW150914/",
}
_JADES="https://archive.stsci.edu/missions/hlsp/jades/goods-s/deephst/nirspec/"
_FIXTURE_HANDLES={}
_GW_RELEASE="https://gwosc.org/events/GW150914/"
_GW_RIGHTS="https://gwosc.org/acknowledgement/"
_GW_CHECKSUMS="https://gwosc.org/GW150914data/md5.txt"
_GW_PINS={
    "H1":("6e6976e932074a3b4e4a398ed02c62e30fcaa2781811762caea04937133583f6","50441a42c13fc1f14e5c4ea5527f1515"),
    "L1":("56706e68c811b15548f1d7ed69d7c48d5fcc62aeb21fbaf131355f3cc5c07189","361ae6a040a9fef7897b1e0124d5b0a1"),
}

def _artifact_root():
    p=scoped_dir(DATA_DIR)/"artifacts";p.mkdir(mode=0o700,parents=True,exist_ok=True);return p

def _asset(url):
    if not isinstance(url,str):return False
    p=urlsplit(url)
    return p.scheme=="https" and not p.username and not p.password and not p.query and not p.fragment and any(
        h==p.hostname and p.path.startswith(prefix) for h,prefix in _ASSET_PATHS.items())

def _asset_dict(record,key):
    assets=record.get("assets")
    if isinstance(assets,dict):
        a=assets.get(key)
        return a if isinstance(a,dict) else {"href":a} if isinstance(a,str) else {}
    if isinstance(assets,list):
        return next((x for x in assets if isinstance(x,dict) and key in {
            x.get("key"),x.get("name"),x.get("asset_id"),x.get("id")}),{})
    return {}

def _product(ref,key):
    record=lookup(ref)
    if not record:
        raise ScienceError("Use a recent stable record ID returned by a Universe lookup")
    a=_asset_dict(record,key)
    url=a.get("href") or a.get("url")
    if not _asset(url):
        raise ScienceError("This source is link-out only, or this asset lacks an approved compute-and-fetch route")
    raw=http_bytes(url,cap=8_000_000)
    digest=hashlib.sha256(raw).hexdigest()
    if a.get("expected_sha256") and digest!=a["expected_sha256"]:
        raise ScienceError("Asset bytes do not match the pinned source release")
    if a.get("published_md5") and hashlib.md5(raw,usedforsecurity=False).hexdigest()!=a["published_md5"]:
        raise ScienceError("Asset bytes do not match the published archive checksum")
    provenance={k:a[k] for k in ("published_md5","checksum_reference") if k in a}
    if record.get("rights_reference"):
        provenance["rights_reference"]=record["rights_reference"]
    return raw,{"record_id":ref,"asset_key":key,"source":record["source"],
                "product_id":record["product_id"],"source_url":record.get("source_url"),
                "doi":record.get("doi"),"license":record.get("license"),"data_kind":record.get("data_kind"),
                "asset_url":url,"asset_sha256":digest,**provenance}

def _stamp(input_refs,op,parameters,payload):
    manifest={"operation":op,"inputs":input_refs,"parameters":parameters,"versions":payload["versions"],
              "created_at":datetime.now(timezone.utc).isoformat()}
    raw=payload["artifact"]
    body,typ,ext=raw if raw else (b"","application/json","json")
    if len(body)>8_000_000:raise ScienceError("Derived artifact is too large")
    token=hashlib.sha256(json.dumps(manifest,sort_keys=True,allow_nan=False).encode()+body).hexdigest()[:32]
    manifest["analysis_id"]=token
    f=_artifact_root()
    with _STORE:
        now=time.time()
        for pf in f.glob("*"):
            if pf.is_file() and now-pf.stat().st_mtime>86400:
                try:pf.unlink()
                except FileNotFoundError:pass
        usage=sum(p.stat().st_size for p in f.glob("*") if p.is_file())
        if usage+len(body)>130_000_000:raise ScienceError("Local analysis storage full")
        if raw:
            (f/f"{token}.artifact").write_bytes(body)
            manifest["artifact"]={"uri":f"universe://artifacts/{token}","media_type":typ,"extension":ext,
                                  "bytes":len(body),"sha256":hashlib.sha256(body).hexdigest(),"expiry_seconds":86400}
        (f/f"{token}.json").write_text(json.dumps(manifest,allow_nan=False),encoding="utf-8")
    return manifest

def _read_token(token,ext):
    if not re.fullmatch("[a-f0-9]{32}",token):raise ValueError("Unknown artifact or analysis ID")
    f=_artifact_root()/f"{token}.{ext}"
    try:
        if time.time()-f.stat().st_mtime>86400:raise ValueError("Analysis expired")
        return f.read_bytes()
    except FileNotFoundError:raise ValueError("Analysis expired or unknown") from None

def _spec(op,params,refs=(),blob_name="raw"):
    if not _LIMIT.acquire(timeout=2): return result("server_busy",warnings=["Try again with smaller inputs or later."])
    try:
        source_refs=[]
        # No caller-controlled URLs or path names. Each asset is a key on a verified product.
        for i,(ref,key) in enumerate(refs):
            if op=="crop_public_cog":
                record=lookup(ref)
                if not record or record.get("source")!="earth_search":
                    raise ScienceError("Use a public Earth Search scene record")
                match=_asset_dict(record,key)
                url=match.get("href") or match.get("url")
                if not _asset(url) or not urlsplit(url).path.lower().endswith(".tif"):
                    raise ScienceError("Selected band is not a verified public COG")
                rights=sentinel_c1_rights(record.get("source"),record.get("dataset_id"),record.get("observed_at"),modified=True)
                if not rights.get("attribution"):
                    raise ScienceError("Refresh the Collection 1 scene to verify its acquisition year and attribution before exporting.")
                params["upstream_asset"]=url
                params["tiff_tags"]={"UNIVERSE_SOURCE_ATTRIBUTION":rights["attribution"],
                    "UNIVERSE_DATA_POLICY":rights["rights_reference"],
                    "UNIVERSE_SOURCE_PRODUCT":record["product_id"],"UNIVERSE_SOURCE_ASSET":key,
                    "UNIVERSE_ARCHIVE_COLLECTION":rights["collection_reference"],
                    "UNIVERSE_SAMPLE_ENCODING":"Native source values, not automatically calibrated or cloud-masked"}
                source_refs.append({"record_id":ref,"asset_key":key,"source":record["source"],
                                    "product_id":record["product_id"],"source_url":record.get("source_url"),
                                    "observed_at":record.get("observed_at"),"dataset_id":record.get("dataset_id"),
                                    "raster_bands":match.get("raster_bands",[]),**rights})
                continue
            raw,meta=_product(ref,key)
            params[blob_name if i==0 else blob_name+"_b"]=raw
            source_refs.append(meta)
        compact={}
        for k,v in params.items():
            if isinstance(v,(list,tuple,dict,bytes)):
                encoded=v if isinstance(v,bytes) else json.dumps(v,allow_nan=False,separators=(",",":")).encode()
                if len(encoded)>3_000_000 and not isinstance(v,bytes):raise ScienceError("Scientific request exceeds three megabytes")
                compact[k]={"sha256":hashlib.sha256(encoded).hexdigest(),"bytes":len(encoded)}
            else:compact[k]=v
        payload=execute(op,params,timeout=55 if op=="crop_public_cog" else 25)
        manifest=_stamp(source_refs,op,compact,payload)
        return result("success",results=payload["results"],analysis=manifest)
    except UpstreamError as e:
        return result(e.status,upstream_status=e.http_status,warnings=["Asset retrieval was not completed."])
    except (ScienceError,ValueError) as e:
        return result("analysis_not_completed",warnings=[str(e)])
    finally:_LIMIT.release()

def register(mcp):
    @mcp.resource("universe://artifacts/{artifact_id}",mime_type="application/octet-stream")
    def read_artifact(artifact_id:str)->bytes:
        """Retrieve a previously generated, byte-bounded artifact. Expires after one day."""
        return _read_token(artifact_id,"artifact")

    @mcp.tool(structured_output=True)
    def get_analysis_manifest(analysis_id:str)->dict[str,Any]:
        """Return versioned inputs, parameters and short-lived artifact references."""
        try:return result("success",analysis=json.loads(_read_token(analysis_id,"json")))
        except ValueError:return result("not_found",warnings=["Analysis has expired or its ID is unknown."])

    @mcp.tool(structured_output=True)
    def convert_scientific_units(values:list[float],from_unit:str,to_unit:str,
                                 equivalency:Literal["none","spectral"]="none")->dict[str,Any]:
        """Convert dimensionally compatible units; explicitly opt into spectral equivalence."""
        if len(from_unit)>50 or len(to_unit)>50:raise ValueError("Unit strings too long")
        return _spec("convert_scientific_units",locals())

    @mcp.tool(structured_output=True)
    def convert_coordinates(longitude_deg:list[float],latitude_deg:list[float],from_frame:_FRAME="icrs",
                            to_frame:_FRAME="galactic")->dict[str,Any]:
        """Convert static ICRS, Galactic and FK5 directions (no inferred proper motion)."""
        return _spec("convert_coordinates",locals())

    @mcp.tool(structured_output=True)
    def convert_time_scale(values:list[str],from_scale:_SCALE="utc",to_scale:_SCALE="tt")->dict[str,Any]:
        """Convert ISO time values between UTC, TAI, TT and TDB, retaining the declared scale."""
        if not 1<=len(values)<=3000 or any(len(v)>35 for v in values):raise ValueError("Time sample count or value too large")
        return _spec("convert_time_scale",locals())

    @mcp.tool(structured_output=True)
    def calculate_redshift_distance(redshift:list[float],h0:float=67.66,omega_m:float=.30966)->dict[str,Any]:
        """Compute luminosity, comoving and angular diameter distances with an explicit FlatLambdaCDM model."""
        return _spec("calculate_redshift_distance",locals())

    @mcp.tool(structured_output=True)
    def crossmatch_catalogues(ra_a:list[float],dec_a:list[float],ra_b:list[float],dec_b:list[float],
                              radius_arcsec:float=1)->dict[str,Any]:
        """Crossmatch two bounded ICRS lists and report all returned matches and ambiguity."""
        return _spec("crossmatch_catalogues",locals())

    @mcp.tool(structured_output=True)
    def generate_sky_map(ra_deg:list[float],dec_deg:list[float])->dict[str,Any]:
        """Plot equatorial ICRS positions as a labelled Aitoff map."""
        return _spec("generate_sky_map",locals())

    @mcp.tool(structured_output=True)
    def calculate_spectral_index(positive:list[list[float]],negative:list[list[float]],
                                 index:Literal["NDVI","NDWI","NBR"]="NDVI",mask:list[list[float]]|None=None)->dict[str,Any]:
        """Compute (positive-negative)/(positive+negative) for already registered, masked bands.
        NDVI uses NIR/red; water NDWI green/NIR; NBR NIR/SWIR2. Supply correct calibrated inputs."""
        return _spec("calculate_spectral_index",locals())

    @mcp.tool(structured_output=True)
    def render_fits(record_id:str,asset_key:str,hdu:int=0,plane:int=0)->dict[str,Any]:
        """Render a small FITS image from an approved asset; preserve WCS and original reference."""
        return _spec("render_fits",{"hdu":hdu,"plane":plane},[(record_id,asset_key)])

    @mcp.tool(structured_output=True)
    def crop_public_cog(record_id:str,asset_key:str,bounds_wgs84:list[float],max_side:int=512)->dict[str,Any]:
        """Read a small public Sentinel COG window via bounded HTTP ranges and return a GeoTIFF crop (nearest-neighbor downsampling only if needed)."""
        import math
        if len(bounds_wgs84)!=4 or not all(map(math.isfinite,bounds_wgs84)):raise ValueError("Use [west,south,east,north]")
        w,s,e,n=bounds_wgs84
        if not (-180<=w<e<=180 and -90<=s<n<=90 and e-w<=.3 and n-s<=.3 and 32<=max_side<=1024):
            raise ValueError("Use a non-wrapping AOI of at most 0.3° and 32–1,024 pixels per side")
        return _spec("crop_public_cog",{"bounds":bounds_wgs84,"max_side":max_side},[(record_id,asset_key)])

    @mcp.tool(structured_output=True)
    def render_geotiff(record_id:str,asset_key:str,band:int=1)->dict[str,Any]:
        """Render a small GeoTIFF cutout preserving band, CRS and source reference."""
        return _spec("render_geotiff",{"band":band},[(record_id,asset_key)])

    @mcp.tool(structured_output=True)
    def calculate_zonal_statistics(record_id:str,asset_key:str,polygon:list[list[float]],band:int=1)->dict[str,Any]:
        """Calculate count, bounds and mean for a closed polygon in the raster's CRS."""
        if not 4<=len(polygon)<=500 or polygon[0]!=polygon[-1] or any(len(a)!=2 for a in polygon):
            raise ValueError("Use one closed polygon of 4–500 two-dimensional positions")
        g={"type":"Polygon","coordinates":[polygon]}
        return _spec("calculate_zonal_statistics",{"band":band,"geometry":g},[(record_id,asset_key)])

    @mcp.tool(structured_output=True)
    def reproject_and_crop(record_id:str,asset_key:str,dst_epsg:int,bounds:list[float],width:int,height:int,
                           band:int=1,resampling:Literal["nearest","bilinear"]="nearest")->dict[str,Any]:
        """Reproject a GeoTIFF band to given bounds (in destination CRS) and export a bounded artifact."""
        if len(bounds)!=4 or not 1<=width<=2000 or not 1<=height<=2000 or not 1000<=dst_epsg<=65535:
            raise ValueError("Invalid dimensions, bounds or EPSG code")
        return _spec("reproject_and_crop",{"band":band,"bounds":bounds,"width":width,"height":height,
                     "dst_epsg":dst_epsg,"resampling":resampling},[(record_id,asset_key)])

    @mcp.tool(structured_output=True)
    def compare_images(record_a:str,asset_a:str,record_b:str,asset_b:str,band:int=1)->dict[str,Any]:
        """Difference two aligned, calibrated comparable rasters. Reject an incompatible grid or units."""
        return _spec("compare_images",{"band":band},[(record_a,asset_a),(record_b,asset_b)])

    @mcp.tool(structured_output=True)
    def build_image_mosaic(record_a:str,asset_a:str,record_b:str,asset_b:str,band:int=1)->dict[str,Any]:
        """Combine two compatible aligned rasters, preferring the first valid pixel in overlaps."""
        return _spec("build_image_mosaic",{"band":band},[(record_a,asset_a),(record_b,asset_b)])

    @mcp.tool(structured_output=True)
    def analyze_spectrum(wavelength:list[float]|None=None,flux:list[float]|None=None,error:list[float]|None=None,
                         wavelength_unit:str="",flux_unit:str="",record_id:str|None=None,asset_key:str|None=None,
                         hdu:int=1)->dict[str,Any]:
        """Plot calibrated data or approved FITS spectral columns and identify candidate features, not species."""
        if record_id and asset_key: refs=[(record_id,asset_key)]
        elif not record_id and not asset_key and wavelength is not None and flux is not None and wavelength_unit and flux_unit:refs=[]
        else:raise ValueError("Supply either a complete record/asset pair or both arrays and their units")
        return _spec("analyze_spectrum",{"x":wavelength,"y":flux,"error":error,"x_unit":wavelength_unit,
                     "y_unit":flux_unit,"xlabel":"Wavelength","ylabel":"Flux","hdu":hdu},refs)

    @mcp.tool(structured_output=True)
    def analyze_public_spectrum(min_wavelength_angstrom:float=4000,max_wavelength_angstrom:float=7000)->dict[str,Any]:
        """Retrieve the public GLASS-JWST calibrated galaxy stack and plot a bounded spectral window.
        This is a composite of released observed spectra, not a single original observation."""
        if not 100<=min_wavelength_angstrom<max_wavelength_angstrom<=27000 or max_wavelength_angstrom-min_wavelength_angstrom>6000:
            raise ValueError("Choose a finite interval within 100–27,000 Å, at most 6,000 Å wide")
        name="hlsp_glass-jwst_jwst_nirspec_abell2744_v1_spec-template.fits"
        url="https://archive.stsci.edu/hlsps/glass-jwst/nirspec/"+name
        ref=remember("mast",name,{"source_url":"https://archive.stsci.edu/hlsp/glass-jwst",
            "title":"GLASS-JWST Abell 2744 calibrated composite spectrum","doi":"10.17909/kw3c-n857",
            "units":{"wavelength":"Angstrom","flux":"erg cm-2 s-1 Angstrom-1"},"access":"public",
            "license":"CC BY 4.0","data_kind":"calibrated_composite","assets":{"spectrum":{"href":url}}})
        return _spec("analyze_spectrum",{"hdu":1,"xlabel":"Wavelength","ylabel":"Flux density",
                      "wavelength_range":[min_wavelength_angstrom,max_wavelength_angstrom],
                      "spectrum_kind":"GLASS-JWST calibrated composite, not a single observation"},[(ref,"spectrum")])

    @mcp.tool(structured_output=True)
    def plot_scientific_data(x:list[float],y:list[float],x_unit:str,y_unit:str,error:list[float]|None=None,
                             xlabel:str="X",ylabel:str="Y")->dict[str,Any]:
        """Plot bounded numerical data with axis units and optional uncertainty bars."""
        if any(len(a)>80 for a in (x_unit,y_unit,xlabel,ylabel)):raise ValueError("Plot labels too long")
        return _spec("plot_scientific_data",locals())

    @mcp.tool(structured_output=True)
    def generate_light_curve(time_values:list[float],flux:list[float],time_unit:str,flux_unit:str,time_scale:_SCALE="tdb",
                             errors:list[float]|None=None)->dict[str,Any]:
        """Generate a labelled light curve from quality-filtered samples and stated time standard."""
        return _spec("generate_light_curve",{"x":time_values,"y":flux,"error":errors,"x_unit":time_unit,
              "y_unit":flux_unit,"time_scale":time_scale,"xlabel":"Time","ylabel":"Flux"})

    @mcp.tool(structured_output=True)
    def detect_periodicity(time_values:list[float],values:list[float],time_unit:str,min_period:float,max_period:float,
                           errors:list[float]|None=None)->dict[str,Any]:
        """Search for candidate periods, not significance, with Lomb–Scargle."""
        return _spec("detect_periodicity",{"x":time_values,"y":values,"error":errors,"min_period":min_period,
                     "max_period":max_period,"x_unit":time_unit,"y_unit":""})

    @mcp.tool(structured_output=True)
    def analyze_gravitational_wave(strain:list[float],sample_hz:float,detector:Literal["H1","L1","V1","K1"],
                                   gps_start:float,low_hz:float=35,high_hz:float=350)->dict[str,Any]:
        """Plot a supplied, bounded public detector strain segment, not a model waveform or detection claim."""
        return _spec("analyze_gravitational_wave",locals())

    @mcp.tool(structured_output=True)
    def analyze_gravitational_wave_event(event:Literal["GW150914"]="GW150914",
        detector:Literal["H1","L1"]="H1",seconds:float=4,low_hz:float=35,high_hz:float=350)->dict[str,Any]:
        """Fetch a bounded published GWOSC detector file and plot the measured strain near GW150914."""
        if not 1<=seconds<=16:raise ValueError("Select a segment of one to sixteen seconds")
        from pathlib import PurePosixPath
        prefix="H" if detector=="H1" else "L"
        url=f"https://gwosc.org/s/events/GW150914/{prefix}-{detector}_LOSC_4_V2-1126259446-32.hdf5"
        native=PurePosixPath(url).name
        sha, md5 = _GW_PINS[detector]
        ref=remember("gwosc",native,{"source_url":_GW_RELEASE, "doi":"10.7935/K5MW2F23",
                "title":f"GW150914 {detector} measured strain", "assets":{"strain":{"href":url,
                "expected_sha256":sha,"published_md5":md5,"checksum_reference":_GW_CHECKSUMS}},
                "data_kind":"detector_observation", "license":"CC BY 4.0", "rights_reference":_GW_RIGHTS})
        return _spec("analyze_gravitational_wave",{"detector":detector,"event_gps":1126259462.44,
                     "seconds":seconds,"low_hz":low_hz,"high_hz":high_hz},[(ref,"strain")])

    @mcp.tool(structured_output=True)
    def calculate_orbit(tle_line1:str,tle_line2:str,times_utc:list[str],
                        object_purpose:Literal["civilian_science_or_education"]="civilian_science_or_education")->dict[str,Any]:
        """SGP4 for civilian science or education satellite TLEs (not targeting, reentry or flight control)."""
        if not 1<=len(times_utc)<=120 or any(len(t)>35 for t in times_utc):raise ValueError("Time array too large")
        return _spec("calculate_orbit",{"tle":[tle_line1,tle_line2],"times":times_utc,"object_purpose":object_purpose})

    @mcp.tool(structured_output=True)
    def predict_passes(tle_line1:str,tle_line2:str,times_utc:list[str],lat:float,lon:float,height_m:float=0,
                       min_elevation:float=10)->dict[str,Any]:
        """Estimate public ISS amateur-observer visibility at supplied times; geometric prediction only."""
        if tle_line1[2:7]!="25544" or tle_line2[2:7]!="25544":
            raise ValueError("This version supports the public ISS catalogue ID only")
        if not 1<=len(times_utc)<=120 or any(len(t)>35 for t in times_utc) or not -90<=lat<=90 or not -180<=lon<=180 or not -400<=height_m<=6500 or not 0<=min_elevation<=90:
            raise ValueError("Invalid times or observer geometry")
        return _spec("predict_passes",{"tle":[tle_line1,tle_line2],"times":times_utc,"lat":lat,"lon":lon,
                                       "height_m":height_m,"min_elevation":min_elevation})

    @mcp.tool(structured_output=True)
    def export_dataset(record_ids:list[str],format:Literal["json","csv"]="json")->dict[str,Any]:
        """Export bounded, approved metadata rows, not restricted upstream file content."""
        if not 1<=len(record_ids)<=100:raise ValueError("Use 1–100 stable record IDs")
        rows=[lookup(ref) for ref in record_ids]
        def metadata(r):
            return {k:r.get(k) for k in ("source","record_id","dataset_id","product_id","source_url","observed_at","title")}
        values=[metadata(r) for r in rows if r and r.get("source")!="nasa_ads"]
        if not values:return result("not_found",warnings=["No exportable metadata found"])
        if format=="json":
            artifact=(json.dumps(values,allow_nan=False).encode(),"application/json","json")
        else:
            # Protect spreadsheet consumers from formula injection.
            clean=lambda v: "'"+v if isinstance(v,str) and v.lstrip().startswith(("=","@","+","-","\t","\r")) else v
            f=io.StringIO();w=csv.DictWriter(f,fieldnames=list(values[0]));w.writeheader()
            w.writerows({k:clean(v) for k,v in row.items()} for row in values)
            artifact=(f.getvalue().encode(),"text/csv","csv")
        manifest=_stamp([{"record_id":r["record_id"]} for r in values],"export_dataset",
                       {"format":format},{"versions":{},"artifact":artifact})
        return result("success" if len(values)==len(record_ids) else "partial",count=len(values),analysis=manifest)
