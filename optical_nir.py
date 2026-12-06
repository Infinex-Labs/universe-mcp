"""Inspect native science pixels and calibration metadata for a bounded sky pointing."""
from __future__ import annotations

from collections import Counter
import gzip
import hashlib
import io
import math
import re
from threading import BoundedSemaphore
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit

import astropy
from astropy import units as u
from astropy.coordinates import SkyCoord
from astropy.io import fits
from astropy.wcs import WCS
import numpy as np
from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

from core import UpstreamError, http_bytes, remember, result, upstream_result

IRSA = "https://irsa.ipac.caltech.edu"
PS1 = "https://ps1images.stsci.edu"
SIA = "/cgi-bin/2MASS/IM/nph-im_sia"
ATLAS = "/cgi-bin/2MASS/IM/nph-im"
IRSA_DOC = "https://irsa.ipac.caltech.edu/docs/program_interface/sia_2mass_allsky.html"
IRSA_RELEASE = "https://irsa.ipac.caltech.edu/data/2MASS/docs/releases/allsky/"
IRSA_FAQ = IRSA_RELEASE + "faq.html"
MAST_USE = "https://archive.stsci.edu/publishing/data-use"
PS1_RELEASE = "https://outerspace.stsci.edu/spaces/PANSTARRS/pages/298812201/Pan-STARRS1%2Bdata%2Barchive%2Bhome%2Bpage"
PS1_DOC = "https://outerspace.stsci.edu/spaces/PANSTARRS/pages/298812251/PS1%2BImage%2BCutout%2BService"
PS1_CAVEAT = "https://outerspace.stsci.edu/spaces/PANSTARRS/pages/298812205/PS1%2BFAQ%2B-%2BFrequently%2Basked%2Bquestions"
WIRE_CAP = 2_500_000
DECODED_CAP = 2_300_000
LIMIT = BoundedSemaphore(2)
BANDS = Literal["ps1_g", "ps1_r", "ps1_i", "ps1_z", "ps1_y", "2mass_j", "2mass_h", "2mass_ks"]


class ProductError(ValueError):
    """Valid request, unexpected archive response."""


def _atlas_url(url: str, filt: str) -> str:
    p = urlsplit(url)
    if (p.scheme != "https" or p.hostname != urlsplit(IRSA).hostname or p.port not in (None, 443) or
            p.path != ATLAS or p.username or p.password or p.fragment):
        raise ProductError("Unexpected IRSA Atlas locator.")
    pairs = parse_qsl(p.query, keep_blank_values=True, strict_parsing=True, max_num_fields=5)
    q = dict(pairs)
    if (len(pairs) != 5 or set(q) != {"ds", "atdir", "dh", "scan", "name"} or q["ds"] != "asky"
            or not re.fullmatch(r"/ti\d{2}", q["atdir"]) or not re.fullmatch(r"\d{6}[ns]", q["dh"])
            or not re.fullmatch(r"\d{3}", q["scan"])
            or not re.fullmatch(filt + r"i" + q["scan"] + r"\d{4}\.fits", q["name"])):
        raise ProductError("Unexpected IRSA Atlas locator fields.")
    return IRSA + ATLAS + "?" + urlencode(q, safe="/")


def _atlas_rows(ra: float, dec: float, filt: str) -> list[dict]:
    raw = http_bytes(IRSA + SIA, params={"type": "at", "ds": "asky", "POS": f"{ra:.8f},{dec:.8f}",
                                       "SIZE": "0.001", "FORMAT": "image/fits"}, cap=240_000)
    root = ET.fromstring(raw)
    statuses = [e.get("value") for e in root.findall(".//{*}INFO") if e.get("name") == "QUERY_STATUS"]
    if statuses != ["OK"]:
        raise ProductError("IRSA did not return a complete successful Atlas query.")
    table = root.find(".//{*}TABLE")
    if table is None:
        raise ProductError("IRSA did not return an Atlas table.")
    fields = [e.get("name") for e in table.findall("{*}FIELD")]
    required = {"download", "band", "dataset", "type", "format", "magzp", "coadd_key"}
    if not required.issubset(fields) or len(fields) != len(set(fields)):
        raise ProductError("Unexpected IRSA Atlas table schema.")
    out = []
    for row in table.findall("./{*}DATA/{*}TABLEDATA/{*}TR"):
        cells = row.findall("{*}TD")
        if len(cells) != len(fields):
            raise ProductError("Unexpected IRSA Atlas row schema.")
        d = dict(zip(fields, [(c.text or "").strip() for c in cells]))
        if (d["band"].lower(), d["type"], d["dataset"], d["format"]) != (filt, "A", "asky", "image/fits"):
            continue
        url = _atlas_url(d["download"], filt)
        if not d["coadd_key"].isdigit():
            raise ProductError("Unexpected IRSA Atlas product key.")
        out.append({"url": url, "catalogue_zero_point": float(d["magzp"]), "product_id": f"asky/{d['coadd_key']}/{filt}"})
    return out


def _ps1_rows(ra: float, dec: float, filt: str) -> list[dict]:
    pos = {"ra": f"{ra:.8f}", "dec": f"{dec:.8f}"}
    raw = http_bytes(PS1 + "/cgi-bin/ps1filenames.py", params={**pos, "filters": filt, "type": "stack"}, cap=48_000)
    lines = [line.split() for line in raw.decode("ascii").splitlines() if line.strip()]
    fields = ["projcell", "subcell", "ra", "dec", "filter", "mjd", "type", "filename", "shortname", "badflag"]
    if not lines or lines[0] != fields:
        raise ProductError("Unexpected Pan-STARRS stack table schema.")
    out = []
    for row in lines[1:]:
        if len(row) != len(fields):
            raise ProductError("Unexpected Pan-STARRS stack row schema.")
        d = dict(zip(fields, row))
        if d["filter"] != filt or d["type"] != "stack" or d["badflag"] not in {"0", "0.0"}:
            continue
        if not re.fullmatch(r"\d{4}", d["projcell"]) or not re.fullmatch(r"\d{1,3}", d["subcell"]):
            raise ProductError("Unexpected Pan-STARRS skycell.")
        pc, sc = d["projcell"], d["subcell"].zfill(3)
        name = f"rings.v3.skycell.{pc}.{sc}.stk.{filt}.unconv.fits"
        path = f"/rings.v3.skycell/{pc}/{sc}/{name}"
        if d["filename"] != path or d["shortname"] != name:
            raise ProductError("Unexpected Pan-STARRS archive path.")
        out.append({"url": PS1 + "/cgi-bin/fitscut.cgi?" + urlencode(
            {**pos, "size": 120, "format": "fits", "red": path}, safe="/"), "product_id": name})
    return out


def _inspect(wire: bytes, ra: float, dec: float, is_ir: bool, filt: str, expected_zp: float | None, include_native_pixels: bool = False) -> dict:
    body = wire
    if body[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=io.BytesIO(body)) as stream:
            body = stream.read(DECODED_CAP + 1)
    if not body.startswith(b"SIMPLE  =") or len(body) > DECODED_CAP or len(body) % 2880:
        raise ProductError("Invalid or oversized FITS response.")
    # Check image metadata before accessing an array; do not open extensions.
    with fits.open(io.BytesIO(body), memmap=False, lazy_load_hdus=True) as hdus:
        im = hdus[0]
        h = im.header
        nx, ny = h.get("NAXIS1"), h.get("NAXIS2")
        if (h.get("NAXIS") != 2 or not isinstance(nx, int) or not isinstance(ny, int)
                or not 5 <= nx <= 1024 or not 5 <= ny <= 1024 or nx * ny > 524_288
                or h.get("BITPIX") not in (16, 32, -32, -64)):
            raise ProductError("FITS image exceeds the allowed two-dimensional profile.")
        if h.get("BOFFSET") is not None or h.get("BSOFTEN") is not None:
            raise ProductError("Nonlinear image encoding is not supported in this cutout route.")
        actual = str(h.get("FILTER" if is_ir else "FPA.FILTER", "")).strip().lower().split(".")[0]
        zp_key = "MAGZP" if is_ir else "FPA.ZP"
        zp = h.get(zp_key)
        if (actual != filt or not isinstance(zp, (int, float)) or not 0 < zp < 40
                or expected_zp is not None and (not math.isfinite(expected_zp) or abs(zp - expected_zp) > 0.002)):
            raise ProductError("Could not verify the FITS filter and photometric zero point.")
        w = WCS(h, naxis=2).celestial
        if not w.has_celestial:
            raise ProductError("No usable celestial WCS.")
        x, y = (float(i) for i in w.world_to_pixel(SkyCoord(ra, dec, unit="deg", frame="icrs")))
        if not all(math.isfinite(i) for i in (x, y)):
            raise ProductError("Nonfinite target location in the FITS image.")
        ix, iy = round(x), round(y)
        if not (2 <= ix < nx - 2 and 2 <= iy < ny - 2):
            raise ProductError("Requested sky pointing is outside the usable FITS footprint.")
        back = w.pixel_to_world(x, y).icrs
        err = float(back.separation(SkyCoord(ra * u.deg, dec * u.deg, frame="icrs")).arcsec)
        if not math.isfinite(err) or err > 0.01:
            raise ProductError("FITS WCS did not round-trip the requested pointing.")
        scale = [float(i.to_value(u.arcsec)) for i in w.proj_plane_pixel_scales()]
        if not all(math.isfinite(i) and 0.05 < i < 5 for i in scale):
            raise ProductError("Unexpected FITS pixel scale.")
        image = im.data
        normalized = np.array(image, dtype=">f8", order="C")
        normalized[~np.isfinite(normalized)] = np.nan
        science_sha256 = hashlib.sha256(normalized.tobytes(order="C")).hexdigest()
        pixels = image[iy-2:iy+3, ix-2:ix+3]
        finite = int(np.count_nonzero(np.isfinite(pixels)))
        if not np.isfinite(pixels[2, 2]) or finite < 20:
            raise ProductError("Insufficient real pixels at this pointing.")
        sample = {}
        if include_native_pixels:
            sample = {"native_5x5": {
                "center_xy_zero_indexed": [ix, iy],
                "first_xy_zero_indexed": [ix-2, iy-2],
                "order": "increasing native row y, then column x; not a north-up display",
                "values_yx": [[float(v) if np.isfinite(v) else None for v in row] for row in pixels],
            }}
        return {**sample, "shape_yx": [ny, nx], "target_pixel_xy_zero_indexed": [x, y],
                "roundtrip_error_arcsec": err, "native_pixel_scale_arcsec_xy": scale,
                "native_pixel_unit": "DN" if is_ir else "linear PS1 stack units",
                "header_bunit": str(h.get("BUNIT")) if h.get("BUNIT") is not None else None,
                "finite_pixels_local_5x5": finite, "zero_point_keyword": zp_key, "magnitude_zero_point": float(zp),
                "magnitude_system": "Vega" if is_ir else "PS1 AB-like",
                "fits_sha256": hashlib.sha256(body).hexdigest(), "asset_sha256": hashlib.sha256(wire).hexdigest(),
                "science_array_sha256": science_sha256,
                "science_array_digest_format": "native y,x order; row-major big-endian IEEE754 float64; nonfinite encoded as canonical NaN",
                "wire_bytes": len(wire)}


def get_calibrated_sky_image(ra_deg: float, dec_deg: float, band: BANDS, include_native_pixels: bool = False) -> dict[str, Any]:
    """Inspect a real photometrically calibrated optical/NIR FITS at an ICRS pointing. Returns link, WCS, calibration and checksums; optionally 5×5 native archive pixels, not a preview or derived flux."""
    if not (math.isfinite(ra_deg) and math.isfinite(dec_deg) and 0 <= ra_deg < 360 and -90 <= dec_deg <= 90):
        return result("invalid_request", results=[], message="Provide finite ICRS coordinates, with RA in [0, 360) and Dec in [-90, 90].")
    if band not in {"ps1_g", "ps1_r", "ps1_i", "ps1_z", "ps1_y", "2mass_j", "2mass_h", "2mass_ks"}:
        return result("invalid_request", results=[], message="Select an implemented PS1 or 2MASS band.")
    is_ir = band.startswith("2mass_")
    filt = band.split("_")[1][0]
    source = "irsa" if is_ir else "mast"
    if not is_ir and dec_deg < -30:
        return result("empty", source=source, results=[], message="Pointing is outside PS1's nominal survey footprint.")
    if not LIMIT.acquire(timeout=2):
        return result("server_busy", source=source, results=[])
    try:
        candidates = (_atlas_rows if is_ir else _ps1_rows)(ra_deg, dec_deg, filt)
        if not candidates:
            return result("empty", source=source, results=[], band=band)
        failures = Counter()
        for row in candidates[:2]:
            try:
                raw = http_bytes(row["url"], cap=WIRE_CAP)
                info = _inspect(raw, ra_deg, dec_deg, is_ir, filt, row.get("catalogue_zero_point"), include_native_pixels)
                doc = IRSA_DOC if is_ir else PS1_DOC
                native_key = f"sky_image/{row['product_id']}/{ra_deg:.8f}/{dec_deg:.8f}"
                item = {"band": band, "source": source, "product_id": row["product_id"], "source_url": row["url"],
                        "documentation": doc, "icrs_deg": [ra_deg, dec_deg], "access": "anonymous archive read",
                        "provider_route": "2mass_all_sky_atlas" if is_ir else "panstarrs_stack_cutout",
                        "rights_scope": "Public calibrated 2MASS All-Sky Atlas only" if is_ir else "Published PS1 survey stack cutouts only",
                        "use_policy": IRSA_FAQ if is_ir else MAST_USE,
                        "release_and_acknowledgment": IRSA_RELEASE if is_ir else PS1_RELEASE,
                        "publication_doi": "10.1086/498708" if is_ir else "10.48550/arXiv.1612.05560",
                        "credit": ("2MASS/University of Massachusetts/IPAC-Caltech/NASA/NSF"
                                   if is_ir else "Pan-STARRS1 Surveys, PS1 Science Consortium, and STScI/MAST"),
                        "reuse": ("Acknowledge the named public survey and reference. Raw FITS remain with the provider. "
                                  "No archive-wide claim, or application to other products, proprietary mission data or Digitized Sky Survey images."),
                        "data_kind": "original_atlas" if is_ir else "archive_generated_science_cutout",
                        "wavelength_regime": "near-infrared" if is_ir else "optical", **info}
                item["record_id"] = remember(source, native_key, {k:v for k,v in item.items() if k != "native_5x5"})
                return result(source=source, results=[item], astropy_version=astropy.__version__,
                              warnings=[
                                  "WCS co-pointing is not image registration, PSF matching, or permission to compare raw pixel values.",
                                  "The 2MASS zero point applies to positive integrated background-subtracted DN; adjacent Atlas pixels are correlated."
                                  if is_ir else "PS1 stack background subtraction can remove real extended emission, especially in M31. Do not use these stacks for integrated galaxy photometry.",
                              ], **({} if is_ir else {"extended_emission_caveat": PS1_CAVEAT}))
            except UpstreamError as exc:
                failures[exc.status] += 1
            except (ValueError, OSError, TypeError, EOFError, ArithmeticError):
                failures["science_validation_failed"] += 1
        return result("no_verified_product", source=source, results=[], band=band, failure_counts=dict(failures),
                      message="No usable science image passed checks in the bounded set of candidates.")
    except UpstreamError as exc:
        return upstream_result(exc, source)
    except (ValueError, ET.ParseError, DefusedXmlException):
        return result("unexpected_response", source=source, results=[], message="The archive did not return an accepted catalogue schema.")
    finally:
        LIMIT.release()


def register(mcp):
    mcp.tool(structured_output=True)(get_calibrated_sky_image)
