"""Additional source routes: papers, scientific catalogues, GW, particles and public metadata."""
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import ParseError
import heasarc_votable
import gaia_dr3
import iss_catalogue
import csv
import io
import re
from datetime import date,datetime
from typing import Any,Literal
from urllib.parse import quote
from defusedxml.ElementTree import fromstring
from core import http_json,http_bytes,result,remember,lookup,UpstreamError,upstream_result
from auth_rules import provider_access
from simbad_provenance import SIMBAD_GUIDANCE, provenance as simbad_provenance

_ARXIV="https://export.arxiv.org/api/query"
_ARXIV_ID = re.compile(r"(?:[0-9]{4}\.[0-9]{4,5}|[a-z][a-z.\-]{0,30}/[0-9]{7})(?:v[1-9][0-9]{0,3})?", re.ASCII)
_ARXIV_ENTRY_ID = re.compile(r"https?://arxiv\.org/abs/(.+)", re.ASCII)
_CROSSREF="https://api.crossref.org/works"
_GW="https://gwosc.org/api/v2"
_ICE="https://dataverse.harvard.edu/api/datasets/:persistentId/"
_ICE_RELEASE = {
    "dr2": ("10.7910/DVN/MMIIZA", 13597946, 2008, 2022),
    "point_source_2008_2018": ("10.7910/DVN/VKL316", 10218360, 2008, 2018),
}
# The digests are snapshots from tests/live_icecube_originals.py, not a
# claim that the read-only metadata tool downloaded or hashed the event file.
_ICE_ORIGINALS = {
    (13597946, "3.1", 4834042): "41524be76468a445266c295494d2fcc48319b0c7d75cf3ef959d49f25e716cf0",
    (10218360, "2.0", 3763900): "23d633925cb22cccb9530376b1de51ccd3fa2696fc49c1955bc8a9dafef035a0",
}
_OSDR_CRS8="https://osdr.nasa.gov/geode-py/ws/api/mission/SpaceX-8"
_CRS8_NASA="https://www.nasa.gov/commercial-resupply-media-resources-2/"
_TAP={
 "gaia_dr3":{"source":"gaia","endpoint":"https://gea.esac.esa.int/tap-server/tap/sync",
              "table":"gaiadr3.gaia_source","cols":",".join(gaia_dr3.ESA_COLS),"ra":"ra","dec":"dec"},
 "2mass":{"source":"irsa","endpoint":"https://irsa.ipac.caltech.edu/TAP/sync",
          "table":"fp_psc","cols":"designation,ra,dec,j_m,h_m,k_m","ra":"ra","dec":"dec"},
 "heasarc_chandra":{"source":"heasarc","endpoint":"https://heasarc.gsfc.nasa.gov/xamin/vo/tap/sync",
                   "table":"chanmaster","cols":"obsid,name,ra,dec","ra":"ra","dec":"dec"},
 "heasarc_xmm":{"source":"heasarc","endpoint":"https://heasarc.gsfc.nasa.gov/xamin/vo/tap/sync",
                "table":"xmmmaster","cols":"obsid,name,ra,dec","ra":"ra","dec":"dec"},
 "simbad":{"source":"simbad","endpoint":"https://simbad.idia.ac.za/simbad/sim-tap/sync",
           "table":"basic","cols":"main_id,ra,dec,otype,coo_bibcode","ra":"ra","dec":"dec"}
}

def _record(source,rid,**x):
    r={"source":source,"product_id":str(rid),**x}
    r["record_id"]=remember(source,str(rid),r)
    return r

def _rows(source, rows, **kw):
    return result("success" if rows else "empty",source=source,results=rows,**kw)

def _bounded(limit,offset=0):
    if not 1<=limit<=20 or not 0<=offset<=500: raise ValueError("Use limit 1–20 and offset 0–500")

def _term(text):
    if not 2<=len(text.strip())<=120 or any(ord(c)<32 for c in text):
        raise ValueError("Provide a topic of 2–120 printable characters")
    return text.strip()

def search_research_papers(query:str="",provider:Literal["arxiv","crossref","ads"]="arxiv",
                            limit:int=5,offset:int=0,doi:str="",arxiv_id:str="")->dict[str,Any]:
    """Search public publication metadata or resolve an exact, versioned arXiv ID. ADS is link-only."""
    _bounded(limit,offset)
    if arxiv_id and (provider!="arxiv" or query or doi or offset or not _ARXIV_ID.fullmatch(arxiv_id)):
        raise ValueError("Use a valid arXiv ID by itself with provider arxiv and offset zero.")
    if provider=="ads":
        return result("rights_restricted",source="nasa_ads",access=provider_access("nasa_ads","search"),
                      official_search_url="https://ui.adsabs.harvard.edu/",results=[])
    try:
        if provider=="crossref":
            if doi:
                if not re.fullmatch(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]{1,140}",doi):
                    raise ValueError("Invalid DOI")
                message=http_json(_CROSSREF+"/"+quote(doi,safe="/"))["message"]
                items=[message]
            else:
                message=http_json(_CROSSREF,params={"query.bibliographic":_term(query),"rows":limit,"offset":offset,
                        "select":"DOI,title,author,published,URL,relation,type,link"})["message"]
                items=message["items"]
            rows=[]
            for item in items[:limit]:
                identifier=item.get("DOI")
                if not identifier:continue
                names=[" ".join(filter(None,(p.get("given"),p.get("family")))) for p in item.get("author",[])[:20]]
                pub=item.get("published",{}).get("date-parts",[])
                relation={k:[{"id":d.get("id"),"id_type":d.get("id-type")} for d in v if isinstance(d,dict)]
                          for k,v in item.get("relation",{}).items() if isinstance(v,list)}
                rows.append(_record("crossref",identifier,title=(item.get("title") or [""])[0],
                      authors=names,published_at=pub[0] if pub else None,doi=identifier,
                      source_url="https://doi.org/"+quote(identifier,safe="/"),relation=relation,
                      publication_type=item.get("type"),citation={"doi":identifier}))
            return _rows("crossref",rows,next_offset=offset+limit if not doi and len(rows)==limit else None)
        if arxiv_id:
            params={"id_list":arxiv_id,"start":0,"max_results":1}
        else:
            q=" AND ".join("all:"+word for word in re.findall(r"[A-Za-z0-9-]{2,35}",_term(query))[:10])
            if not q: raise ValueError("Use searchable alphanumeric keywords")
            params={"search_query":q,"start":offset,"max_results":limit,"sortBy":"relevance"}
        raw=http_bytes(_ARXIV,params=params,headers={"Accept":"application/atom+xml"},cap=800000)
        root=fromstring(raw,forbid_dtd=True,forbid_entities=True,forbid_external=True)
        ns={"a":"http://www.w3.org/2005/Atom","arxiv":"http://arxiv.org/schemas/atom"}
        if root.tag != "{http://www.w3.org/2005/Atom}feed":
            return result("unexpected_response",source="arxiv",results=[])
        entries=root.findall("a:entry",ns)
        if arxiv_id and len(entries)>1:
            return result("unexpected_response",source="arxiv",results=[])
        rows=[]
        for item in entries[:limit]:
            identifier=item.findtext("a:id",default="",namespaces=ns)
            match=_ARXIV_ENTRY_ID.fullmatch(identifier)
            short=match[1] if match else ""
            if not _ARXIV_ID.fullmatch(short):
                return result("unexpected_response",source="arxiv",results=[])
            version_base=re.sub(r"v[1-9][0-9]{0,3}$","",short)
            if arxiv_id and (short==version_base or arxiv_id not in (short,version_base)):
                return result("unexpected_response",source="arxiv",results=[])
            archive_doi=item.findtext("arxiv:doi",namespaces=ns)
            rows.append(_record("arxiv",short,title=" ".join((item.findtext("a:title",default="",namespaces=ns)).split()),
                 authors=[a.findtext("a:name",namespaces=ns) for a in item.findall("a:author",ns)[:20]],
                 published_at=item.findtext("a:published",namespaces=ns),doi=archive_doi,
                 source_url="https://arxiv.org/abs/"+quote(short,safe="/"),publication_type="preprint",
                 citation={"arxiv_id":short,"doi":archive_doi}, rights="check_version_landing_page"))
        return _rows("arxiv",rows,next_offset=offset+limit if not arxiv_id and len(rows)==limit else None,
                     warnings=["arXiv metadata does not license the PDF. Check the exact version landing page.",
                               "The DOI is as reported by arXiv. Cross-check against the work before citing."])
    except UpstreamError as e:
        return upstream_result(e,provider)
    except (ParseError,DefusedXmlException):
        return result("unexpected_response",source=provider,results=[])
    except (KeyError,ValueError,TypeError) as e:
        if isinstance(e,ValueError):raise
        return result("unexpected_response",source=provider,results=[])


_DOI = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]{1,140}", re.ASCII)
_DATACITE = "https://api.datacite.org/dois"
_DATA_RELATIONS = {
    "IsSupplementTo": "supplement_to_paper",
    "IsSupplementedBy": "supplemented_by_paper",
    "IsReferencedBy": "referenced_by_paper",
    "IsCitedBy": "cited_by_paper",
    "References": "references_paper",
    "Cites": "cites_paper",
    "IsDescribedBy": "described_by_paper",
    "IsSourceOf": "source_of_paper",
    "IsDerivedFrom": "derived_from_paper",
    "IsDocumentedBy": "documented_by_paper",
}


def find_paper_datasets(paper_doi: str, limit: int = 5, page: int = 1) -> dict[str, Any]:
    """Find DataCite datasets with an exact, depositor-declared relationship to a paper DOI.

    Each returned relation points from the dataset to the paper. A citation is not proof
    that a dataset was used in the paper. No files are fetched and reuse is not inferred.
    """
    if not 1 <= limit <= 10 or not 1 <= page <= 10:
        raise ValueError("Use 1–10 results and a page between 1 and 10")
    if not isinstance(paper_doi, str) or not _DOI.fullmatch(paper_doi):
        raise ValueError("Supply a bare paper DOI, such as 10.1000/example")
    key = paper_doi.lower()
    src = "datacite"
    try:
        body = http_json(_DATACITE, params={
            "query": f'relatedIdentifiers.relatedIdentifier:"{key}" AND types.resourceTypeGeneral:Dataset',
            "page[size]": limit,
            "page[number]": page,
        }, cap=1_500_000)
    except UpstreamError as exc:
        return upstream_result(exc, src)
    if not isinstance(body, dict) or not isinstance(body.get("data"), list):
        return result("unexpected_response", source=src, results=[])
    rows = []
    seen = set()
    for item in body["data"][:limit]:
        if not isinstance(item, dict) or not isinstance(item.get("attributes"), dict):
            continue
        attrs = item["attributes"]
        doi = item.get("id")
        types = attrs.get("types")
        if (not isinstance(doi, str) or not _DOI.fullmatch(doi)
                or doi.lower() == key or doi.lower() in seen
                or not isinstance(types, dict) or types.get("resourceTypeGeneral") != "Dataset"):
            continue
        relations = attrs.get("relatedIdentifiers")
        if not isinstance(relations, list):
            continue
        matches = sorted({
            rel["relationType"] for rel in relations if isinstance(rel, dict)
            and rel.get("relatedIdentifierType") == "DOI"
            and isinstance(rel.get("relatedIdentifier"), str)
            and rel["relatedIdentifier"].lower() == key
            and isinstance(rel.get("relationType"), str) and rel["relationType"] in _DATA_RELATIONS
        })
        if not matches:
            continue
        titles = attrs.get("titles")
        title = next((x["title"][:500] for x in titles if isinstance(x, dict)
                      and isinstance(x.get("title"), str)), None) if isinstance(titles, list) else None
        seen.add(doi.lower())
        rows.append(_record(src, doi.lower(), doi=doi, title=title, publication_year=attrs.get("publicationYear"),
                            source_url="https://doi.org/" + quote(doi, safe="/"),
                            metadata_evidence="https://api.datacite.org/dois/" + quote(doi, safe="/"),
                            paper_doi=key, relation_direction="dataset_to_paper",
                            relations=[{"deposited_type": rel, "meaning": _DATA_RELATIONS[rel]} for rel in matches],
                            product_kind="dataset_metadata", asset_access="not_verified"))
    meta = body.get("meta")
    pages = meta.get("totalPages") if isinstance(meta, dict) else None
    return _rows(src, rows, paper_doi=key, page=page,
                 next_page=page+1 if type(pages) is int and page < min(pages, 10) else None,
                 warnings=["Exact depositor-declared DOI links only; coverage is incomplete.",
                           "A reference alone does not prove that the paper used these data.",
                           "Check the repository’s file access and reuse terms independently."])


def query_scientific_catalogue(catalogue:Literal["gaia_dr3","2mass","heasarc_chandra","heasarc_xmm","simbad"],
                               ra_deg:float,dec_deg:float,radius_deg:float=.02,limit:int=5,
                               gaia_use:Literal["link_only","noncommercial_research"]="link_only")->dict[str,Any]:
    """Perform a read-only cone search using vetted ADQL templates. Gaia data are link-only unless local noncommercial research or educational use has been explicitly specified."""
    _bounded(limit)
    if not 0<=ra_deg<360 or not -90<=dec_deg<=90 or not .0001<=radius_deg<=.5:
        raise ValueError("Use ICRS degrees and cone radius at most 0.5°")
    if catalogue=="gaia_dr3":
        block=gaia_dr3.gate("gaia",gaia_use)
        if block:
            return block
    backend=_TAP[catalogue]
    sql=(f'SELECT TOP {limit} {backend["cols"]} FROM {backend["table"]} WHERE 1=CONTAINS'
         f"(POINT('ICRS',{backend['ra']},{backend['dec']}),CIRCLE('ICRS',{ra_deg:.7f},{dec_deg:.7f},{radius_deg:.7f}))")
    source=backend["source"]
    try:
        vo = catalogue in ("heasarc_chandra","heasarc_xmm")
        fmt = "votable" if vo else "csv"
        raw=http_bytes(backend["endpoint"],params={"REQUEST":"doQuery","LANG":"ADQL","FORMAT":fmt,"QUERY":sql},
                        headers={"Accept":"application/x-votable+xml" if vo else "text/csv"},
                        cap=48_000 if vo or catalogue=="gaia_dr3" else 800_000)
        if catalogue=="gaia_dr3":
            native=gaia_dr3.parse_esa(raw,limit,ra_deg,dec_deg,radius_deg)
            return _rows(source,[_record(source,x["source_id"],dataset_id=catalogue,frame="ICRS",
                          source_url=gaia_dr3.ESA_GUIDE,provider_route="public_tap",**gaia_dr3.provenance(),**x)
                          for x in native],adql=sql,frame="ICRS",warnings=[gaia_dr3.ASTROMETRY_NOTE])
        key=backend["cols"].split(",")[0]
        if vo:
            native = heasarc_votable.observations(raw,limit,catalogue)
        else:
            reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
            if key not in (reader.fieldnames or []):
                return result("unexpected_response",source=source,results=[])
            native = list(reader)[:limit]
        rows=[_record(source,f"{catalogue}/{row[key]}" if vo else row[key],dataset_id=catalogue,frame="ICRS",native=row,
              source_url=backend["endpoint"].removesuffix("/sync"),
              **({"attribution": simbad_provenance(row.get("coo_bibcode"))} if catalogue == "simbad" else {}))
              for row in native if row.get(key)]
        annotations = {"warnings": list(SIMBAD_GUIDANCE)} if catalogue == "simbad" else {}
        return _rows(source,rows,adql=sql,frame="ICRS",**annotations)
    except UpstreamError as e:
        return upstream_result(e,source)
    except (ValueError, ParseError, DefusedXmlException, csv.Error):
        return result("unexpected_response",source=source,results=[])

def get_gaia_dr3_source(source_id:str,
                        gaia_use:Literal["link_only","noncommercial_research"]="link_only")->dict[str,Any]:
    """Read one exact Gaia DR3 source ID for local noncommercial research or education. This is not a DR2/EDR3/DR4 crossmatch."""
    if not gaia_dr3.valid_id(source_id):
        raise ValueError("Supply a Gaia DR3 source ID as a digit string, not a name or URL.")
    source="gaia"
    block=gaia_dr3.gate(source,gaia_use)
    if block:
        return block
    sql=f"SELECT {','.join(gaia_dr3.ESA_COLS)} FROM gaiadr3.gaia_source WHERE source_id={source_id}"
    try:
        raw=http_bytes(gaia_dr3.TAP,params={"REQUEST":"doQuery","LANG":"ADQL","FORMAT":"csv","QUERY":sql},
                       headers={"Accept":"text/csv"},cap=48_000,timeout=21)
        items=gaia_dr3.parse_esa(raw,1)
        if items and items[0]["source_id"]!=source_id:
            return result("unexpected_response",source=source,results=[])
        rows=[_record(source,r["source_id"],dataset_id="gaia_dr3",frame="ICRS",
                      source_url=gaia_dr3.ESA_GUIDE,provider_route="public_tap",**gaia_dr3.provenance(),**r)
              for r in items]
        return _rows(source,rows,frame="ICRS",warnings=[gaia_dr3.ASTROMETRY_NOTE,
                     "The source ID is release-specific and should not be used as an epoch crossmatch."])
    except UpstreamError as e:return upstream_result(e,source)
    except (ValueError,csv.Error):return result("unexpected_response",source=source,results=[])


def search_gravitational_waves(event:str="GW150914",catalogue:Literal["GWTC-1-confident","GWTC-3-confident"]="GWTC-3-confident",
                                detector:Literal["any","H1","L1","V1","K1"]="any",
                                limit:int=5)->dict[str,Any]:
    """Get a GWOSC event or catalogue sample. An event and a detector strain file are distinct."""
    _bounded(limit)
    source="gwosc"
    try:
        if event:
            if not re.fullmatch(r"GW[0-9]{6}(_[0-9]{6})?",event):raise ValueError("Use a GWOSC event name")
            item=http_json(_GW+"/events/"+event)
            if item.get("name")!=event:return result("unexpected_response",source=source,results=[])
            rows=[_record(source,event,source_url="https://gwosc.org/events/"+event+"/",title=event,
                           time_scale="GPS",native=item)]
        else:
            data=http_json(_GW+"/catalogs/"+catalogue+"/events",params={"page_size":limit})
            entries=data.get("results",[])
            rows=[_record(source,x["name"],source_url="https://gwosc.org/events/"+x["name"]+"/",title=x["name"],
                         dataset_id=catalogue,native=x) for x in entries[:limit] if isinstance(x,dict) and "name" in x]
        if detector!="any":
            for x in rows:
                x["requested_detector"]=detector
                x["detector_verified"]=False
        return _rows(source,rows,warnings=["Event metadata only; detector and quality flags must be verified on the strain product."])
    except UpstreamError as e:return upstream_result(e,source)

def search_particle_observations(provider:Literal["icecube","pierre_auger"]="icecube",
                                 release:Literal["dr2","point_source_2008_2018"]="dr2")->dict[str,Any]:
    """Find distinct public particle data releases. IceCube returns exact release/file metadata only."""
    if provider=="pierre_auger":
        p="https://opendata.auger.org/data.php"
        return _rows(provider,[_record(provider,"public-data-release",source_url=p,
                 title="Pierre Auger Observatory cosmic-ray public release",access="public_release_link")],
                 warnings=["For the Phase-I high-energy reconstruction tables, use get_auger_phase1_showers. This release link does not load raw traces."])
    try:
        if provider != "icecube" or release not in _ICE_RELEASE:
            raise ValueError("Choose one documented IceCube release")
        doi, file_id, first_year, last_year = _ICE_RELEASE[release]
        data=http_json(_ICE,params={"persistentId":"doi:"+doi})["data"]
        last=data["latestVersion"]
        if last.get("datasetPersistentId") != "doi:"+doi or last.get("versionState") != "RELEASED":
            raise ValueError("Expected the exact released dataset identity")
        license_info=last.get("license") or {}
        if license_info.get("rightsIdentifier") != "CC0-1.0":
            return result("rights_restricted",source=provider,results=[],
                          warnings=["The named public CC0 data-release terms could not be confirmed."])
        fields=last.get("metadataBlocks",{}).get("citation",{}).get("fields",[])
        title=next((x["value"] for x in fields if x.get("typeName")=="title"),"IceCube public data")
        candidates=[f for f in last["files"] if f.get("directoryLabel")=="events"
                    and (f.get("dataFile") or {}).get("id")==file_id and f.get("restricted") is False]
        if len(candidates) != 1:
            raise ValueError("Expected one named released IC40 event file")
        native=candidates[0]["dataFile"]
        checksum=native.get("checksum") or {}
        if (native.get("filename")!="IC40_exp.tab" or native.get("originalFileName")!="IC40_exp.csv"
            or checksum.get("type")!="MD5" or not re.fullmatch(r"[0-9a-f]{32}",checksum.get("value") or "")
            or type(native.get("originalFileSize")) is not int or not 1 <= native["originalFileSize"] <= 10_000_000
            or type(last.get("versionNumber")) is not int or type(last.get("versionMinorNumber")) is not int):
            raise ValueError("Unexpected original event-file description")
        version = f'{last["versionNumber"]}.{last["versionMinorNumber"]}'
        size = native["originalFileSize"]
        event_file = {"directory":"events","season":"IC40","file_id":file_id,
                      "original_filename":"IC40_exp.csv","original_size":size,
                      "deposited_representation":"IC40_exp.tab","catalogue_checksum":checksum["value"],
                      "catalogue_checksum_type":"MD5","original_verified":False,
                      "landing_url":f"https://dataverse.harvard.edu/file.xhtml?fileId={file_id}"}
        reference = _ICE_ORIGINALS.get((file_id, version, size))
        if reference:
            event_file["verified_snapshot"] = {"sha256": reference, "bytes": size, "event_rows": 36900,
                                               "scope": "known original file, not a live download"}
        row=_record(provider,"doi:"+doi,source_url="https://doi.org/"+doi,title=title,
                    release_version=version,licence="CC0-1.0",coverage_years=[first_year,last_year],
                    access="public_release_metadata",event_file=event_file)
        return _rows(provider,[row],warnings=["Versioned release metadata, not an original file or live event feed.",
                         "The two releases overlap. Do not combine their event samples."])
    except UpstreamError as e:return upstream_result(e,provider)
    except (KeyError,TypeError,ValueError,AttributeError):
        return result("unexpected_response",source=provider,results=[])

def search_space_biology(mission:Literal["SpaceX-8"]="SpaceX-8")->dict[str,Any]:
    """Return only public historical CRS-8 cargo mission identity and dates, not studies."""
    source="nasa_osdr"
    if mission != "SpaceX-8":
        return result("out_of_scope",source=source,results=[])
    try:
        data=http_json(_OSDR_CRS8,cap=65536,cache=False)
        if not isinstance(data,dict) or data.get("identifier")!="SpaceX-8":
            raise ValueError
        start,end=(datetime.strptime(data.get(k),"%m/%d/%Y").date().isoformat()
                   for k in ("startDate","endDate"))
        if (start,end)!=("2016-04-08","2016-05-11"):
            raise ValueError
        row=_record(source,mission,source_url=_CRS8_NASA,
                    title="SpaceX CRS-8 cargo resupply mission",mission_start_date=start,
                    mission_end_date=end,attribution="NASA Open Science Data Repository",
                    access="public_transport_metadata_only")
        return _rows(source,[row],warnings=["Historical mission identity and transport dates only."])
    except UpstreamError as e:return upstream_result(e,source)
    except (TypeError,ValueError):return result("unexpected_response",source=source,results=[])

def search_orbital_objects(object_name:Literal["iss"]="iss")->dict[str,Any]:
    """Show the public ISS catalogue identity and observation epoch for education."""
    source="celestrak"
    if object_name != "iss":
        return result("out_of_scope", source=source, results=[])
    try:
        epoch, cached=iss_catalogue.catalogue_epoch()
        row=_record(source,"25544/"+epoch,source_url=iss_catalogue.DOC,
                    title="International Space Station",catalogue_id="25544",orbital_epoch=epoch,
                    attribution="CelesTrak",usage_policy=iss_catalogue.POLICY)
        return _rows(source,[row],cached=cached,warnings=[
            "Published catalogue epoch, not live position or tracking; refresh no more than every two hours per shared installation."])
    except UpstreamError as e:
        return result(e.status,source=source,upstream_status=e.http_status,results=[],
                      source_url=iss_catalogue.DOC,usage_policy=iss_catalogue.POLICY,
                      warnings=["No data substituted. Provider errors halt automated access pending review."])

def get_data_product(record_id:str)->dict[str,Any]:
    """Resolve a short-lived stable record handle and report upstream assets as provided."""
    record=lookup(record_id)
    if record and record.get("source") in {"gaia","vizier"}:
        use="noncommercial_research" if record.get("rights_reference")==gaia_dr3.TERMS else "link_only"
        block=gaia_dr3.gate(record["source"],use)
        if block:
            return block
    return result("success",record=record) if record else result("not_found",warnings=["Pass the record_id returned by a search tool."])

def register(mcp):
    for f in (search_research_papers,find_paper_datasets,query_scientific_catalogue,get_gaia_dr3_source,search_gravitational_waves,
              search_particle_observations,search_space_biology,search_orbital_objects,get_data_product):
        mcp.tool(structured_output=True)(f)
