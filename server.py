"""Universe MCP application. Local-only until secure hosting and release checks pass."""
import json
import hashlib
import re
import math
import os
from datetime import date
from typing import Any, Literal
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from verify import read_registry
from core import http_json, result, remember, UpstreamError, upstream_result
from auth_rules import Operation, provider_access
from firms import get_hotspots
from request_scope import local_credentials_enabled
from earth_tools import search_earth_observations
import earth_tools, astro_tools, space_tools, research_tools, analysis_tools, pds_reuse, archive_tools, noaa_cdo, jaxa_catalogue, insight_rad, eumetsat_products, optical_nir, planck_rimo, usgs_m2m, frb_release, icecube_catalogue, auger_catalogue, wmap_ilc, rosat_bsc, ned_redshifts

mcp = FastMCP("Universe MCP", stateless_http=True, json_response=True, max_request_body_size=3_145_728)
SOURCES = {r["id"]:r for r in read_registry()}
EXTRA_SOURCES = {"pierre_auger":{"domain":"astronomy","docs":auger_catalogue.CATALOGUE,"access":"public_subset",
                              "required_by_prd":False}}
EXOPLANETS="https://exoplanetarchive.ipac.caltech.edu/TAP/sync"
EVIDENCE=Path(__file__).with_name("source_audit.json")
COVERAGE=Path(__file__).with_name("operation_coverage.json")
AUDIT={r["id"]:r for r in json.loads(EVIDENCE.read_text(encoding="utf-8"))}

@mcp.tool(structured_output=True)
def discover_datasets(domain:str="",cursor:int=0,limit:int=10,keywords:str="")->dict[str,Any]:
    """Find registered sources by scientific domain or keyword; reports supported operations explicitly."""
    if not 1<=limit<=20 or not 0<=cursor<=200 or len(keywords)>80:
        raise ValueError("Use 1–20 rows, bounded cursor and short keywords")
    capability=json.loads(COVERAGE.read_text(encoding="utf-8"))
    rows=[]
    for source,r in {**SOURCES,**EXTRA_SOURCES}.items():
        ops=capability.get(source,{})
        if domain and r["domain"]!=domain:continue
        if keywords and keywords.casefold() not in " ".join((source,r["domain"],json.dumps(ops))).casefold():continue
        rows.append({"source":source,"domain":r["domain"],"docs":r["docs"],"required_by_prd":source in SOURCES,
                     "access_hint":r["access"],"capabilities":ops})
    batch=rows[cursor:cursor+limit]
    return result("success" if batch else "empty",results=batch,
        next_cursor=cursor+len(batch) if cursor+len(batch)<len(rows) else None)

@mcp.tool(structured_output=True)
def get_source_status(source:str)->dict[str,Any]:
    """Report distinction between a documented source, observed audit, and an integrated MCP operation."""
    row=SOURCES.get(source) or EXTRA_SOURCES.get(source)
    if not row:return result("empty",warnings=["Unknown source ID; use discover_datasets"])
    return result("success",source=source,required_by_prd=source in SOURCES,documentation=row["docs"],access_hint=row["access"],audit=AUDIT.get(source),
        integration=json.loads(COVERAGE.read_text(encoding="utf-8")).get(source,{}),
        warnings=["Dated snapshot; catalogue success alone is not proof of asset retrieval or reuse rights."])

@mcp.tool(structured_output=True)
def get_source_access(source:str,operation:Operation="search",route:str|None=None)->dict[str,Any]:
    """Report credential requirements without accepting secrets as input."""
    details=provider_access(source,operation,route)
    config_var=details.get("local_config_variable")
    if config_var:
        details["configuration_state"]=("configured_unverified" if os.environ.get(config_var,"").strip() else "missing") if local_credentials_enabled() else "disabled_in_staging"
    config_vars=details.get("local_config_variables")
    if config_vars:
        if not local_credentials_enabled(): state="disabled_in_staging"
        elif os.environ.get(details["local_enable_variable"])!="1": state="disabled_locally"
        elif not all(os.environ.get(v,"").strip() for v in config_vars): state="missing"
        else: state="configured_unverified"
        details["configuration_state"]=state
    return result(details.pop("status"),**details)

@mcp.tool(structured_output=True)
def search_active_fires(west:float,south:float,east:float,north:float,days:int=1,limit:int=20,
                        start:date|None=None)->dict[str,Any]:
    """Query a bounded NASA FIRMS hotspot sample or return instructions for a missing key."""
    response=get_hotspots(west,south,east,north,days,limit,start)
    return result(response.pop("status"),**response)

_EXO_DOC="https://exoplanetarchive.ipac.caltech.edu/docs/"
_EXO_ACK=_EXO_DOC+"acknowledge.html"
_EXO_TABLES={
    "pscomppars":("pl_name","hostname","sy_dist","sy_disterr1","sy_disterr2","pl_rade","pl_radeerr1","pl_radeerr2","pl_radelim","sy_dist_reflink","pl_rade_reflink"),
    "toi":("toi","tid","tfopwg_disp","st_dist","st_disterr1","st_disterr2","st_distlim","pl_rade","pl_radeerr1","pl_radeerr2","pl_radelim"),
}

def _exo_reference(markup):
    """Output only two explicit citation forms, never provider-supplied anchor markup."""
    if not isinstance(markup,str) or len(markup)>500:
        return None
    hit=re.search(r"\bhref=[\"']?https://ui[.]adsabs[.]harvard[.]edu/abs/([0-9][A-Za-z0-9.&]{18})/abstract(?:[\"' >])",markup)
    if hit:
        from urllib.parse import quote
        return {"kind":"bibliographic_reference","bibcode":hit[1],
                "source_url":"https://ui.adsabs.harvard.edu/abs/"+quote(hit[1],safe=".")+"/abstract"}
    if re.search(r"\bhref=[\"']?/docs/pscp_calc[.]html(?:[\"' >])",markup):
        return {"kind":"archive_calculated","source_url":_EXO_DOC+"pscp_calc.html"}
    return None

@mcp.tool(structured_output=True)
def search_exoplanets(max_distance_pc:float=20,order:Literal["distance","name"]="distance",limit:int=5,
                      population:Literal["confirmed","tess_candidates"]="confirmed")->dict[str,Any]:
    """Read a bounded NASA archive confirmed or TESS candidate catalogue sample, with per-field provenance where available."""
    if (type(limit) is not int or not 1<=limit<=20 or not math.isfinite(max_distance_pc) or not 0<max_distance_pc<=1000 or
            order not in ("distance","name") or population not in ("confirmed","tess_candidates")):
        raise ValueError("Use 1–20 rows and distance greater than 0 through 1000 pc")
    candidate=population=="tess_candidates"
    table,key,dist=("toi","toi","st_dist") if candidate else ("pscomppars","pl_name","sy_dist")
    ordering=f"{dist}, {key}" if order=="distance" else key
    fields=_EXO_TABLES[table]
    query=(f"select top {limit} {','.join(fields)} from {table} where {dist} > 0 and {dist} <= {max_distance_pc:.6f}"+
           (" and tfopwg_disp in ('PC','APC')" if candidate else "")+f" order by {ordering}")
    source="nasa_exoplanet_archive"
    try:
        body=http_json(EXOPLANETS,params={"query":query,"format":"json"},cap=100_000)
        if not isinstance(body,list) or len(body)>limit:
            raise ValueError("Incorrect catalogue result size")
        normalized, seen = [],set()
        for item in body:
            name=item[key]
            if (not isinstance(name,str) or not 1<=len(name)<=120 or name in seen or any(ord(c)<32 for c in name) or
                (candidate and (not re.fullmatch(r"[0-9]{1,6}[.][0-9]{2}",name) or item.get("tfopwg_disp") not in ("PC","APC")))):
                raise ValueError("Unexpected catalogue identity or disposition")
            distance=item[dist]
            if type(distance) not in (float,int) or not 0<distance<=max_distance_pc+0.0000005:
                raise ValueError("Invalid catalogue distance")
            native={k:item.get(k) for k in fields if not k.endswith("_reflink")}
            for field in (f"{dist}err1",f"{dist}err2","pl_rade","pl_radeerr1","pl_radeerr2"):
                v=native[field]
                if v is not None and (type(v) not in (int,float) or not math.isfinite(v) or abs(v)>1e9):
                    raise ValueError("Invalid native parameter or uncertainty")
            for field in (("pl_radelim","st_distlim") if candidate else ("pl_radelim",)):
                v=native[field]
                if v is not None and (type(v) is not int or v not in (-1,0,1)):
                    raise ValueError("Invalid native limit flag")
            if candidate and (type(native["tid"]) is not int or not 1<=native["tid"]<=10**12):
                raise ValueError("Invalid TESS Input Catalogue ID")
            if not candidate and native["hostname"] is not None and (not isinstance(native["hostname"],str) or
                    len(native["hostname"])>120 or any(ord(c)<32 for c in native["hostname"])):
                raise ValueError("Invalid host identifier")
            refs={} if candidate else {n:_exo_reference(item.get(n+"_reflink")) for n in (dist,"pl_rade")}
            seen.add(name)
            normalized.append((name,native,refs))
        rows=[]
        for name,native,refs in normalized:
            rev=hashlib.sha256(json.dumps([native,refs],sort_keys=True,allow_nan=False,separators=(",",":")).encode()).hexdigest()
            row={"source":source,"dataset_id":table,"product_id":name,
                 "source_url":_EXO_DOC+("API_TOI_columns.html" if candidate else "TAP/usingTAP.html"),
                 "acknowledgement_reference":_EXO_ACK,"parameter_references":refs,"record_revision_sha256":rev,
                 "planet_status":"candidate" if candidate else "confirmed","native":native}
            row["record_id"]=remember(source,f"{table}/{name}/{rev}",row)
            rows.append(row)
        return result("success" if rows else "empty",source=source,results=rows,query=query,
                     units={dist:"pc","pl_rade":"Earth radius"},acknowledgement_reference=_EXO_ACK,
                     warnings=["TESS TOI PC/APC dispositions are not confirmed planets and may change." if candidate else
                               "Composite catalogue parameters can come from different publications or archive calculations.",
                               "Use signed native uncertainties and the native limit flags. This bounded table result is not a completeness claim."])
    except UpstreamError as e:return upstream_result(e,source)
    except (KeyError,TypeError,ValueError,OverflowError,AttributeError):
        return result("unexpected_response",source=source,results=[])

for module in (earth_tools,astro_tools,space_tools,research_tools,analysis_tools,pds_reuse,archive_tools,noaa_cdo,jaxa_catalogue,insight_rad,eumetsat_products,optical_nir,planck_rimo,usgs_m2m,frb_release,icecube_catalogue,auger_catalogue,wmap_ilc,rosat_bsc,ned_redshifts):
    module.register(mcp)

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--transport",choices=("stdio","streamable-http"),default="stdio")
    mcp.run(transport=parser.parse_args().transport)
