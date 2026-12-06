"""Read bounded native rows from NASA LAMBDA's published WMAP DR5 ILC map."""
from __future__ import annotations

import hashlib
import math
import struct
from typing import Any

from astropy.io.fits import Header

from core import UpstreamError, public_byte_range, remember, result, upstream_result

SOURCE = "nasa_lambda"
ROUTE = "wmap_dr5_ilc"
PRODUCT = "wmap_ilc_9yr_v5.fits"
PATH = "dr5/dfp/ilc/" + PRODUCT
URL = "https://lambda.gsfc.nasa.gov/data/map/" + PATH
MIRROR = "https://nasa-lambda.s3.us-east-1.amazonaws.com/wmap/" + PATH
PRODUCT_PAGE = "https://lambda.gsfc.nasa.gov/product/wmap/dr5/ilc_map_get.html"
SUPPLEMENT = "https://lambda.gsfc.nasa.gov/product/wmap/dr5/pub_papers/nineyear/supplement/WMAP_supplement.pdf#page=88"
CREDIT = "https://lambda.gsfc.nasa.gov/contact/"
PUBLIC_ACCESS = "https://lambda.gsfc.nasa.gov/product/aws/"
OPEN_DATA = "https://registry.opendata.aws/nasa-lambda/"
NSIDE = 512
PIXELS = 12 * NSIDE**2
BLOCK = 2880
DATA_OFFSET = BLOCK * 2
ROW = struct.Struct(">ff")
OBJECT_LENGTH = DATA_OFFSET + ((PIXELS * ROW.size + BLOCK - 1) // BLOCK) * BLOCK
SAMPLE_CAP = 32


def _header(block: bytes) -> Header:
    text = block.decode("ascii")
    cards = [text[i:i+80] for i in range(0, BLOCK, 80)]
    end = [i for i, value in enumerate(cards) if value == "END".ljust(80)]
    if len(end) != 1 or any(card.strip() for card in cards[end[0]+1:]):
        raise ValueError("Expected one FITS header in exactly one block.")
    return Header.fromstring(text)


def _validate_header(raw: bytes, total: int) -> None:
    if total != OBJECT_LENGTH or len(raw) != DATA_OFFSET or not raw.startswith(b"SIMPLE  ="):
        raise ValueError("Unexpected published map length or primary card.")
    primary, table = _header(raw[:BLOCK]), _header(raw[BLOCK:])
    grid = {"PIXTYPE": "HEALPIX", "ORDERING": "NESTED", "NSIDE": NSIDE, "FIRSTPIX": 0, "LASTPIX": PIXELS-1}
    if not all(primary.get(key) == expected for key, expected in {
        **grid, "SIMPLE": True, "BITPIX": 32, "NAXIS": 0, "EXTEND": True, "TELESCOP": "WMAP",
        "RELEASE": "DR5", "VERSION": "PASS 5", "SKYCOORD": "Galactic", "NPIX": PIXELS,
        "STOKES": "Intensity", "FREQ": "K-W bands combined",
    }.items()):
        raise ValueError("Unexpected WMAP primary metadata.")
    if not all(table.get(key) == expected for key, expected in {
        **grid, "XTENSION": "BINTABLE", "EXTNAME": "Archive Map Table", "BITPIX": 8, "NAXIS": 2,
        "NAXIS1": ROW.size, "NAXIS2": PIXELS, "PCOUNT": 0, "GCOUNT": 1, "TFIELDS": 2,
        "TTYPE1": "TEMPERATURE", "TFORM1": "E", "TUNIT1": "mK, thermodynamic",
        "TTYPE2": "N_OBS", "TFORM2": "E", "TUNIT2": "counts",
    }.items()):
        raise ValueError("Unexpected WMAP native table layout.")
    if any(key in table for key in ("TSCAL1", "TSCAL2", "TZERO1", "TZERO2", "TNULL1", "TNULL2", "TDIM1", "TDIM2")):
        raise ValueError("Unexpected native column transform.")


def get_wmap_ilc_sample(pixel_start: int, pixel_count: int = 8) -> dict[str, Any]:
    """Sample up to 32 consecutive zero-based Galactic HEALPix NESTED pixels of the WMAP nine-year ILC temperature map (NSIDE=512)."""
    if (type(pixel_start) is not int or type(pixel_count) is not int or not 1 <= pixel_count <= SAMPLE_CAP or
            not 0 <= pixel_start <= PIXELS - pixel_count):
        return result("invalid_request", source=SOURCE, results=[],
                      message="Use 1–32 consecutive native pixel indices between 0 and 3145727.")
    start = DATA_OFFSET + pixel_start * ROW.size
    requested = pixel_count * ROW.size
    try:
        header, total = public_byte_range(URL, 0, DATA_OFFSET, timeout=18)
        _validate_header(header, total)
        raw, row_total = public_byte_range(URL, start, requested, timeout=18)
        if total != row_total or len(raw) != requested:
            raise ValueError("Map size changed or range was incomplete.")
        rows = []
        for i, (temperature, nobs) in enumerate(ROW.iter_unpack(raw)):
            if not math.isfinite(temperature) or temperature <= -1e29 or nobs != 1.0:
                raise ValueError("Unseen/malformed native row or unexpected N_OBS placeholder.")
            rows.append({"pixel_index": pixel_start+i, "temperature_mk_thermodynamic": temperature})
        metadata = {
            "source": SOURCE, "provider_route": ROUTE, "product_id": PRODUCT, "source_url": URL,
            "archive_mirror_url": MIRROR, "product_documentation": PRODUCT_PAGE,
            "scientific_supplement": SUPPLEMENT, "release": "WMAP DR5 / 9-year ILC / PASS 5",
            "publication_doi": "10.1088/0067-0049/208/2/20",
            "credit": "NASA WMAP Science Team; NASA GSFC HEASARC/LAMBDA",
            "use_policy": PUBLIC_ACCESS, "mirror_use_policy": OPEN_DATA, "acknowledgment_reference": CREDIT,
            "rights": "Official public NASA LAMBDA WMAP release; cite and acknowledge the original archive and team. No raw file rehosting.",
            "data_kind": "derived_cmb_temperature_anisotropy_map",
            "sky_frame": "Galactic", "pixelization": "HEALPix", "ordering": "NESTED", "nside": NSIDE,
            "total_pixels": PIXELS, "temperature_unit": "mK, thermodynamic",
            "nominal_smoothed_resolution_deg": 1.0, "asset_bytes": total,
            "header_sha256": hashlib.sha256(header).hexdigest(),
            "native_count_column": {"name": "N_OBS", "role": "placeholder, not a measurement count"},
        }
        metadata["record_id"] = remember(SOURCE, PRODUCT, metadata)
        return result("success", source=SOURCE, results=[{
            **metadata, "sample_offset_bytes": start, "sample_size_bytes": len(raw),
            "sample_sha256": hashlib.sha256(raw).hexdigest(), "sampled_pixels": rows,
        }], warnings=[
            "Values are derived CMB temperature anisotropy, not absolute sky temperature or individual band measurements.",
            "Native pixels are more finely spaced than the smoothed resolution. Small-scale foreground and bias corrections limit scientific use; see the WMAP supplement especially below roughly 10 degrees.",
            "This is a native row sample. It is not a coordinate lookup, independent-pixel photometry, or a full-file checksum.",
        ])
    except UpstreamError as exc:
        return upstream_result(exc, SOURCE)
    except (ValueError, TypeError, KeyError, struct.error):
        return result("unexpected_response", source=SOURCE, results=[],
                      message="The pinned WMAP FITS product did not match the expected native ILC table or range.")


def register(mcp):
    mcp.tool(structured_output=True)(get_wmap_ilc_sample)
