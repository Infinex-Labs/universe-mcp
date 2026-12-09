"""Exact ROSAT RASS Bright Source lookup and optional native archive cross-check."""
import gzip
import hashlib
import io
import math
import re
import struct
import zlib
from typing import Any
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException

from core import UpstreamError, http_bytes, remember, result, upstream_result
from heasarc_votable import decode_inline_table

SOURCE = "heasarc"
DOC = "https://heasarc.gsfc.nasa.gov/W3Browse/rosat/rassbsc.html"
CREDIT = "https://heasarc.gsfc.nasa.gov/docs/heasarc/acknow.html"
TAP = "https://heasarc.gsfc.nasa.gov/xamin/vo/tap/sync"
TDAT = "https://heasarc.gsfc.nasa.gov/FTP/heasarc/dbase/tdat_files/heasarc_rassbsc.tdat.gz"
NAME = re.compile(r"1RXS J[0-9]{6}\.[0-9][+-][0-9]{6}")
FIELDS = [("name","char",None), ("ra","double","deg"), ("dec","double","deg"),
          ("count_rate","double","ct/s"), ("count_rate_error","double","ct/s"),
          ("exposure","int","s"), ("sass_source_number","char",None)]
DATA_COLS = (b"name ra_b1950 dec_b1950 ra dec lii bii positional_error screen_flag new_data_flag "
             b"count_rate count_rate_error background_count_rate exposure hardness_ratio_1 "
             b"hardness_ratio_1_error hardness_ratio_2 hardness_ratio_2_error source_extent extent_likelihood "
             b"detect_likelihood extraction_radius priority_flags high_detect_range vignetting_factor "
             b"date_included date_modified sass_field_id sass_source_number")
CAP = 2_000_000
MAX_NATIVE = 5_000_000


def _parse_tap(wire, name):
    body = decode_inline_table(wire, FIELDS, 24_000)
    cursor = 0
    rows = []

    def fixed(fmt):
        nonlocal cursor
        codec = struct.Struct(fmt)
        vals = codec.unpack_from(body, cursor)
        cursor += codec.size
        return vals

    def text(maximum):
        nonlocal cursor
        size, = fixed(">i")
        if not 0 < size <= maximum or cursor + size > len(body):
            raise ValueError("Unexpected native string size")
        value = body[cursor:cursor + size].decode("ascii")
        cursor += size
        return value

    while cursor < len(body):
        if len(rows) >= 2:
            raise ValueError("Unexpected number of TAP rows")
        ident = text(32)
        ra, dec, rate, error, exp = fixed(">ddddi")
        sass = text(4)
        if (ident != name or not re.fullmatch(r"[0-9]{4}", sass)
            or not all(map(math.isfinite, (ra, dec, rate, error)))
            or not (0 <= ra < 360 and -90 <= dec <= 90 and rate >= 0 and error >= 0 and exp > 0)):
            raise ValueError("Unexpected RASS source fields")
        rows.append(dict(ra_deg=ra, dec_deg=dec, count_rate_ct_s=rate,
                         count_rate_error_ct_s=error, exposure_s=exp, sass_source_number=sass))
    return rows


def _verify_native(compressed, source_id, row):
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
        raw = stream.read(MAX_NATIVE + 1)
    if len(raw) > MAX_NATIVE or not raw.startswith(b"<HEADER>\n") or not raw.endswith(b"<END>\n"):
        raise ValueError("Invalid or oversized TDAT")
    header, marker, data = raw.partition(b"\n<DATA>\n")
    if not marker or b"table_name = heasarc_rassbsc" not in header.splitlines():
        raise ValueError("Wrong HEASARC archive table")
    if b"line[1] = " + DATA_COLS not in header.splitlines():
        raise ValueError("Unexpected TDAT column order")
    prefix = source_id.encode("ascii") + b"|"
    sass = row["sass_source_number"].encode("ascii")
    matched = []
    for line in data.splitlines():
        if line.startswith(prefix):
            cells = line.split(b"|")
            if len(cells) != 30 or cells[-1] != b"":
                raise ValueError("Unexpected TDAT row width")
            if cells[28] == sass:
                matched.append(cells)
    if len(matched) != 1:
        raise ValueError("The native file does not contain one matching SASS record")
    native = matched[0]
    for key, col in (("ra_deg",3),("dec_deg",4),("count_rate_ct_s",10),("count_rate_error_ct_s",11)):
        if not math.isclose(float(native[col]), row[key], rel_tol=0, abs_tol=1e-7):
            raise ValueError("Native and TAP values disagree")
    if int(native[13]) != row["exposure_s"]:
        raise ValueError("Native and TAP exposure disagree")
    return hashlib.sha256(compressed).hexdigest()


def get_rosat_bright_source(source_id: str, verify_native: bool=False) -> dict[str, Any]:
    """Resolve an exact ROSAT RASS Bright Source 1RXS designation; optional native TDAT check."""
    if not NAME.fullmatch(source_id):
        raise ValueError("Use an exact RASS-BSC designation, e.g. 1RXS J004241.8+411535")
    query = ("SELECT TOP 2 " + ",".join(n for n,_,_ in FIELDS) +
             f" FROM rassbsc WHERE name = '{source_id}'")
    try:
        wire = http_bytes(TAP, params={"REQUEST":"doQuery","LANG":"ADQL","FORMAT":"votable","QUERY":query},
                          headers={"Accept":"application/x-votable+xml"}, cap=24_000)
        rows = _parse_tap(wire, source_id)
        if not rows:
            return result("empty",source=SOURCE,results=[])
        if len(rows) != 1:
            return result("ambiguous",source=SOURCE,results=[],
                          warnings=["More than one record has that designation; see the official catalogue."],
                          source_url=DOC)
        row = rows[0]
        digest = None
        if verify_native:
            compressed = http_bytes(TDAT, cap=CAP, timeout=20)
            digest = _verify_native(compressed, source_id, row)
        # Keep the composite identifier so similar designations never overwrite unrelated rows.
        native_id = "rassbsc/" + source_id + "/" + row["sass_source_number"]
        row.update(source=SOURCE, product_id=native_id, source_name=source_id, dataset_id="rassbsc",
                   frame="J2000 catalogue coordinates", product_kind="xray_source_catalogue",
                   source_url=DOC, native_table_url=TDAT, native_row_verified=bool(digest),
                   native_table_sha256=digest, credit="Voges et al. (1999), NASA/GSFC HEASARC",
                   rights_reference=CREDIT)
        rid = remember(SOURCE, native_id, row)
        return result("success",source=SOURCE,results=[{**row,"record_id":rid}],
                      warnings=["Survey catalogue count rate, not an energy flux, spectrum or event list."])
    except UpstreamError as exc:
        return upstream_result(exc,SOURCE)
    except (ValueError, UnicodeError, ParseError, DefusedXmlException, OSError, EOFError, struct.error, zlib.error):
        return result("unexpected_response",source=SOURCE,results=[],
                      warnings=["Could not validate the RASS-BSC response."])


def register(mcp):
    mcp.tool(structured_output=True)(get_rosat_bright_source)
