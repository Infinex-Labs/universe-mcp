"""Bounded, local noncommercial Gaia DR3 catalogue data and explicit provenance."""
import csv
import io
import math
import re

from defusedxml.ElementTree import fromstring
from core import result
from request_scope import in_hosted_partition

TAP="https://gea.esac.esa.int/tap-server/tap/sync"
VIZIER="https://vizier.cfa.harvard.edu/viz-bin/votable"
VIZIER_TABLE="I/355/gaiadr3"
VIZIER_GUIDE="https://vizier.cds.unistra.fr/local/viz-bin/VizieR-3?-source=I%2F355%2Fgaiadr3"
ESA_GUIDE="https://gea.esac.esa.int/archive/"
MODEL="https://gea.esac.esa.int/archive/documentation/GDR3/Gaia_archive/chap_datamodel/sec_dm_main_source_catalogue/ssec_dm_gaia_source.html"
TERMS="https://www.cosmos.esa.int/web/esdc/terms-and-conditions"
CREDIT_DOC="https://gea.esac.esa.int/archive/documentation/GDR3/Miscellaneous/sec_credit_and_citation_instructions/"
LICENCE="https://creativecommons.org/licenses/by-nc/3.0/igo/"
ESA_COLS=("source_id","ra","dec","ref_epoch","parallax","parallax_error","phot_g_mean_mag","ruwe")
CDS_COLS=("Source","RA_ICRS","DE_ICRS","Plx","e_Plx","Gmag","RUWE")
ASTROMETRY_NOTE="Raw catalogue astrometry. Parallax can be negative or unavailable; the measured value is not a distance. No parallax zero-point correction or position propagation was applied."


def provenance():
    return {"rights_reference":TERMS,"license":"CC BY-NC 3.0 IGO","license_url":LICENCE,
            "attribution":"ESA/Gaia/DPAC","credit_instructions":CREDIT_DOC,
            "science_data_model":MODEL,
            "paper_dois":["10.1051/0004-6361/201629272","10.1051/0004-6361/202243940"],
            "scope":"Gaia Data Release 3 Main Source Catalogue; local noncommercial research or education only."}


def gate(source, use):
    """Anonymous access is not authorization to make the data available in a hosted product."""
    if in_hosted_partition() or use!="noncommercial_research":
        return result("rights_restricted",source=source,results=[],
                      source_url=VIZIER_GUIDE if source=="vizier" else ESA_GUIDE,**provenance(),
                      warnings=["Hosted access is link-only. Local catalogue rows require an explicit noncommercial research or educational use. ESA requires prior authorization for commercial use."])
    return None


def _num(value, minimum, maximum):
    if value is None or value=="":
        return None
    if not isinstance(value,str) or len(value)>40 or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?",value):
        raise ValueError("Invalid Gaia DR3 numeric field")
    f=float(value)
    if not math.isfinite(f) or not minimum<=f<=maximum:
        raise ValueError("Gaia field outside its numeric domain")
    return f


def _distance(ra,dec,ra0,dec0):
    a,b,c,d=map(math.radians,(ra,dec,ra0,dec0))
    h=math.sin((b-d)/2)**2 + math.cos(b)*math.cos(d)*math.sin((a-c)/2)**2
    return math.degrees(2*math.asin(math.sqrt(min(1,max(h,0)))))


def valid_id(ident):
    return isinstance(ident,str) and re.fullmatch(r"[1-9][0-9]{0,18}",ident,re.ASCII) is not None and int(ident)<=2**63-1


def _science(raw, mode, ra0, dec0, radius):
    if mode=="esa":
        ident,ra,dec,epoch,plx,err,g,ruwe=(raw[x] for x in ESA_COLS)
        epoch=_num(epoch,2016,2016)
        if epoch is None:
            raise ValueError("Missing Gaia DR3 epoch")
    elif mode=="vizier":
        ident,ra,dec,plx,err,g,ruwe=(raw[x] for x in CDS_COLS)
        epoch=2016.0   # fixed catalogue reference epoch, documented by CDS and ESA
    else:
        raise ValueError("Unknown Gaia route")
    if not valid_id(ident):
        raise ValueError("Invalid Gaia source identifier")
    ra,dec=_num(ra,0,360),_num(dec,-90,90)
    if ra is None or dec is None or ra==360:
        raise ValueError("Invalid Gaia catalogue position")
    angular=_distance(ra,dec,ra0,dec0) if ra0 is not None else None
    if angular is not None and angular>radius+1e-7:
        raise ValueError("Gaia catalogue row is outside the requested cone")
    return {"source_id":ident,"epoch_julian_year":epoch,"epoch_time_scale":"TCB","ra_deg":ra,"dec_deg":dec,
            "angular_distance_deg":angular,"parallax_mas":_num(plx,-1e6,1e6),
            "parallax_error_mas":_num(err,0,1e6),"g_mean_mag":_num(g,-30,50),
            "ruwe":_num(ruwe,0,1e6),"native":raw}


def _validated(rows, mode, limit, ra, dec, radius):
    out=[]
    ids=set()
    for row in rows:
        if len(out)>=limit:
            raise ValueError("Gaia result exceeded its advertised row cap")
        record=_science(row,mode,ra,dec,radius)
        if record["source_id"] in ids:
            raise ValueError("Duplicate Gaia source identifier")
        ids.add(record["source_id"])
        out.append(record)
    return out


def parse_esa(raw, limit, ra=None, dec=None, radius=None):
    reader=csv.reader(io.StringIO(raw.decode("utf-8-sig")),strict=True)
    if tuple(next(reader,[]))!=ESA_COLS:
        raise ValueError("Unexpected ESA Gaia DR3 CSV columns")
    def rows():
        for row in reader:
            if len(row)!=len(ESA_COLS):
                raise ValueError("Malformed ESA Gaia DR3 CSV row")
            yield dict(zip(ESA_COLS,row))
    return _validated(rows(),"esa",limit,ra,dec,radius)


def parse_vizier(raw, limit, ra, dec, radius):
    root=fromstring(raw)
    if any(i.get("name")=="QUERY_STATUS" and i.get("value")=="ERROR" for i in root.findall(".//{*}INFO")):
        raise ValueError("CDS rejected the Gaia DR3 query")
    tables=root.findall(".//{*}TABLE")
    if not tables:
        # CfA emits an explicit no-object notice in its RESOURCE for an empty cone.
        if any(i.get("name")=="Warning" and "No object found" in (i.get("value") or i.text or "")
               for i in root.findall(".//{*}INFO")):
            return []
        raise ValueError("Missing CDS Gaia DR3 table")
    if len(tables)!=1 or tables[0].get("name")!=VIZIER_TABLE:
        raise ValueError("Unexpected CDS catalogue")
    table=tables[0]
    fields=tuple(f.get("name") for f in table.findall("{*}FIELD"))
    if fields!=CDS_COLS:
        raise ValueError("Unexpected CDS Gaia DR3 fields")
    def rows():
        for tr in table.findall(".//{*}TABLEDATA/{*}TR"):
            cells=[td.text.strip() if td.text else None for td in tr.findall("{*}TD")]
            if len(cells)!=len(fields):
                raise ValueError("Malformed Gaia DR3 VOTable row")
            yield dict(zip(fields,cells))
    return _validated(rows(),"vizier",limit,ra,dec,radius)
