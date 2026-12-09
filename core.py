"""Bounded scientific public upstream client and local record/provenance store."""
from __future__ import annotations
import hashlib
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import BoundedSemaphore, Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener
from uuid import uuid4
from verify import NoRedirect, read_registry
from request_scope import scoped_dir

ROOT=Path(__file__).resolve().parent
DATA_DIR=Path(os.environ.get("UNIVERSE_DATA_DIR",str(ROOT/".universe"))).resolve()
HOSTS=frozenset({urlsplit(r["url"]).hostname for r in read_registry() if r["url"]} | {
 "simbad.cds.unistra.fr","simbad.idia.ac.za","ned.ipac.caltech.edu","mast.stsci.edu","archive.stsci.edu",
 "almascience.nrao.edu","almascience.eso.org","alasky.cds.unistra.fr","alasky.u-strasbg.fr","seti.berkeley.edu","vizier.cfa.harvard.edu",
 "earth-search.aws.element84.com","stac.dataspace.copernicus.eu","planetarycomputer.microsoft.com",
 "cmr.earthdata.nasa.gov","gibs.earthdata.nasa.gov","api.daac.asf.alaska.edu","ssd-api.jpl.nasa.gov",
 "ssd.jpl.nasa.gov","stac.astrogeology.usgs.gov","astrogeo-ard.s3-us-west-2.amazonaws.com","pds.mcp.nasa.gov","pds.nasa.gov","pds-geosciences.wustl.edu",
 "ccmc.gsfc.nasa.gov","services.swpc.noaa.gov","ll.thespacedevs.com","ntrs.nasa.gov",
 "api.crossref.org","api.datacite.org","images-api.nasa.gov","images-assets.nasa.gov","api.helioviewer.org","data.nasa.gov","export.arxiv.org","gwosc.org","www.gw-openscience.org","dataverse.harvard.edu",
 "opendata.auger.org","osdr.nasa.gov","e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com",
 "e84-earth-search-sentinel-data.s3.amazonaws.com","s3.us-west-2.amazonaws.com","trek.nasa.gov",
 "lambda.gsfc.nasa.gov","archive.eso.org","dataportal.eso.org","cdaweb.gsfc.nasa.gov",
 "celestrak.org","gcn.nasa.gov","api.eumetsat.int","bhoonidhi-api.nrsc.gov.in","m2m.cr.usgs.gov","landsatlook.usgs.gov",
 "www.ncei.noaa.gov","data.sdss.org","api.nasa.gov","sky.esa.int","skies.esac.esa.int","gea.esac.esa.int","irsa.ipac.caltech.edu","ps1images.stsci.edu"
})
IDENTITY=os.environ.get("UNIVERSE_UPSTREAM_CONTACT","").strip()
UA="UniverseMCP/0.3"+(f" ({IDENTITY})" if IDENTITY and all(32 <= ord(c) < 127 for c in IDENTITY) else "")
_LIMIT=BoundedSemaphore(6)
_HOST_LOCKS={h:Lock() for h in HOSTS}
_LAST={}
_MIN_DELAY={"export.arxiv.org":3.1,"gwosc.org":0.5,"www.gw-openscience.org":0.5,"noaa_cdo":0.25}
_CACHE={}
_CACHE_LOCK=Lock()

class UpstreamError(Exception):
    def __init__(self,status="upstream_unavailable",http_status=None,source=None):
        self.status=status
        self.http_status=http_status
        self.source=source
        super().__init__(status)
    @property
    def code(self):
        return self.http_status

def result(status="success",**fields):
    return {"request_id":str(uuid4()),"status":status,
            "retrieved_at":datetime.now(timezone.utc).isoformat(),**fields}

def upstream_result(exc,source):
    return result(exc.status,source=source,upstream_status=exc.http_status,
                  results=[],warnings=["The named provider request did not complete. No other provider was substituted."])

def allowed(url):
    try:
        p=urlsplit(url)
        return p.scheme=="https" and p.hostname in HOSTS and not p.username and not p.password and p.port in (None,443) and not p.fragment
    except ValueError:
        return False

def _fetch(url,params=None,payload=None,form=None,headers=None,cap=2_000_000,*,cache=True,timeout=11):
    if not allowed(url) or not 1<=cap<=12_000_000 or not 1<=timeout<=22 or (payload is not None and form is not None):
        raise UpstreamError("invalid_upstream")
    lookup_url=url+("&" if urlsplit(url).query else "?")+urlencode(params,doseq=True) if params else url
    h={"User-Agent":UA,"Accept-Encoding":"identity"}
    if headers:
        h.update(headers)
    data=None
    if payload is not None:
        data=json.dumps(payload,allow_nan=False,separators=(",",":")).encode()
        h["Content-Type"]="application/json"
    if form is not None:
        data=urlencode(form,doseq=True).encode()
        h["Content-Type"]="application/x-www-form-urlencoded"
    if data is not None and len(data)>64000:
        raise UpstreamError("request_too_large")
    host=urlsplit(url).hostname
    pacing_key="noaa_cdo" if host=="www.ncei.noaa.gov" and urlsplit(url).path=="/cdo-web/api/v2/data" else host
    # Only cache anonymous requests, in a bounded process-local cache.
    cacheable=cache and (not headers or all(k.lower() in {"accept","range"} for k in headers))
    key=(lookup_url,data,tuple(sorted(h.items())),cap)
    if cacheable:
        with _CACHE_LOCK:
            prior=_CACHE.get(key)
            if prior and time.monotonic()-prior[0]< (7200 if host=="celestrak.org" else 240):
                return prior[1]
    req=Request(lookup_url,data=data,headers=h)
    if not _LIMIT.acquire(timeout=3):
        raise UpstreamError("server_busy")
    try:
        with _HOST_LOCKS[host]:
            delay=_MIN_DELAY.get(pacing_key,0)-(time.monotonic()-_LAST.get(pacing_key,0))
            if delay>0: time.sleep(delay)
            try:
                with build_opener(NoRedirect()).open(req,timeout=timeout) as response:
                    if host=="celestrak.org" and response.status!=200:
                        raise UpstreamError("unexpected_response",response.status)
                    data=response.read(cap+1)
                    if len(data)>cap:
                        raise UpstreamError("response_over_byte_cap",response.status)
            finally:
                _LAST[pacing_key]=time.monotonic()
    except HTTPError as e:
        with e:
            status={401:"credential_required",403:"access_denied",404:"not_found",429:"rate_limited"}.get(
                 e.code,"redirect_not_allowed" if 300<=e.code<400 else "upstream_unavailable")
        raise UpstreamError(status,e.code) from None
    except (OSError,URLError,TimeoutError):
        raise UpstreamError("upstream_unavailable") from None
    finally:
        _LIMIT.release()
    if cacheable and len(data)<=200_000:
        with _CACHE_LOCK:
            if len(_CACHE)>=128:
                _CACHE.pop(next(iter(_CACHE)))
            _CACHE[key]=(time.monotonic(),data)
    return data

def http_bytes(url,params=None,headers=None,cap=2_000_000,*,timeout=11):
    return _fetch(url,params=params,headers=headers,cap=cap,timeout=timeout)

def http_json(url,params=None,payload=None,form=None,headers=None,cap=2_000_000,*,cache=True):
    h={"Accept":"application/json"}
    h.update(headers or {})
    raw=_fetch(url,params,payload,form,h,cap,cache=cache)
    try:
        return json.loads(raw)
    except (UnicodeError,ValueError):
        raise UpstreamError("unexpected_response") from None

def _db():
    path=scoped_dir(DATA_DIR)
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    con=sqlite3.connect(path/"records.sqlite3",timeout=3)
    con.execute("CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, data TEXT NOT NULL, added INTEGER NOT NULL)")
    return con

def remember(source,native_id,record):
    if not re.fullmatch("[a-z][a-z0-9_]{0,63}",source) or not native_id:
        raise ValueError("Invalid provider or record ID")
    stable=f"{source}:"+hashlib.sha256(str(native_id).encode()).hexdigest()[:24]
    row={"source":source,"product_id":str(native_id),**record,"record_id":stable}
    raw=json.dumps(row,allow_nan=False,ensure_ascii=False)
    if len(raw.encode())>400_000:
        raise ValueError("Record too large")
    with _db() as con:
        con.execute("INSERT OR REPLACE INTO records VALUES (?,?,?)",(stable,raw,int(time.time())))
        con.execute("DELETE FROM records WHERE added < ?",(int(time.time())-86400*7,))
        con.execute("DELETE FROM records WHERE id IN (SELECT id FROM records ORDER BY added DESC LIMIT -1 OFFSET 4000)")
    return stable

def lookup(stable_id):
    if not isinstance(stable_id,str) or not re.fullmatch("[a-z][a-z0-9_]{0,63}:[a-f0-9]{24}",stable_id):
        return None
    with _db() as con:
        found=con.execute("SELECT data FROM records WHERE id=? AND added>=?",(stable_id,int(time.time())-86400*7)).fetchone()
    record=json.loads(found[0]) if found else None
    # Apply the GHCN distribution guard to older handles too, even if saved
    # before the public adapter began limiting results to domestic stations.
    if record and record.get("source")=="noaa_ncei":
        station=record.get("station")
        if not isinstance(station,str) or not re.fullmatch(r"US[A-Z0-9]{9}",station):
            return None
    if record and record.get("source")=="nasa_osdr":
        transport_keys={"source","product_id","record_id","source_url","title","mission_start_date",
                        "mission_end_date","attribution","access"}
        if (set(record)!=transport_keys or record.get("access")!="public_transport_metadata_only"
                or record.get("product_id")!="SpaceX-8"):
            return None
    return record

def public_byte_range(url,start,length,timeout=7):
    """Read exactly one anonymous, bounded byte range. Return bytes and object length."""
    if not allowed(url) or urlsplit(url).query or not 0<=start<=2_000_000_000 or not 1<=length<=524_288:
        raise UpstreamError("invalid_upstream")
    if not _LIMIT.acquire(timeout=2):raise UpstreamError("server_busy")
    try:
        request=Request(url,headers={"User-Agent":UA,"Range":f"bytes={start}-{start+length-1}","Accept-Encoding":"identity"})
        with build_opener(NoRedirect()).open(request,timeout=timeout) as resp:
            match=re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)",resp.headers.get("Content-Range",""))
            if resp.status!=206 or not match or resp.headers.get("Content-Encoding","identity")!="identity":
                raise UpstreamError("range_not_supported",resp.status)
            a,b,total=map(int,match.groups())
            if not 0<=a==start<=b<total or b>=start+length or not 1<=total<=2_000_000_000:
                raise UpstreamError("unexpected_response",resp.status)
            raw=resp.read(length+1)
            if len(raw)!=b-a+1:raise UpstreamError("unexpected_response",resp.status)
            return raw,total
    except HTTPError as e:
        with e: code=e.code
        raise UpstreamError("range_unavailable",code) from None
    except (OSError,URLError,TimeoutError):
        raise UpstreamError("range_unavailable") from None
    finally:_LIMIT.release()
