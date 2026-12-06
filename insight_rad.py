"""Bounded inspection of public InSight RAD PDS4 fixed-width records."""
import hashlib
import math
import re
from typing import Any
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from core import UpstreamError, http_bytes, lookup, public_byte_range, result, upstream_result

SOURCE = "nasa_pds"
BASE = "https://pds-geosciences.wustl.edu/insight/urn-nasa-pds-insight_rad/data_raw/"
ARCHIVE = "https://pds-geosciences.wustl.edu/missions/insight/hp3rad.htm"
ARCHIVE_DOI = "10.17189/1517568"
ARCHIVE_POLICY = "https://science.data.nasa.gov/about/license"
NS = "{http://pds.nasa.gov/pds4/pds/v1}"
LID = "urn:nasa:pds:insight_rad:data_raw:"
PRODUCT = re.compile(r"(hp3_rad_raw_[0-9]{5}_[0-9]{8}_[0-9]{6})::([0-9]{1,5}\.[0-9]{1,5})", re.ASCII)
FIELDS = ("Spacecraft clock time", "Sol", "Thermopile1A_TC")


def number(text, minimum, maximum):
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{1,10}", text.strip(), re.ASCII):
        raise ValueError("Invalid label number")
    out = int(text)
    if not minimum <= out <= maximum:
        raise ValueError("Label number out of supported range")
    return out


def _label(raw, stem, version):
    root = fromstring(raw)
    if root.tag != NS+"Product_Observational":
        raise ValueError("Unexpected label root")
    def s(node, *paths):
        return node.findtext("/".join(NS+x for x in paths))
    if (s(root,"Identification_Area","logical_identifier") != LID+stem
            or s(root,"Identification_Area","version_id") != version
            or s(root,"File_Area_Observational","File","file_name") != stem+".tab"):
        raise ValueError("Archive label does not match the requested product/version/file")
    tables = root.findall(f"{NS}File_Area_Observational/{NS}Table_Character")
    if len(tables) != 1:
        raise ValueError("Unsupported table profile")
    table = tables[0]
    record_count = number(s(table,"records"),1,5_000_000)
    offset = number(s(table,"offset"),0,10_000_000)
    size = number(s(table,"Record_Character","record_length"),16,8192)
    if s(table,"record_delimiter") != "Carriage-Return Line-Feed":
        raise ValueError("Unsupported record delimiter")
    fields = {}
    for field in table.findall(f"{NS}Record_Character/{NS}Field_Character"):
        name=s(field,"name")
        if name not in FIELDS:
            continue
        if name in fields:
            raise ValueError("Duplicate field name")
        start=number(s(field,"field_location"),1,size)-1
        length=number(s(field,"field_length"),1,32)
        unit=s(field,"unit")
        kind=s(field,"data_type")
        if start+length>size-2:
            raise ValueError("Field exceeds its fixed record")
        if (name=="Spacecraft clock time" and (kind,unit)!=("ASCII_Real","sec")
                    or name!="Spacecraft clock time" and (kind,unit)!=("ASCII_Integer","DN")):
            raise ValueError("Unexpected units or field type")
        fields[name]=(start,length,unit,kind)
    if set(fields)!=set(FIELDS):
        raise ValueError("Required label fields are absent")
    return record_count,offset,size,fields


def get_insight_rad_record(record_id: str, row_index: int = 0) -> dict[str, Any]:
    """Read one public InSight Mars RAD raw sample by versioned PDS record handle; value is raw DN, not temperature."""
    if type(row_index) is not int or not 0 <= row_index < 5_000_000:
        raise ValueError("Use a zero-based row index below 5,000,000")
    r=lookup(record_id)
    if not r or r.get("source")!=SOURCE or not isinstance(r.get("product_id"),str):
        return result("not_found",source=SOURCE,results=[],warnings=["Pass a recent versioned InSight RAD PDS product record ID."])
    pid=r["product_id"]
    match=PRODUCT.fullmatch(pid.removeprefix(LID)) if pid.startswith(LID) else None
    if not match:
        return result("unsupported_product",source=SOURCE,results=[],warnings=["Only versioned public InSight RAD raw tables are supported."])
    stem,version=match.groups()
    label_url,table_url=BASE+stem+".xml",BASE+stem+".tab"
    refs={(a.get("role"),a.get("href")) for a in r.get("assets",[]) if isinstance(a,dict)}
    if ("metadata",label_url) not in refs or ("data",table_url) not in refs:
        return result("unsupported_product",source=SOURCE,results=[],warnings=["Product asset references do not match the approved archive profile."])
    try:
        label=http_bytes(label_url,cap=150_000,headers={"Accept":"application/xml"})
        count,offset,size,fields=_label(label,stem,version)
        if row_index>=count:
            return result("empty",source=SOURCE,results=[],record_count=count)
        raw,total=public_byte_range(table_url,offset+row_index*size,size)
        if len(raw)!=size or total!=offset+count*size or not raw.endswith(b"\r\n"):
            raise ValueError("The returned range disagrees with the label")
        obs=[]
        for name,(start,length,unit,kind) in fields.items():
            v=raw[start:start+length].decode("ascii").strip()
            if not re.fullmatch(r"[-+]?\d{1,14}(\.\d{1,9})?" if kind=="ASCII_Real" else r"[-+]?\d{1,12}",v,re.ASCII):
                raise ValueError("Malformed fixed-width field")
            value=float(v) if kind=="ASCII_Real" else int(v)
            if not math.isfinite(value):
                raise ValueError("Nonfinite field")
            obs.append({"name":name,"value":value,"unit":unit})
        return result("success",source=SOURCE, product_id=pid,record_id=record_id,
                      row_index=row_index,record_count=count,results=obs,label_url=label_url,
                      source_url=ARCHIVE,data_source_url=table_url,archive_bundle_doi=ARCHIVE_DOI,
                      rights_reference=ARCHIVE_POLICY,rights_scope="Named NASA InSight RAD raw sample; see archive and any product-specific terms.",
                      raw_label_sha256=hashlib.sha256(label).hexdigest(),
                      raw_record_sha256=hashlib.sha256(raw).hexdigest(),bytes_read=len(raw),
                      warnings=["Raw instrument sample. DN values are not calibrated temperatures; spacecraft time is not UTC."])
    except UpstreamError as exc:
        return upstream_result(exc,SOURCE)
    except (ParseError,DefusedXmlException,ValueError,TypeError):
        return result("unexpected_response",source=SOURCE,results=[],
                      warnings=["Provider label/table does not match the supported raw-data profile."])


def register(mcp):
    mcp.tool(structured_output=True)(get_insight_rad_record)
