"""Published Pierre Auger Phase-I shower reconstruction tables."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import io
import re
from typing import Any

from core import UpstreamError, http_bytes, remember, result, upstream_result

SOURCE = "pierre_auger"
BASE = "https://opendata.auger.org/"
CATALOGUE = BASE+"catalog/"
SURFACE = CATALOGUE+"list/auger_catalogSD.csv"
HYBRID = CATALOGUE+"list/auger_catalogHybrid.csv"
PAPER_DOI = "10.3847/1538-4365/aca537"
PORTAL_RELEASE_DOI = "10.5281/zenodo.10488964"
LICENCE = "https://creativecommons.org/licenses/by-sa/4.0/"
CREDIT = "Pierre Auger Collaboration, Phase-I highest-energy cosmic-ray catalogue"
SD = "id,utctime,energy,denergy,theta,phi,ra,dec,risetime,drisetime,multiplicity".split(",")
FD = "id,utctime,eye,energy,denergy,xmax,dxmax,theta,dtheta,phi,dphi".split(",")
ID = re.compile(r"PAO\d{6}[a-z]?", re.ASCII)
CAP = 16000


def _csv(raw: bytes, schema: list[str], count: int):
    if not raw or len(raw)>CAP:
        raise ValueError("Wrong data length")
    it = csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
    if next(it,None)!=schema:
        raise ValueError("Unexpected catalogue header")
    rows=[]
    for row in it:
        if len(row)!=len(schema) or len(rows)>=count:
            raise ValueError("Unexpected table shape")
        rows.append(dict(zip(schema,row)))
    if len(rows)!=count:
        raise ValueError("Incomplete catalogue")
    return rows


def _number(row,key,lo,hi):
    text=row[key]
    if not re.fullmatch(r"-?\d{1,10}(?:\.\d{1,6})?",text,re.ASCII):
        raise ValueError("Expected published numeric field")
    val=float(text)
    if not lo<=val<=hi:
        raise ValueError("Value outside published field profile")
    return val


def _common(row):
    key = row["id"]
    if not ID.fullmatch(key) or not re.fullmatch(r"\d{10}",row["utctime"],re.ASCII):
        raise ValueError("Invalid Auger event identity")
    seconds=int(row["utctime"])
    dt=datetime.fromtimestamp(seconds,tz=timezone.utc)
    if not 2004<=dt.year<=2020 or dt.strftime("%y%m%d")!=key[3:9]:
        raise ValueError("The event identifier and UTC date disagree")
    return key,seconds,{"energy_eev":_number(row,"energy",0.1,500),
                        "energy_uncertainty_eev":_number(row,"denergy",0,100),
                        "zenith_deg":_number(row,"theta",0,90),
                        "azimuth_deg":_number(row,"phi",0,360)}


def _tables(sd_raw: bytes, fd_raw: bytes | None):
    base={}
    for row in _csv(sd_raw,SD,109):
        key,utc,values=_common(row)
        if key in base or not re.fullmatch(r"\d{1,3}",row["multiplicity"]):
            raise ValueError("Nonunique event or invalid station count")
        if (row["risetime"]=="") != (row["drisetime"]==""):
            raise ValueError("Incomplete risetime field pair")
        values.update(event_id=key,utc_unix_seconds=utc,
                      right_ascension_deg=_number(row,"ra",0,359.999999),
                      declination_deg=_number(row,"dec",-90,90),
                      station_multiplicity=int(row["multiplicity"]),
                      risetime_ns=_number(row,"risetime",0,5000) if row["risetime"] else None,
                      risetime_uncertainty_ns=_number(row,"drisetime",0,5000) if row["drisetime"] else None,
                      fluorescence_reconstructions=[] if fd_raw is not None else None)
        base[key]=values
    if fd_raw is not None:
        seen=set()
        for row in _csv(fd_raw,FD,16):
            key,utc,val=_common(row)
            if row["eye"] not in {"1","2","3","4"} or key not in base or utc!=base[key]["utc_unix_seconds"]:
                raise ValueError("Fluorescence row failed to match surface event")
            eye=int(row["eye"])
            if (key,eye) in seen:
                raise ValueError("Duplicate telescope reconstruction")
            seen.add((key,eye))
            val.update(fluorescence_site=eye,xmax_g_cm2=_number(row,"xmax",0,1500),
                       xmax_uncertainty_g_cm2=_number(row,"dxmax",0,500),
                       zenith_uncertainty_deg=_number(row,"dtheta",0,90),
                       azimuth_uncertainty_deg=_number(row,"dphi",0,180))
            base[key]["fluorescence_reconstructions"].append(val)
        if len({key for key,_ in seen})!=10:
            raise ValueError("Unexpected number of distinct hybrid events")
    return base


def get_auger_phase1_showers(event_id: str | None = None, min_surface_energy_eev: float | None = None,
                            include_hybrid: bool = True, after_event_id: str | None = None,
                            catalogue_sha256: str | None = None, limit: int = 10) -> dict[str, Any]:
    """Search the published Phase-I highest-energy shower subset. One physical event per result even if several telescopes reconstructed it."""
    if (type(limit) is not int or not 1<=limit<=20
            or any(x is not None and not ID.fullmatch(x) for x in (event_id,after_event_id))
            or (event_id is not None and after_event_id is not None)
            or (min_surface_energy_eev is not None and not 0<=min_surface_energy_eev<=500)
            or (catalogue_sha256 is not None and not re.fullmatch(r"[a-f0-9]{64}",catalogue_sha256))):
        return result("invalid_request",source=SOURCE,results=[])
    if after_event_id is not None and catalogue_sha256 is None:
        return result("catalogue_version_required",source=SOURCE,results=[])
    try:
        surface = http_bytes(SURFACE,cap=CAP)
        hybrid = http_bytes(HYBRID,cap=CAP) if include_hybrid else None
        hashes = {"surface":hashlib.sha256(surface).hexdigest(),
                  "hybrid":hashlib.sha256(hybrid).hexdigest() if hybrid is not None else None}
        revision=hashlib.sha256((hashes["surface"]+":"+(hashes["hybrid"] or "-")).encode()).hexdigest()
        if catalogue_sha256 is not None and catalogue_sha256!=revision:
            return result("catalogue_changed",source=SOURCE,results=[],message="Restart the query with the current files and filter options.")
        table=_tables(surface,hybrid)
    except UpstreamError as exc:
        return upstream_result(exc,SOURCE)
    except (ValueError,OSError,OverflowError,csv.Error):
        return result("unexpected_response",source=SOURCE,results=[],message="Auger source did not match the pinned publication table profile.")
    keys=[k for k in sorted(table) if (event_id is None or k==event_id)
          and (min_surface_energy_eev is None or table[k]["energy_eev"]>=min_surface_energy_eev)]
    remaining=[k for k in keys if after_event_id is None or k>after_event_id]
    output=[]
    for k in remaining[:limit]:
        data=table[k]
        event={key:val for key,val in data.items() if key not in {"energy_eev","energy_uncertainty_eev","zenith_deg","azimuth_deg"}}
        event["surface_reconstruction"]={key:data[key] for key in ("energy_eev","energy_uncertainty_eev","zenith_deg","azimuth_deg")}
        row={"source":SOURCE,"dataset_id":"auger_phase_i_highest_energy","product_id":k,
             "source_url":SURFACE,"hybrid_source_url":HYBRID if hybrid is not None else None,
             "doi":PAPER_DOI,"catalogue_sha256":revision,"license":"CC-BY-SA-4.0","license_url":LICENCE,
             "attribution":CREDIT,"data_kind":"published_cosmic_ray_shower_reconstruction",**event}
        row["record_id"]=remember(SOURCE,f"phase1/{revision}/{k}",row)
        output.append(row)
    return result("success" if output else "empty",source=SOURCE,results=output,documentation=CATALOGUE,
                  catalogue_sha256=revision,native_asset_sha256=hashes,matched_events=len(keys),catalogue_events=109,
                  catalogue_hybrid_events=10 if hybrid is not None else None,
                  next_after_event_id=remaining[limit-1] if len(remaining)>limit else None,
                  publication_doi=PAPER_DOI,portal_release_doi=PORTAL_RELEASE_DOI,rights_reference=BASE,
                  license_url=LICENCE,attribution=CREDIT,
                  transformations=["mapped units", "grouped fluorescence rows under the matching event", "selected bounded rows"],
                  warnings=["Highest-energy publication sample, not an unbiased cosmic-ray spectrum or full Auger archive.",
                            "Per-site fluorescence reconstructions can describe the same event. Do not count or average them as independent showers.",
                            "Arrival direction is reconstructed and does not establish the source. Preserve attribution and share-alike terms."])


def register(mcp):
    mcp.tool(structured_output=True)(get_auger_phase1_showers)
