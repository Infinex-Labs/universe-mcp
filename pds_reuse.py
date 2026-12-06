"""Small MIT-licensed helper adapted from NASA-PDS/pds-mcp-server.
Upstream revision 403ed240eeca6216224a9ae00a6ab7b95d2888be.
See third_party/NASA-PDS-MIT.txt. Changes: typed validation, no raw URL
concatenation, fixed filters and header, bounded output and normalized records.
"""
import re
from typing import Any
from core import http_json, result, remember, UpstreamError, upstream_result

BASE="https://pds.mcp.nasa.gov/api/search/1/products"
_FIELDS=("title","lid","lidvid","ref_lid_instrument","ref_lid_target","ref_lid_instrument_host","ref_lid_investigation")
_URN=re.compile(r"urn:nasa:pds:context:(instrument|target|instrument_host|investigation):[a-z0-9._-]+(?:::[0-9.]+)?\Z",re.I)

def clean_urn(urn: str) -> str:
    """Remove the version suffix from a PDS logical identifier (upstream utility)."""
    if not urn:
        return urn
    return urn.split('::')[0]

def _field(query, tag, value):
    m=_URN.fullmatch(value)
    if not m or m.group(1).lower()!=tag:
        raise ValueError(f"Expected a valid PDS context URN for {tag}")
    return query+[f'(ref_lid_{tag} eq "{clean_urn(value)}")']

def search_pds_collections(target:str="urn:nasa:pds:context:target:planet.mars",instrument:str="",
                           instrument_host:str="",investigation:str="",limit:int=5)->dict[str,Any]:
    """Search NASA PDS registry data collections with bounded, typed context URNs."""
    if not 1<=limit<=20 or not any((target,instrument,instrument_host,investigation)):
        raise ValueError("Select a PDS context and 1–20 records")
    clauses=['(product_class eq "Product_Collection")']
    for tag,val in (("target",target),("instrument",instrument),("instrument_host",instrument_host),("investigation",investigation)):
        if val:clauses=_field(clauses,tag,val)
    q="'("+" and ".join(clauses)+")'"
    try:
        data=http_json(BASE,params={"q":q,"fields":",".join(_FIELDS),"limit":limit},headers={"Accept":"application/kvp+json"})
        records=[]
        for item in data.get("data",[])[:limit]:
            lid=item.get("lidvid") or item.get("lid")
            if isinstance(lid,list):lid=lid[0] if lid else None
            if not isinstance(lid,str) or not lid.startswith("urn:nasa:pds:"):continue
            row={k:item.get(k) for k in _FIELDS}
            row.update(product_id=lid,source="nasa_pds",source_url="https://pds.nasa.gov/datasearch/pds4-search/")
            row["record_id"]=remember("nasa_pds",lid,row)
            records.append(row)
        return result("success" if records else "empty",source="nasa_pds",results=records)
    except UpstreamError as e:
        return upstream_result(e,"nasa_pds")

def register(mcp):
    mcp.tool(structured_output=True)(search_pds_collections)
