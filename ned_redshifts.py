"""Bounded anonymous NED heliocentric redshift measurements."""
import math
import re
from typing import Any
from urllib.parse import urlencode
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

from core import UpstreamError, http_bytes, result, upstream_result

URL = "https://ned.ipac.caltech.edu/NED::API/RedshiftsOfObject"
ACK = "https://ned.ipac.caltech.edu/Documents/Overview/Acknowledgments"
DOCS = "https://ned.ipac.caltech.edu/Docs::API/#page=6"
CAP = 48_000
FIELDS = (
    ("row", "int", None), ("z", "double", None), ("unc_z", "double", None),
    ("velocity", "double", "km/s"), ("velocity_unc", "double", "km/s"),
    ("z_technique", "char", None), ("z_method", "char", None),
    ("quality_flag", "char", None), ("bandpass", "char", None),
    ("reference", "char", None), ("fiducial", "boolean", None),
)
_NAME = re.compile(r"[\w .+'()/,:#&*−-]{1,100}")
_BIBCODE = re.compile(r"[0-9]{4}[A-Za-z0-9.&]{15}")


def _one(node, path):
    found = node.findall(path)
    if len(found) != 1:
        raise ValueError("Unexpected NED response structure")
    return found[0]


def _number(text, *, nonnegative=False):
    if text is None:
        return None
    val = float(text)
    if not math.isfinite(val) or (nonnegative and val < 0):
        raise ValueError("Nonphysical NED numeric field")
    return val


def _parse(raw, target, limit):
    if not 0 < len(raw) <= CAP:
        raise ValueError("Unbounded NED response")
    root = ET.fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    if root.tag.rsplit("}", 1)[-1] != "VOTABLE":
        raise ValueError("Expected NED VOTable")
    res = _one(root, "./{*}RESOURCE")
    if res.get("type") != "results":
        raise ValueError("Missing NED results")
    status = res.findall("./{*}PARAM[@name='QUERY_STATUS']")
    if len(status) == 1 and status[0].get("value") == "ERROR":
        if not res.findall("./{*}TABLE") and "Failed to resolve input object name (6)" in (
            status[0].findtext("./{*}DESCRIPTION") or ""
        ):
            return [], 0, "unresolved_target"
        raise ValueError("NED returned a query fault")
    tab = _one(res, "./{*}TABLE")
    if (tab.get("ID"), tab.get("name")) != ("redshifts", "RedshiftsOfObject"):
        raise ValueError("Unexpected NED catalogue")
    if tuple((x.get("ID"), x.get("datatype"), x.get("unit")) for x in tab.findall("./{*}FIELD")) != FIELDS:
        raise ValueError("Unexpected NED columns or units")
    query = _one(tab, "./{*}GROUP[@ID='QUERY']")
    if any(_one(query, "./{*}PARAM[@name='" + key + "']").get("value") != value
           for key, value in (("TARGET", target), ("MAXREC", str(limit)))):
        raise ValueError("NED returned the wrong query")
    response = _one(tab, "./{*}GROUP[@ID='RESPONSE']")
    if _one(response, "./{*}PARAM[@name='QUERY_STATUS']").get("value") != "OK":
        raise ValueError("NED query did not succeed")
    available = int(_one(response, "./{*}PARAM[@name='RECORDS_AVAILABLE']").get("value", ""))
    returned = int(_one(response, "./{*}PARAM[@name='RECORDS_RETURNED']").get("value", ""))
    data = _one(tab, "./{*}DATA")
    rows = list(_one(data, "./{*}TABLEDATA"))
    if len(list(data)) != 1 or not 0 <= returned == int(tab.get("nrows", "")) == len(rows) <= min(limit, available):
        raise ValueError("Inconsistent NED row counts")
    out = []
    for index, row in enumerate(rows, start=1):
        cells = list(row)
        if (row.tag.rsplit("}", 1)[-1] != "TR" or len(cells) != len(FIELDS)
                or any(c.tag.rsplit("}", 1)[-1] != "TD" or list(c) or c.attrib for c in cells)):
            raise ValueError("Unexpected NED table data")
        uid, z, unc, velocity, v_unc, tech, method, flag, band, ref, selected = [
            (c.text or "").strip() or None for c in cells
        ]
        if (uid != str(index) or not z or not ref or not _BIBCODE.fullmatch(ref)
                or selected not in (None, "1", "0", "T", "F", "true", "false")
                or any(len(s) > 120 or not s.isprintable() for s in (tech, method, flag, band) if s)):
            raise ValueError("Invalid NED measurement row")
        out.append(dict(row=index, heliocentric_z=_number(z), z_uncertainty=_number(unc, nonnegative=True),
                        cz_km_s=_number(velocity), cz_uncertainty_km_s=_number(v_unc, nonnegative=True),
                        technique_code=tech, method_code=method, quality_flag=flag, bandpass=band,
                        bibcode=ref, fiducial=None if selected is None else selected in ("1", "T", "true")))
    return out, available, None


def get_ned_redshift_measurements(target: str, limit: int = 10) -> dict[str, Any]:
    """Read original heliocentric redshift rows via NED for a named extragalactic object; not spectra."""
    target = target.strip()
    if not _NAME.fullmatch(target) or isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 60:
        return result("error", source="ned", code="invalid_request",
                      message="Use a short object name and limit from 1 to 60.")
    params = {"TARGET": target, "MAXREC": limit}
    try:
        rows, available, reason = _parse(http_bytes(URL, params=params, cap=CAP, timeout=20), target, limit)
    except UpstreamError as exc:
        return upstream_result(exc, "ned")
    except (ValueError, ParseError, DefusedXmlException, OverflowError):
        return result("error", source="ned", code="invalid_upstream_payload",
                      message="NED did not return a usable redshift table.")
    return result("success" if rows else "empty", source="ned", input_target=target, reason=reason,
                  source_url=URL + "?" + urlencode(params), reference_frame="heliocentric",
                  measurements=rows, total_at_provider=available, truncated=len(rows) < available,
                  acknowledgement="NASA/IPAC Extragalactic Database (Caltech/NASA); cite the original measurement bibcodes.",
                  acknowledgement_url=ACK, documentation_url=DOCS,
                  warnings=["cz is the apparent velocity c × z, not a distance or a peculiar-velocity estimate.",
                            "A missing uncertainty or fiducial flag is not zero or false. The fiducial row may be outside the limit.",
                            "Local, bounded research queries only. Copyright and reuse terms are not transferred."])


def register(mcp):
    mcp.tool(structured_output=True)(get_ned_redshift_measurements)
