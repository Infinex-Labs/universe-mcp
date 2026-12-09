"""Additional public source adapters with fixed routes and typed query bounds."""
import csv
import hashlib
import io
import re
import gaia_dr3
from datetime import date
from sdo_preview import get_sdo_observation
from typing import Any,Literal
from urllib.parse import quote
from PIL import Image
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import ParseError
from moon_trek import get_moon_trek_tile
from gibs_modis import get_gibs_tile
from ghcn_daily import search_noaa_climate
from hirise_ard import get_hirise_ard_sample
from sdss_lite import get_sdss_dr17_optical_spectrum
from spdf_ace import get_space_plasma_timeseries
from esasky_cheops import get_esasky_cheops_sample
from eso_harps import get_eso_harps_spectrum, has_released
from core import http_json,http_bytes,result,remember,UpstreamError,upstream_result

def _rows(src,rows,**extras):
    return result("success" if rows else "empty",source=src,results=rows,**extras)

def _save(src,key,**data):
    r={"source":src,"product_id":str(key),**data}
    r["record_id"]=remember(src,str(key),r)
    return r

def _index(limit,offset=0):
    if not 1<=limit<=20 or not 0<=offset<=300:raise ValueError("Use limit 1–20 and offset 0–300")

NASA_CKAN = "https://data.nasa.gov/api/3/action/"
NASA_CKAN_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{1,99}")
NASA_CKAN_UUID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")
_NASA_UZC_ID = "55e3b2cb-44d0-479b-864b-f801adb4f01f"
_NASA_UZC_RESOURCE = "649809c1-2a16-45a9-a420-f5385639daea"
_NASA_UZC_CONE = "https://heasarc.gsfc.nasa.gov/xamin/vo/cone"
_NASA_UZC_RIGHTS = "https://www.usa.gov/government-works"


def _nasa_catalogue_science_route(item, resources):
    """Recognize only a pinned catalogue resource; never pass through arbitrary provider URLs."""
    if item.get("id") != _NASA_UZC_ID or item.get("name") != "updated-zwicky-catalog":
        return None
    extras = item.get("extras")
    if not isinstance(extras, list):
        return None
    expected = {"identifier": "ivo://nasa.heasarc/uzc", "accessLevel": "public", "license": _NASA_UZC_RIGHTS}
    for k, v in expected.items():
        if [x.get("value") for x in extras if isinstance(x, dict) and x.get("key") == k] != [v]:
            return None
    links = [x for x in resources if isinstance(x, dict) and x.get("id") == _NASA_UZC_RESOURCE]
    if len(links) != 1 or links[0].get("url") != _NASA_UZC_CONE + "?showoffsets&table=uzc&":
        return None
    return {"provider": "NASA HEASARC", "resource_id": _NASA_UZC_RESOURCE,
            "kind": "parameterized_cone_service", "source_url": _NASA_UZC_CONE + "?showoffsets&table=uzc&",
            "example_url": _NASA_UZC_CONE + "?showoffsets=&table=uzc&RA=10.68458333&DEC=41.26888889&SR=0.005",
            "catalogue_rights_reference": _NASA_UZC_RIGHTS,
            "rights_scope": "Catalogue reference only; no permission to redistribute underlying observations is inferred."}



def _nasa_dataset_row(item):
    src = "data_nasa_gov"
    name, native_id = item.get("name"), item.get("id")
    if (not isinstance(name, str) or not NASA_CKAN_SLUG.fullmatch(name)
        or not isinstance(native_id, str) or not NASA_CKAN_UUID.fullmatch(native_id)):
        raise ValueError("Invalid NASA catalogue record identity")
    license_id = item.get("license_id")
    if license_id in (None, "", "notspecified"):
        rights = "not_specified_by_catalogue"
    elif license_id in ("cc-zero", "us-pd"):
        rights = "public_domain_labelled_by_catalogue"
    else:
        rights = "review_provider_terms"
    resources = item.get("resources", [])
    if not isinstance(resources, list):
        raise ValueError("Expected a NASA catalogue resource list")
    science_route = _nasa_catalogue_science_route(item, resources)
    return _save(src, native_id, title=item.get("title"),
                 license=item.get("license_title"), license_id=license_id, catalogue_rights=rights,
                 catalog_open=item.get("isopen"), catalog_asset_count=len(resources),
                 **({"science_route": science_route} if science_route is not None else {}),
                 published_at=item.get("metadata_created"),
                 source_url="https://data.nasa.gov/dataset/" + name)


def search_nasa_datasets(query:str="",limit:int=5,offset:int=0,dataset_id:str|None=None)->dict[str,Any]:
    """Search NASA catalogue metadata or resolve its exact slug/UUID; no dataset downloads."""
    _index(limit,offset)
    src="data_nasa_gov"
    warnings=["Catalogue metadata only. Review individual assets and reuse terms on the source page."]
    if dataset_id is not None:
        if query or offset or not NASA_CKAN_SLUG.fullmatch(dataset_id):
            raise ValueError("Supply one exact NASA catalogue slug or UUID, without query or offset")
        try:
            value=http_json(NASA_CKAN+"package_show",params={"id":dataset_id},cap=500_000)
            if value.get("success") is not True:
                return result("unexpected_response",source=src,results=[])
            item=value["result"]
            if dataset_id not in (item.get("name"),item.get("id")):
                raise ValueError("Exact NASA catalogue identity mismatch")
            return _rows(src,[_nasa_dataset_row(item)],warnings=warnings)
        except UpstreamError as e:return upstream_result(e,src)
        except (KeyError, TypeError, ValueError, AttributeError):
            return result("unexpected_response",source=src,results=[])
    if not 2<=len(query.strip())<=80 or any(not(c.isalnum() or c in " -_/") for c in query):
        raise ValueError("Use alphanumeric catalogue keywords")
    try:
        value=http_json(NASA_CKAN+"package_search",params={"q":query.strip(),"rows":limit,"start":offset},cap=1_500_000)
        if value.get("success") is not True:return result("unexpected_response",source=src,results=[])
        catalogue=value["result"]
        count=catalogue["count"]
        if type(count) is not int or count < 0 or not isinstance(catalogue["results"],list):
            raise ValueError("Invalid NASA catalogue page")
        records=[_nasa_dataset_row(item) for item in catalogue["results"][:limit]]
        return _rows(src,records,next_offset=offset+limit if offset+limit < min(count,301) else None,
                     warnings=warnings)
    except UpstreamError as e:return upstream_result(e,src)
    except (KeyError, TypeError, ValueError, AttributeError):
        return result("unexpected_response",source=src,results=[])

def search_vizier(ra_deg:float,dec_deg:float,radius_arcsec:float=10,limit:int=5,
                  gaia_use:Literal["link_only","noncommercial_research"]="link_only")->dict[str,Any]:
    """Query the VizieR Gaia DR3 catalogue through the CfA mirror for local noncommercial research or education."""
    _index(limit)
    if not 0<=ra_deg<360 or not -90<=dec_deg<=90 or not 0.1<=radius_arcsec<=120:
        raise ValueError("Use ICRS degrees and a cone of 0.1–120 arcseconds")
    src="vizier"
    block=gaia_dr3.gate(src,gaia_use)
    if block:
        return block
    try:
        cone=float(f"{radius_arcsec:.2f}")
        b=http_bytes(gaia_dr3.VIZIER,params={"-source":gaia_dr3.VIZIER_TABLE,
             "-c":f"{ra_deg:.7f} {dec_deg:+.7f}","-c.rs":f"{cone:.2f}","-out.max":limit,
             "-out":",".join(gaia_dr3.CDS_COLS)},cap=48_000)
        native=gaia_dr3.parse_vizier(b,limit,ra_deg,dec_deg,cone/3600)
        rows=[_save(src,x["source_id"],dataset_id=gaia_dr3.VIZIER_TABLE,frame="ICRS",
                    source_url=gaia_dr3.VIZIER_GUIDE,provider_route="public_subset",
                    catalogue_mirror="VizieR CfA",**gaia_dr3.provenance(),**x) for x in native]
        return _rows(src,rows,warnings=[gaia_dr3.ASTROMETRY_NOTE,
                                        "VizieR may round published numbers relative to ESA TAP."])
    except UpstreamError as e:return upstream_result(e,src)
    except (ValueError,DefusedXmlException,ParseError):return result("unexpected_response",source=src,results=[])

def get_eumetsat_collection(collection_id:str="EO:EUM:DAT:0959")->dict[str,Any]:
    """Get public EUMETSAT collection metadata, not authenticated product downloads."""
    from eumetsat_products import COLL, BROWSE, string
    if not COLL.fullmatch(collection_id):raise ValueError("Invalid EUMETSAT collection ID")
    src="eumetsat"
    url=BROWSE+quote(collection_id,safe="")
    try:
        x=http_json(url,params={"format":"json"})
        c=x.get("collection") if isinstance(x,dict) else None
        props=c.get("properties") if isinstance(c,dict) and c.get("id")==collection_id else None
        if not isinstance(props,dict) or props.get("identifier")!=collection_id:
            return result("unexpected_response",source=src,results=[])
        r=_save(src,collection_id,title=string(props.get("title"),300) or collection_id,
                dataset_id=collection_id,source_url=url+"?format=json",product_kind="collection_metadata",
                download_access="EUMETSAT OAuth for applicable downloads")
        return _rows(src,[r])
    except UpstreamError as e:return upstream_result(e,src)

NASA_LUNAR_IMAGE = "as11-40-5903"
NASA_IMAGE_SEARCH = "https://images-api.nasa.gov/search"
NASA_LUNAR_ASSET_ROOT = "https://images-assets.nasa.gov/image/" + NASA_LUNAR_IMAGE + "/"
NASA_LUNAR_ORIGINAL = NASA_LUNAR_ASSET_ROOT + NASA_LUNAR_IMAGE + "~orig.jpg"
NASA_IMAGE_RULES = "https://www.nasa.gov/nasa-brand-center/images-and-media/"


def _verified_nasa_lunar_image():
    src = "nasa_open_apis"
    payload = http_json(NASA_IMAGE_SEARCH, params={"nasa_id": NASA_LUNAR_IMAGE},
                        cap=100_000)
    items = payload["collection"]["items"]
    if len(items) != 1:
        raise ValueError("Expected one exact lunar image")
    entry = items[0]
    (row,) = entry["data"]
    canonical = [x.get("href") for x in entry["links"]
                 if x.get("rel") == "canonical" and x.get("render") == "image"]
    if (row.get("nasa_id") != NASA_LUNAR_IMAGE or row.get("center") != "JSC"
        or row.get("media_type") != "image" or row.get("date_created") != "1969-07-20T00:00:00Z"
        or entry.get("href") != NASA_LUNAR_ASSET_ROOT + "collection.json"
        or canonical != [NASA_LUNAR_ORIGINAL]):
        raise ValueError("The NASA image identity or official original link changed")
    wire = http_bytes(NASA_LUNAR_ORIGINAL, headers={"Accept": "image/jpeg"}, cap=5_000_000)
    if not wire.startswith(b"\xff\xd8") or not wire.endswith(b"\xff\xd9"):
        raise ValueError("Expected a complete JPEG")
    with Image.open(io.BytesIO(wire)) as photo:
        if photo.format != "JPEG" or photo.size != (5189, 5067) or photo.mode != "RGB":
            raise ValueError("Unexpected original scan format or dimensions")
        photo.load()
        width, height = photo.size
    record = _save(src, NASA_LUNAR_IMAGE, title=row.get("title"), publisher="JSC",
                   captured_on="1969-07-20", product_kind="historical_photo_scan",
                   source_url="https://nssdc.gsfc.nasa.gov/imgcat/html/object_page/a11_h_40_5903.html",
                   original_url=NASA_LUNAR_ORIGINAL, original_verified=True,
                   mime_type="image/jpeg", width=width, height=height, original_bytes=len(wire),
                   original_sha256=hashlib.sha256(wire).hexdigest(),
                   credit="NASA / Neil Armstrong, Apollo 11, AS11-40-5903",
                   rights_reference=NASA_IMAGE_RULES)
    return _rows(src, [record],
                 warnings=["Historical NASA film scan, not calibrated science pixels.",
                           "Use NASA credit and follow NASA media guidance; do not imply endorsement."])


def get_nasa_image(query:str,limit:int=5,verify_original:bool=False)->dict[str,Any]:
    """Find NASA image metadata. Original verification is limited to lunar photo AS11-40-5903."""
    _index(limit)
    if not 2<=len(query.strip())<=80 or any(ord(c)<32 for c in query):raise ValueError("Invalid image query")
    src="nasa_open_apis"
    if verify_original:
        if query.strip().lower() != NASA_LUNAR_IMAGE:
            raise ValueError("Original verification currently supports AS11-40-5903 only")
        try:
            return _verified_nasa_lunar_image()
        except UpstreamError as e:
            return upstream_result(e,src)
        except (ValueError, KeyError, TypeError, AttributeError, OSError, Image.DecompressionBombError):
            return result("unexpected_response",source=src,results=[],
                          warnings=["Could not validate the exact NASA image or original JPEG."])
    try:
        x=http_json(NASA_IMAGE_SEARCH,params={"q":query,"media_type":"image","page_size":limit},cap=500_000)
        rows=[]
        for item in x.get("collection",{}).get("items",[])[:limit]:
            d=(item.get("data") or [{}])[0]
            rid=d.get("nasa_id")
            if isinstance(rid,str) and re.fullmatch("[a-zA-Z0-9_.-]{1,80}",rid):
                rows.append(_save(src,rid,title=d.get("title"),published_at=d.get("date_created"),
                             publisher=d.get("center"),description=str(d.get("description",""))[:800],
                             source_url=f"https://images.nasa.gov/details/{quote(rid,safe='')}"))
        return _rows(src,rows,warnings=["Metadata only. Individual image credits and reuse restrictions remain applicable."])
    except UpstreamError as e:return upstream_result(e,src)

def get_cmb_map_reference(provider:Literal["nasa_lambda","esa_planck"]="nasa_lambda",
                          verify_header:bool=False)->dict[str,Any]:
    """Return an official CMB data reference and optionally check a published WMAP FITS header."""
    if provider=="esa_planck":
        return result("provider_portal_required",source=provider,source_url="https://pla.esac.esa.int/pla/",
              warnings=["Official Planck archive link. The product basket or a supported machine route must be verified separately."],results=[])
    url="https://lambda.gsfc.nasa.gov/data/map/dr5/skymaps/9yr/smoothed/wmap_band_smth_iqumap_r9_9yr_K_v5.fits"
    try:
        okay=None
        if verify_header:
            from core import public_byte_range
            header,_=public_byte_range(url,0,2880)
            okay=header.startswith(b"SIMPLE  =")
            if not okay:return result("unexpected_response",source=provider,results=[])
        return _rows(provider,[_save(provider,"wmap-9yr-pol-smoothed-k",source_url="https://lambda.gsfc.nasa.gov/",
                      title="WMAP nine-year smoothed K-band I/Q/U sky map",
                      product_kind="science_map_reference",fits_header_verified=okay,assets={"map":{"href":url}})],
                      warnings=["FITS header is not complete sky-map verification. Map format and scientific units must be read before analysis."])
    except UpstreamError as e:return upstream_result(e,provider)

def search_eso_public_observations(ra_deg:float,dec_deg:float,radius_deg:float=.05,limit:int=5)->dict[str,Any]:
    """Search bounded ESO ObsCore metadata and surface only rows with a past public release date."""
    _index(limit)
    if not 0<=ra_deg<360 or not -90<=dec_deg<=90 or not .001<=radius_deg<=.5:raise ValueError("Use a valid ICRS cone")
    src="eso"
    q=(f"SELECT TOP {limit} obs_publisher_did,instrument_name,s_ra,s_dec,dataproduct_type,obs_release_date,em_min,em_max "
       f"FROM ivoa.ObsCore WHERE INTERSECTS(CIRCLE('ICRS',{ra_deg:.7f},{dec_deg:.7f},{radius_deg:.7f}),s_region)=1")
    try:
        raw=http_bytes("https://archive.eso.org/tap_obs/sync",params={"REQUEST":"doQuery","LANG":"ADQL","FORMAT":"csv","QUERY":q},
                       headers={"Accept":"text/csv"},cap=450_000)
        reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        if "obs_publisher_did" not in (reader.fieldnames or []):return result("unexpected_response",source=src,results=[])
        rows=[_save(src,x["obs_publisher_did"],title=x.get("instrument_name"),native=x,spectral_axis_unit="m",
                    frame="ICRS",source_url="https://archive.eso.org/scienceportal/")
              for x in reader if has_released(x.get("obs_release_date")) and x.get("obs_publisher_did")]
        return _rows(src,rows[:limit],warnings=["Search results require a past public release date. This is not a proprietary download adapter."])
    except UpstreamError as e:return upstream_result(e,src)

def get_archive_access(source:Literal["usgs_earthexplorer","isro_bhoonidhi","jaxa_gportal","esasky"],
                        operation:Literal["search","download"]="search")->dict[str,Any]:
    """Describe provider access explicitly when an authorized data path is not yet configured."""
    from auth_rules import provider_access
    if source=="esasky":
        return result("source_verification_pending",source=source,operation=operation,
                      source_url="https://www.cosmos.esa.int/web/esdc/esasky-programmatic-access",
                      portal_url="https://sky.esa.int/",
                      scoped_sample_tool="get_esasky_cheops_sample",
                      suggested_alternatives=[
                          {
                              "source":"mast","wavelength":"optical",
                              "tool":"get_calibrated_sky_image",
                              "example_arguments":{"ra_deg":10.68470833,"dec_deg":41.26875,"band":"ps1_r"},
                              "coverage":"Public Pan-STARRS1 survey cutout; not DSS2 or an ESA observation.",
                          },
                          {
                              "source":"irsa","wavelength":"near-infrared",
                              "tool":"get_calibrated_sky_image",
                              "example_arguments":{"ra_deg":10.68470833,"dec_deg":41.26875,"band":"2mass_ks"},
                              "coverage":"Public 2MASS All-Sky Atlas imagery; not Herschel far-infrared data.",
                          },
                      ],
                      warnings=["General ESASky observation search is unverified; one CHEOPS sample is available as a separate tool. "
                                "The alternatives are separate archives, not automatic substitutes."])
    d=provider_access(source,operation)
    if source=="isro_bhoonidhi":
        d["portal_url"]="https://bhoonidhi.nrsc.gov.in/bhoonidhi/home.html"
        d["terms_url"]="https://bhoonidhi.nrsc.gov.in/bhoonidhi/htmls/TnC.html"
        d["warnings"]=["A Bhoonidhi account is separate from product approval and reuse permission. Use the provider portal; do not paste credentials here."]
    state=d.pop("status")
    if state=="no_user_credential_required" and d.get("adapter_state")!="implemented_public":state="source_verification_pending"
    return result(state,**d)

def search_sdss_spectra(specobjid:str="",limit:int=3,release:Literal["dr17","dr20"]="dr20")->dict[str,Any]:
    """Read DR20 spectra metadata or the exact DR17 SpecObjAll release row. This does not itself download the FITS."""
    if release not in ("dr17","dr20") or release=="dr17" and not specobjid:
        raise ValueError("Use DR20 for discovery or pass an exact spectrum ID for DR17.")
    _index(limit)
    if specobjid and not re.fullmatch("[0-9]{1,20}",specobjid):raise ValueError("Use SDSS's numeric spectrum ID")
    src="sdss"
    q=f"select top {limit} "+("specobjid,plate,mjd,fiberid,run2d from SpecObjAll" if release=="dr17" else "specobjid from SpecObj")
    if specobjid:q+=f" where specobjid={int(specobjid)}"
    try:
        body=http_json(f"https://skyserver.sdss.org/{release}/SkyServerWS/SearchTools/SqlSearch",
                       params={"cmd":q,"format":"json"},cap=600_000)
        tables=body if isinstance(body,list) else []
        values=tables[0].get("Rows",[]) if tables else []
        rows=[]
        for x in values[:limit]:
            rid=str(x.get("specobjid") or "")
            if not re.fullmatch("[0-9]{1,20}",rid) or specobjid and int(rid)!=int(specobjid):continue
            profile={}
            if release=="dr17":
                plate,mjd,fiber=(x.get(k) for k in ("plate","mjd","fiberid"))
                if (str(x.get("run2d")).strip()=="26" and all(type(k) is int for k in (plate,mjd,fiber)) and
                        1<=plate<=9999 and 50000<=mjd<=60000 and 1<=fiber<=640):
                    profile={"legacy_dr17_coadd_args":{"plate":plate,"mjd":mjd,"fiber":fiber}}
            row_id=rid if release=="dr20" else f"DR17/{rid}"
            rows.append(_save(src,row_id,dataset_id=f"SDSS {release.upper()} "+("SpecObjAll" if release=="dr17" else "SpecObj"),
                        source_url=f"https://skyserver.sdss.org/{release}/en/tools/explore/Summary.aspx?sid="+rid,
                        title="SDSS spectrum "+rid,specobjid=rid,**profile))
        return _rows(src,rows,warnings=["Catalogue record only. Science spectrum files are not retrieved by this operation."])
    except UpstreamError as e:return upstream_result(e,src)

def register(mcp):
    for f in (search_nasa_datasets,search_noaa_climate,get_gibs_tile,get_sdo_observation,
              get_space_plasma_timeseries,search_vizier,get_eumetsat_collection,get_nasa_image,
              get_moon_trek_tile,get_cmb_map_reference,search_eso_public_observations,get_eso_harps_spectrum,get_archive_access,get_esasky_cheops_sample,search_sdss_spectra,get_sdss_dr17_optical_spectrum,get_hirise_ard_sample):
        mcp.tool(structured_output=True)(f)
