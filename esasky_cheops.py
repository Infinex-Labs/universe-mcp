"""Verify one public ESA-linked CHEOPS science product, without serving its data."""
import csv
import hashlib
import io
from typing import Any

from astropy.io import fits

from core import UpstreamError, http_bytes, result, upstream_result

PORTAL = "https://sky.esa.int/"
TAP = "https://sky.esa.int/esasky-tap/tap/sync"
RIGHTS = "https://www.cosmos.esa.int/web/cheops-guest-observers-programme/publication-guidelines"
ASSET = ("https://skies.esac.esa.int/CheopsData/Lightcurves/"
         "CH_PR100016_TG013701_TU2021-07-27T11-09-49_SCI_COR_Lightcurve-DEFAULT_V0300.fits")
ASSET_BYTES = 135360
ASSET_SHA = "4c3b6f1c34fddbfc5b4aa7a68cf37424005d75500ad7e5f7e8b22880a4e4dbae"
FIELDS = ["obs_id", "targname", "v_start_u", "v_stop_u", "sci_cor_lc_opt_link"]
ROW = ["1546059", "HD_209458", "2021-07-27T11:09:31.778224",
       "2021-07-27T22:09:53.690285", ASSET]
QUERY = ("SELECT TOP 1 obs_id,targname,v_start_u,v_stop_u,sci_cor_lc_opt_link "
         "FROM observations.mv_cheops_obs_fdw WHERE obs_id=1546059")


def get_esasky_cheops_sample() -> dict[str, Any]:
    """Verify one ESASky CHEOPS record and its public FITS identity. No photometry is returned."""
    source = "esasky"
    try:
        raw = http_bytes(TAP, params={"REQUEST": "doQuery", "LANG": "ADQL",
                                     "FORMAT": "csv", "QUERY": QUERY},
                         headers={"Accept": "text/csv"}, cap=8192, timeout=20)
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
        if next(reader, None) != FIELDS or next(reader, None) != ROW or next(reader, None) is not None:
            raise UpstreamError("unexpected_response", 200)
        # Use the pinned URL, never a URL supplied by a server response or a caller.
        asset = http_bytes(ASSET, headers={"Accept": "image/fits"}, cap=ASSET_BYTES, timeout=20)
        digest = hashlib.sha256(asset).hexdigest()
        if len(asset) != ASSET_BYTES or digest != ASSET_SHA or not asset.startswith(b"SIMPLE  ="):
            raise UpstreamError("unexpected_response", 200)
        with fits.open(io.BytesIO(asset), memmap=False) as hdus:
            header = hdus["SCI_COR_Lightcurve"].header
            if (header.get("OBSID"), header.get("TARGNAME"), header.get("TELESCOP"),
                    header.get("NAXIS2")) != (1546059, "HD_209458", "CHEOPS", 830):
                raise UpstreamError("unexpected_response", 200)
        return result("success", source=source, results=[{
            "observation_id": ROW[0], "target": ROW[1],
            "start_utc": ROW[2] + "Z", "end_utc": ROW[3] + "Z",
            "source_url": PORTAL, "tap_url": TAP, "asset_url": ASSET,
            "asset_sha256": digest, "asset_bytes": ASSET_BYTES, "lightcurve_rows": 830,
            "attribution": "ESA ESASky and the CHEOPS mission/consortium",
            "acknowledgement_url": RIGHTS,
        }], warnings=["One published science product; no full light curve is returned and no redistribution rights are inferred."])
    except UpstreamError as exc:
        return upstream_result(exc, source)
    except (ValueError, OSError, KeyError, csv.Error):
        return upstream_result(UpstreamError("unexpected_response", 200), source)
