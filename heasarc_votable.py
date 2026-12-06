"""Parse only bounded inline fixed-schema HEASARC binary VOTables."""
import base64
import math
import re
import struct

from defusedxml import ElementTree as ET


def decode_inline_table(raw: bytes, fields: list[tuple[str,str,str | None]], cap: int) -> bytes:
    if not raw or len(raw) > cap:
        raise ValueError("Not a bounded VOTable")
    root = ET.fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    resources = [r for r in root.findall("./{*}RESOURCE") if r.get("type") == "results"]
    if len(resources) != 1 or resources[0].get("type") != "results":
        raise ValueError("Expected one results resource")
    res = resources[0]
    statuses = [e.get("value") for e in res.findall("./{*}INFO") if e.get("name") == "QUERY_STATUS"]
    if statuses != ["OK"]:
        raise ValueError("TAP did not return a complete successful query")
    tables = res.findall("./{*}TABLE")
    if len(tables) != 1:
        raise ValueError("Expected one TAP table")
    tab = tables[0]
    names = [(f.get("name"), f.get("datatype"), f.get("unit")) for f in tab.findall("./{*}FIELD")]
    if names != fields:
        raise ValueError("Unexpected TAP column profile or units")
    for field in tab.findall("./{*}FIELD"):
        if field.get("arraysize") != ("*" if field.get("datatype") == "char" else None):
            raise ValueError("Unexpected VOTable array size")
    streams = tab.findall("./{*}DATA/{*}BINARY/{*}STREAM")
    if len(streams) != 1 or streams[0].attrib != {"encoding":"base64"} or list(streams[0]):
        raise ValueError("Only a single inline base64 binary table is supported")
    encoded = "".join((streams[0].text or "").split())
    return base64.b64decode(encoded, validate=True)


def observations(raw: bytes, max_rows: int, catalogue: str) -> list[dict]:
    if catalogue not in ("heasarc_chandra", "heasarc_xmm"):
        raise ValueError("Unexpected observation schema")
    chandra = catalogue == "heasarc_chandra"
    fields = [("obsid","int" if chandra else "char",None),("name","char",None),
              ("ra","double","deg"),("dec","double","deg")]
    body = decode_inline_table(raw,fields,48_000)
    cursor = 0
    rows = []
    def read(fmt):
        nonlocal cursor
        field = struct.Struct(fmt)
        if cursor+field.size>len(body):
            raise ValueError("Incomplete VOTable row")
        val = field.unpack_from(body,cursor)
        cursor += field.size
        return val
    def text(max_len):
        nonlocal cursor
        n, = read(">i")
        if not 0 <= n <= max_len or cursor+n>len(body):
            raise ValueError("Unexpected string size")
        value = body[cursor:cursor+n].decode("utf-8")
        cursor += n
        if any(not c.isprintable() for c in value):
            raise ValueError("Invalid archive name")
        return value
    while cursor < len(body):
        if len(rows)>=max_rows:
            raise ValueError("Too many VOTable rows")
        oid = str(read(">i")[0]) if chandra else text(14)
        name = text(256)
        ra, dec = read(">dd")
        if not (re.fullmatch(r"[0-9]{1,14}",oid) and math.isfinite(ra) and math.isfinite(dec)
                and 0<=ra<360 and -90<=dec<=90):
            raise ValueError("Invalid observation ID or direction")
        rows.append({"obsid":oid,"name":name,"ra":str(ra),"dec":str(dec)})
    return rows
