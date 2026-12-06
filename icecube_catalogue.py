"""Bounded IceCube track candidates from the NASA HEASARC ICECUBEPSC table."""
from __future__ import annotations

from binascii import Error as Base64Error
import hashlib
import math
import re
import struct
from typing import Any

from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

from core import UpstreamError, http_bytes, remember, result, upstream_result
from heasarc_votable import decode_inline_table

SOURCE = "icecube"
ENDPOINT = "https://heasarc.gsfc.nasa.gov/xamin/vo/tap/sync"
DOC = "https://heasarc.gsfc.nasa.gov/W3Browse/all/icecubepsc.html"
DATASET = "ICECUBEPSC"
DOI = "10.7910/DVN/VKL316"
PROVIDER_DATA = "https://icecube.wisc.edu/data-releases/2021/01/all-sky-point-source-icecube-data-years-2008-2018/"
FIELDS = [("event_number","int",None),("time","double","d"),("ra","double","deg"),("dec","double","deg"),
          ("error_radius","double","deg"),("event_energy","double","GeV"),("config_code","char",None)]
FIXED = struct.Struct(">i5di")
CAP = 48_000


def _distance(ra: float, dec: float, ra2: float, dec2: float) -> float:
    a, b = math.radians(dec), math.radians(dec2)
    hav = math.sin((b-a)/2)**2 + math.cos(a)*math.cos(b)*math.sin(math.radians(ra2-ra)/2)**2
    return math.degrees(2*math.asin(math.sqrt(min(1,max(0,hav)))))


def _parse(raw: bytes, max_rows: int) -> list[tuple]:
    body = decode_inline_table(raw, FIELDS, CAP)
    if len(body) > max_rows*(FIXED.size+12):
        raise ValueError("TAP response exceeded row cap")
    cursor = 0
    rows = []
    while cursor < len(body):
        if len(rows) == max_rows or cursor+FIXED.size > len(body):
            raise ValueError("Invalid or oversized binary row")
        event, mjd, ra, dec, radius, energy, size = FIXED.unpack_from(body, cursor)
        cursor += FIXED.size
        if not 1 <= size <= 12 or cursor+size > len(body):
            raise ValueError("Invalid config code byte count")
        config = body[cursor:cursor+size].decode("ascii")
        cursor += size
        rows.append((event,mjd,ra,dec,radius,energy,config))
    return rows


def search_icecube_track_candidates(ra_deg: float, dec_deg: float, radius_deg: float = 0.25,
                                    min_mjd: float | None = None, max_mjd: float | None = None,
                                    min_muon_energy_gev: float | None = None,
                                    after_event_number: int = 0, limit: int = 10) -> dict[str, Any]:
    """Find IceCube track-like candidates in a bounded J2000 cone (2008–18 sample). Not a live alert, source identification, or true neutrino energy."""
    band = (min_mjd,max_mjd)
    if (not all(math.isfinite(v) for v in (ra_deg,dec_deg,radius_deg))
            or not (0 <= ra_deg < 360 and -90 <= dec_deg <= 90 and 0.01 <= radius_deg <= 2)
            or any(not math.isfinite(t) or not 54500<=t<=58400 for t in band if t is not None)
            or (min_mjd is not None and max_mjd is not None and min_mjd>max_mjd)
            or (min_muon_energy_gev is not None and not 0 <= min_muon_energy_gev <= 1e9)
            or type(after_event_number) is not int or not 0 <= after_event_number <= 2_000_000
            or type(limit) is not int or not 1 <= limit <= 20):
        return result("invalid_request",source=SOURCE,results=[],message="Choose a J2000 cone of 0.01–2°, an optional MJD range in the release period, and 1–20 rows.")
    query = (f"SELECT TOP {limit+1} " + ",".join(x[0] for x in FIELDS) +
             f" FROM icecubepsc WHERE 1=CONTAINS(POINT('ICRS',ra,dec),CIRCLE('ICRS',{ra_deg:.8f},{dec_deg:.8f},{radius_deg:.8f}))"
             f" AND event_number>{after_event_number}")
    if min_mjd is not None:
        query += f" AND time>={min_mjd:.10f}"
    if max_mjd is not None:
        query += f" AND time<={max_mjd:.10f}"
    if min_muon_energy_gev is not None:
        query += f" AND event_energy>={min_muon_energy_gev:.10f}"
    query += " ORDER BY event_number"
    try:
        raw = http_bytes(ENDPOINT,params={"REQUEST":"doQuery","LANG":"ADQL","FORMAT":"votable","QUERY":query},cap=CAP)
        rows = _parse(raw, limit+1)
        last = after_event_number
        values = []
        for event,mjd,ra,dec,err,energy,config in rows:
            if not (last<event<=2_000_000 and 54500<=mjd<=58400 and 0<=ra<360 and -90<=dec<=90 and
                    0.19<=err<=180 and 0<energy<=1e10 and re.fullmatch(r"IC(?:40|59|79|86_(?:I|II|III|IV|V|VI|VII))",config)):
                raise ValueError("Unexpected event values")
            sep = _distance(ra_deg,dec_deg,ra,dec)
            if (sep > radius_deg+1e-7 or (min_mjd is not None and mjd<min_mjd-1e-10) or
                    (max_mjd is not None and mjd>max_mjd+1e-10) or
                    (min_muon_energy_gev is not None and energy<min_muon_energy_gev-1e-10)):
                raise ValueError("Upstream result did not match query constraints")
            last = event
            values.append((event,mjd,ra,dec,err,energy,config,sep))
    except UpstreamError as exc:
        return upstream_result(exc,SOURCE)
    except (ValueError,ET.ParseError,DefusedXmlException,Base64Error,OverflowError):
        return result("unexpected_response",source=SOURCE,results=[],message="HEASARC response did not match the bounded ICECUBEPSC VOTable profile.")
    out = []
    for event,mjd,ra,dec,err,energy,config,sep in values[:limit]:
        row = {"source":SOURCE,"dataset_id":DATASET,"product_id":f"heasarc/icecubepsc/{event}",
               "event_number_heasarc":event,"time_mjd":mjd,"frame":"J2000",
               "ra_deg":ra,"dec_deg":dec,"angular_error_radius_deg":err,
               "reconstructed_muon_energy_gev":energy,"detector_configuration":config,
               "source_url":DOC,"underlying_release":PROVIDER_DATA,"underlying_archive_doi":DOI,
               "data_kind":"track_like_neutrino_candidate",
               "units":{"time_mjd":"day","coordinates_and_error":"deg","reconstructed_muon_energy_gev":"GeV"}}
        row["record_id"] = remember(SOURCE,row["product_id"],row)
        out.append({**row,"cone_separation_deg":sep})
    return result("success" if out else "empty",source=SOURCE,results=out,table=DATASET,
                  next_after_event_number=out[-1]["event_number_heasarc"] if len(rows)>limit else None,
                  query_response_sha256=hashlib.sha256(raw).hexdigest(),source_url=DOC,
                  warnings=["Cone matching uses reconstructed best-fit direction, not localisation overlap or a source association.",
                            "This sample is dominated by atmospheric background. Reconstructed muon-track energy is not true neutrino energy.",
                            "Do not merge these events with other IceCube public releases; some event samples overlap."])


def register(mcp):
    mcp.tool(structured_output=True)(search_icecube_track_candidates)
