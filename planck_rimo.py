"""Pinned Planck PR3 instrument response products from the official NASA/IPAC mirror."""
from __future__ import annotations

import hashlib
import io
import math
from threading import BoundedSemaphore
from typing import Any, Literal

import numpy as np
from astropy.io import fits

from core import UpstreamError, http_bytes, remember, result, upstream_result

SOURCE = "esa_planck"
HOST = "https://irsa.ipac.caltech.edu/data/Planck/release_3/ancillary-data/"
ARCHIVE = "https://pla.esac.esa.int/pla/"
RELEASE = "https://irsa.ipac.caltech.edu/data/Planck/release_3/docs/README.html"
ACKNOWLEDGMENTS = "https://irsa.ipac.caltech.edu/ack.html"
SPEED_OF_LIGHT = 299_792_458  # exact SI m/s
BANDS = Literal[30, 44, 70, 100, 143, 217, 353, 545, 857]
LFI = frozenset({30, 44, 70})
HFI = frozenset({100, 143, 217, 353, 545, 857})
CAP = 1_100_000
LIMIT = BoundedSemaphore(2)


class PlanckFormatError(ValueError):
    pass


def _profile(band: int):
    if band in LFI:
        return "LFI", "LFI_RIMO_R3.31.fits", f"BANDPASS_{band:03}", "GHz", 1.0
    return "HFI", "HFI_RIMO_R3.00.fits", f"BANDPASS_F{band}", "1/cm", SPEED_OF_LIGHT * 100 / 1e9


def _table(hdu, raw: bytes, instrument: str, native_unit: str):
    if not isinstance(hdu, fits.BinTableHDU):
        raise PlanckFormatError("Bandpass must be a FITS binary table.")
    h = hdu.header
    # Exact fixed-width profile: bounded rows, no FITS heap or var-length columns.
    formats = ["1D", "1D", "1E", "1A"] if instrument == "LFI" else ["1E", "1E", "1A"]
    names = ["WAVENUMBER", "TRANSMISSION", "UNCERTAINITY", "FLAG"] if instrument == "LFI" else [
        "WAVENUMBER", "TRANSMISSION", "FLAG"]
    rows = h.get("NAXIS2")
    width = 21 if instrument == "LFI" else 9
    if (h.get("PCOUNT") != 0 or h.get("GCOUNT") != 1 or h.get("NAXIS1") != width
            or not isinstance(rows, int) or not 3 <= rows <= 20_000 or h.get("TFIELDS") != len(names)):
        raise PlanckFormatError("Unexpected Planck FITS bandpass dimensions.")
    if (hdu.columns.names != names or list(hdu.columns.formats) != formats
            or hdu.columns["WAVENUMBER"].unit != native_unit
            or hdu.columns["TRANSMISSION"].unit != "n/a"
            or any(h.get(f"TSCAL{i}", 1) != 1 or h.get(f"TZERO{i}", 0) != 0 or f"TNULL{i}" in h
                   for i in range(1, len(names)+1))):
        raise PlanckFormatError("Unexpected Planck column names, representations or units.")
    start = hdu.fileinfo()["datLoc"]
    blob = raw[start:start + rows*width]
    if len(blob) != rows*width:
        raise PlanckFormatError("Truncated Planck FITS bandpass table.")
    # Read the exact fixed-width FITS table bytes. This also avoids relying on
    # reshaping old character TDIM fields and preserves the original F/T flags.
    dtype = ([("axis", ">f8"), ("response", ">f8"), ("error", ">f4"), ("flag", "S1")]
             if instrument == "LFI" else [("axis", ">f4"), ("response", ">f4"), ("flag", "S1")])
    table = np.frombuffer(blob, dtype=dtype, count=rows)
    axis, response = table["axis"].astype(float), table["response"].astype(float)
    if (not np.all(np.isfinite(axis)) or not np.all(np.isfinite(response)) or np.any(axis < 0)
            or np.any(np.diff(axis) < 0) or axis[0] == axis[-1] or np.max(response) <= 0):
        raise PlanckFormatError("Invalid published frequency axis or response values.")
    flags = [v.decode("ascii") for v in table["flag"]]
    if not set(flags).issubset({"T", "F"}):
        raise PlanckFormatError("Unexpected upstream flag encoding.")
    return blob, axis, response, table["error"] if instrument == "LFI" else None, flags


def _summarize(raw: bytes, band: int, min_ghz: float | None, max_ghz: float | None, limit: int):
    if len(raw) > CAP or len(raw) % 2880 or not raw.startswith(b"SIMPLE  ="):
        raise PlanckFormatError("The published product did not return a bounded FITS file.")
    instrument, _, extname, native_unit, scale = _profile(band)
    with fits.open(io.BytesIO(raw), memmap=False, lazy_load_hdus=False) as hdus:
        if not 2 <= len(hdus) <= 64:
            raise PlanckFormatError("Unexpected Planck FITS extension count.")
        matches = [(i, d) for i, d in enumerate(hdus) if d.name == extname]
        if not 1 <= len(matches) <= 2:
            raise PlanckFormatError("No unambiguous Planck bandpass extension.")
        table_hashes = []
        for _, hdu in matches:
            table_hashes.append(_table(hdu, raw, instrument, native_unit))
        blob, axis, response, uncertainty, flags = table_hashes[0]
        if any(x[0] != blob for x in table_hashes[1:]):
            raise PlanckFormatError("Same-named Planck extensions contain different native rows.")
    ghz = axis * scale
    if len(ghz) < 3 or not 0.5 * band < ghz[np.argmax(response)] < 1.5 * band:
        raise PlanckFormatError("The measured peak does not match this nominal channel.")
    keep = np.arange(len(ghz))
    if min_ghz is not None and max_ghz is not None:
        keep = keep[(ghz >= min_ghz) & (ghz <= max_ghz)]
    samples = []
    if limit and len(keep):
        take = keep[np.linspace(0, len(keep)-1, min(limit, len(keep)), dtype=int)]
        for i in take:
            err = float(uncertainty[i]) if uncertainty is not None else None
            samples.append({"native_row_zero_indexed": int(i), "frequency_ghz": float(ghz[i]),
                            "native_axis": float(axis[i]), "native_relative_response": float(response[i]),
                            "native_flag": flags[i],
                            "native_uncertainty": err if err is not None and math.isfinite(err) and err >= 0 else None})
    peak = int(np.argmax(response))
    return {"hdu_name": extname, "hdu_indices": [i for i, _ in matches], "native_axis_unit": native_unit,
            "axis_to_ghz_factor": scale, "native_rows": len(ghz),
            "native_table_sha256": hashlib.sha256(blob).hexdigest(),
            "published_axis_min_ghz": float(ghz[0]), "published_axis_max_ghz": float(ghz[-1]),
            "published_sample_peak_ghz": float(ghz[peak]), "native_peak_response": float(response[peak]),
            "adjacent_duplicate_axis_samples": int(np.sum(np.diff(axis) == 0)),
            "native_flags_present": sorted(set(flags)),
            "uncertainty_column": "UNCERTAINITY" if uncertainty is not None else None,
            "window_matches": len(keep), "sampled_rows": samples, "samples_truncated": len(samples) < len(keep)}


def get_planck_bandpass(band_ghz: BANDS, min_ghz: float | None = None, max_ghz: float | None = None,
                        sample_limit: int = 0) -> dict[str, Any]:
    """Read one Planck PR3 combined-channel instrument bandpass from IRSA, not a sky spectrum."""
    if type(band_ghz) is not int or band_ghz not in LFI | HFI or type(sample_limit) is not int or not 0 <= sample_limit <= 30:
        return result("invalid_request", source=SOURCE, results=[])
    if ((min_ghz is None) != (max_ghz is None) or
            min_ghz is not None and not (math.isfinite(min_ghz) and math.isfinite(max_ghz) and 0 <= min_ghz < max_ghz <= 18_000)
            or sample_limit > 0 and min_ghz is None):
        return result("invalid_request", source=SOURCE, results=[],
                      message="Supply both frequency bounds (0–18,000 GHz) for a sample of up to 30 native rows.")
    instrument, filename, _, _, _ = _profile(band_ghz)
    url = HOST + filename
    if not LIMIT.acquire(timeout=2):
        return result("server_busy", source=SOURCE, results=[])
    try:
        raw = http_bytes(url, cap=CAP)
        details = _summarize(raw, band_ghz, min_ghz, max_ghz, sample_limit)
        metadata = {"product_id": filename, "source": SOURCE, "source_url": url,
                    "data_host": "NASA/IPAC IRSA", "mission_archive": ARCHIVE, "release_documentation": RELEASE,
                    "acknowledgment_reference": ACKNOWLEDGMENTS, "provider_route": "irsa_pr3_rimo", "dataset_id": "Planck PR3 RIMO", "instrument": instrument,
                    "band_ghz": band_ghz, "data_kind": "instrument_model_not_sky_observation",
                    "asset_bytes": len(raw), "asset_sha256": hashlib.sha256(raw).hexdigest(),
                    "rights": "Check product-specific use and citation requirements at the archive. No file rehosting.",
                    **{k:v for k,v in details.items() if k not in {"window_matches","sampled_rows","samples_truncated"}}}
        metadata["record_id"] = remember(SOURCE, f"{filename}/{band_ghz}", metadata)
        return result("success" if details["window_matches"] else "empty_window", source=SOURCE,
                      results=[{**metadata, "window_ghz": [min_ghz,max_ghz] if min_ghz is not None else None,
                                **{k:details[k] for k in ("window_matches","sampled_rows","samples_truncated")}}],
                      warnings=["The nominal band is a channel label. The peak is the maximum published sample, not a central or effective frequency.",
                                "Flags, negative responses, repeated frequencies and normalization are preserved. A native uncertainty of zero is not a precision claim. Do not compare raw amplitudes between LFI and HFI."])
    except UpstreamError as exc:
        return upstream_result(exc, SOURCE)
    except (ValueError, TypeError, OSError, EOFError, KeyError, ArithmeticError):
        return result("unexpected_response", source=SOURCE, results=[],
                      message="The pinned instrument-model file did not match the expected FITS bandpass profile.")
    finally:
        LIMIT.release()


def register(mcp):
    mcp.tool(structured_output=True)(get_planck_bandpass)
