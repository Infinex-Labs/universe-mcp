"""Official released pulse catalogue, not a general SETI archive search."""
from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
import math
import re
from statistics import median
from typing import Any

from core import UpstreamError, http_bytes, remember, result, upstream_result

SOURCE = "breakthrough_listen"
DOC = "https://seti.berkeley.edu/frb-machine/technical.html"
URL = "https://seti.berkeley.edu/frb-machine/Zhang_et_al_2018_CNN_Table_2.csv"
DOI = "10.3847/1538-4357/aadf31"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
ATTRIBUTION = "Zhang et al. (2018), Breakthrough Listen, Berkeley SETI Research Center, Green Bank Telescope"
DATASET = "Zhang2018_Table2_FRB121102"
DAY = Decimal(57991)
COLUMNS = ["Burst_index", "Bary_TOA(MJD)", "Bary_TOA(sec)", "DM", "fluence", "fluence_err",
           "peakflux_SNRDM", "flux_err", "fluence_f1", "fluence_f2", "width_atSNRDM", "peak_freqs"]
UNITS = {"barycentric_day_offset": "day", "barycentric_mjd": "day",
         "barycentric_arrival_since_observation_start_s": "s", "snr_maximizing_dm_pc_cm3": "pc cm^-3",
         "fluence_jy_microsecond": "Jy us", "fluence_error_jy_microsecond": "Jy us",
         "peak_flux_density_mjy": "mJy", "peak_flux_density_error_mjy": "mJy",
         "fluence_subband_ghz": "GHz", "integration_width_ms": "ms", "peak_frequency_ghz": "GHz"}
CAP = 32_000


def _number(text: str) -> Decimal:
    if not re.fullmatch(r"[+-]?\d{1,8}(?:\.\d{1,20})?", text, re.ASCII):
        raise ValueError("Bad numeric field")
    return Decimal(text)


def _parse(raw: bytes) -> list[dict]:
    if not raw or len(raw) > CAP:
        raise ValueError("Invalid catalogue byte count")
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if next(rows, None) != COLUMNS:
        raise ValueError("Unexpected catalogue header")
    parsed = []
    zero = None
    for i, cells in enumerate(rows, 1):
        if i > 93 or len(cells) != len(COLUMNS) or cells[0] != str(i):
            raise ValueError("Wrong Table 2 row structure or burst indices")
        t, t_sec, dm, f, f_err, flux, flux_err, flo, fhi, width, peak = map(_number, cells[1:])
        if not (0 <= t < 1 and 0 <= t_sec <= 21600 and 0 < dm < 2000 and
                0 < f <= 10000 and 0 <= f_err <= 10000 and 0 < flux <= 10000 and 0 <= flux_err <= 10000 and
                4 <= flo <= peak <= fhi <= 8 and flo < fhi and 0 < width <= 100):
            raise ValueError("Table 2 contains an out-of-domain value")
        epoch = t * 86400 - t_sec
        if zero is None:
            zero = epoch
        if abs(epoch - zero) > Decimal("0.001"):
            raise ValueError("Released barycentric time columns disagree")
        parsed.append({"burst_index": i, "barycentric_day_offset": format(t, "f"),
                       "barycentric_mjd": format(DAY+t, "f"),
                       "barycentric_arrival_since_observation_start_s": float(t_sec),
                       "snr_maximizing_dm_pc_cm3": float(dm),
                       "fluence_jy_microsecond": float(f), "fluence_error_jy_microsecond": float(f_err),
                       "peak_flux_density_mjy": float(flux), "peak_flux_density_error_mjy": float(flux_err),
                       "fluence_subband_ghz": [float(flo),float(fhi)],
                       "integration_width_ms": float(width), "peak_frequency_ghz": float(peak)})
    if len(parsed) != 93:
        raise ValueError("Publication reports 93 bursts; catalogue appears incomplete")
    return parsed


def get_frb121102_bursts(after_burst_index: int = 0, limit: int = 10,
                         min_peak_frequency_ghz: float | None = None,
                         max_peak_frequency_ghz: float | None = None,
                         catalogue_sha256: str | None = None) -> dict[str, Any]:
    """Read released FRB 121102 pulse measurements from Zhang et al. Table 2 (GBT). Not a new observation or general radio search."""
    if (type(after_burst_index) is not int or not 0 <= after_burst_index <= 93 or
            type(limit) is not int or not 1 <= limit <= 25 or
            catalogue_sha256 is not None and not re.fullmatch(r"[a-f0-9]{64}", catalogue_sha256) or
            any(not math.isfinite(f) or not 4 <= f <= 8 for f in (min_peak_frequency_ghz,max_peak_frequency_ghz) if f is not None) or
            min_peak_frequency_ghz is not None and max_peak_frequency_ghz is not None and
            min_peak_frequency_ghz > max_peak_frequency_ghz):
        return result("invalid_request", source=SOURCE, results=[],
                      message="Use 1–25 rows and an optional ordered filter within 4–8 GHz.")
    if after_burst_index and catalogue_sha256 is None:
        return result("catalogue_version_required", source=SOURCE, results=[],
                      message="For the next page, include the exact catalogue_sha256 returned on the first page.")
    try:
        raw = http_bytes(URL, cap=CAP)
        digest = hashlib.sha256(raw).hexdigest()
        if catalogue_sha256 is not None and digest != catalogue_sha256:
            return result("catalogue_changed", source=SOURCE, results=[],
                          message="The archive bytes changed; restart at the first page.")
        table = _parse(raw)
    except UpstreamError as exc:
        return upstream_result(exc, SOURCE)
    except (ValueError, OverflowError, InvalidOperation, csv.Error):
        return result("unexpected_response", source=SOURCE, results=[],
                      message="The release no longer matched the pinned Table 2 profile.")
    subset = [r for r in table if (min_peak_frequency_ghz is None or r["peak_frequency_ghz"]>=min_peak_frequency_ghz)
              and (max_peak_frequency_ghz is None or r["peak_frequency_ghz"]<=max_peak_frequency_ghz)]
    remaining = [r for r in subset if r["burst_index"]>after_burst_index]
    out = []
    for r in remaining[:limit]:
        item = {"target":"FRB 121102", "observatory":"Green Bank Telescope", "source":SOURCE, "dataset_id":DATASET,
                "product_id": f"table2/burst{r['burst_index']:02d}", "data_kind":"published_observation_catalogue",
                "catalogue_sha256":digest, "source_url":URL, "doi":DOI, "license":"CC-BY-4.0", "license_url":LICENSE, "attribution":ATTRIBUTION, **r}
        item["record_id"] = remember(SOURCE, f"{digest}/{item['product_id']}", item)
        out.append(item)
    return result("success" if out else "empty", source=SOURCE, dataset_id=DATASET, results=out,
                  catalogue_sha256=digest, catalogue_rows=len(table), matched_rows=len(subset),
                  next_after_burst_index=out[-1]["burst_index"] if len(remaining)>limit else None,
                  matched_median_peak_frequency_ghz=median([r["peak_frequency_ghz"] for r in subset]) if subset else None,
                  catalogue_source_url=URL, documentation=DOC, doi=DOI, license_url=LICENSE, attribution=ATTRIBUTION, units=UNITS,
                  transformations=["mapped published column names", "added documented MJD integer 57991", "filtered/page-limited rows"],
                  timestamp_reference="Published barycentric arrival extrapolated to infinite frequency, not UTC.",
                  warnings=["One published observation, not an unbiased survey or a detection of technology.",
                            "Integration width is for estimating fluence, not an intrinsic pulse FWHM. The DM is an S/N optimization, not necessarily physical dispersion.",
                            "Catalogue order follows published burst IDs, not strict arrival-time order. Displayed decimals do not establish timing precision."])


def register(mcp):
    mcp.tool(structured_output=True)(get_frb121102_bursts)
