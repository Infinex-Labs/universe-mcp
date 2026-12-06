"""Read-only verification of fixed, locally reviewed URLs from registry.tsv."""
import argparse
import csv
import json
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
MAX_BYTES = 3_000_000
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def read_registry(path=ROOT / "registry.tsv"):
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))
    assert len(rows) == len({r["id"] for r in rows})
    for r in rows:
        assert (r["probe_type"] in {"json", "xml", "csv", "jsonpost", "fits"}) == bool(r["url"]), r
        if r["url"]:
            p = urlsplit(r["url"])
            if p.scheme != "https" or not p.hostname or p.username or p.password or p.port not in (None, 443):
                raise ValueError(f"Invalid fixed upstream for {r['id']}")
            assert r["expect"], r
    return rows

def match(kind, body, expected):
    if kind == "fits":
        return body.startswith(expected.encode("ascii"))
    if kind in {"json", "jsonpost"}:
        path, sep, value = expected.partition("=")
        node = json.loads(body)
        for part in path.split("."):
            node = node[int(part)] if isinstance(node, list) else node[part]
        return str(node) == value if sep else bool(node) or type(node) in (int, float) and node == 0
    if kind == "xml":
        if b"<!ENTITY" in body.upper() or b"<!DOCTYPE" in body.upper():
            return False
        root = ET.fromstring(body)
        parts = expected.split("/")
        tag = lambda el: el.tag.rsplit("}", 1)[-1]
        return tag(root) == parts[0] and (len(parts) == 1 or any(tag(el)==parts[1] for el in root))
    if kind == "csv":
        rows = csv.reader(body.decode("utf-8-sig").splitlines())
        return expected in next(rows, []) and bool(next(rows, []))
    return False

def probe(row, timeout):
    out = {"id": row["id"], "checked_at": datetime.now(timezone.utc).isoformat(),
           "document": row["docs"], "stage": {"json":"structured_response","csv":"structured_response",
           "xml":"xml_response","jsonpost":"structured_response","fits":"asset_header_only"}.get(row["probe_type"]), "test_url": row["url"] or None,
           "access_hint": row["access"], "license_and_redistribution": "not_asserted"}
    if not row["url"]:
        return out | {"status": "credentials_not_configured" if row["access"] in ("key","account") else "manual_or_probe_pending"}
    try:
        opener = build_opener(NoRedirect())
        kind = row["probe_type"]
        headers = {"User-Agent": "UniverseMCPVerification/0.1",
                   "Accept": {"json":"application/json","jsonpost":"application/json",
                              "xml":"application/xml, text/xml, */*","csv":"text/csv, */*","fits":"*/*"}[kind]}
        payload = None
        if kind == "jsonpost":
            from urllib.parse import urlencode
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            payload = urlencode({"request":json.dumps({"service":"Mast.Caom.Cone",
                "params":{"ra":10.6847,"dec":41.269,"radius":0.02},"format":"json","pagesize":1,"page":1})}).encode()
        if row["id"] == "spdf":
            headers["Accept"] = "application/json"
        if kind == "fits":
            headers["Range"] = "bytes=0-2879"
        req = Request(row["url"], data=payload, headers=headers)
        with opener.open(req, timeout=timeout) as resp:
            cap = 9_000_000 if row["id"] == "nasa_gibs" else MAX_BYTES
            body = resp.read(2880 if kind == "fits" else cap + 1)
            out["http_status"] = resp.status
            out["content_type"] = resp.headers.get("Content-Type")
            out["bytes"] = len(body)
        if len(body) > cap:
            return out | {"status": "response_over_byte_cap"}
        try:
            result = match(row["probe_type"], body, row["expect"])
        except (ValueError, KeyError, TypeError, IndexError, ET.ParseError):
            result = False
        if result and row["id"] == "spdf":
            out["stage"] = "bounded_science_sample"
        if result and row["id"] == "sdo":
            out["stage"] = "preview_record_only"
        if result and row["id"] == "jaxa_gportal":
            out["stage"] = "service_metadata_only"
        if result and (row["probe_type"] == "xml" and row["expect"].lower().startswith("capabilities") or row["id"] == "esasky"):
            out["stage"] = "service_capabilities_only"
        return out | {"status": "response_verified" if result else "unexpected_response"}
    except HTTPError as exc:
        with exc:
            return out | {"http_status":exc.code, "status":({401:"auth_challenge",403:"access_denied",
                429:"rate_limited"}.get(exc.code, "redirect_not_followed" if 300 <= exc.code < 400 else "http_error"))}
    except (socket.timeout, TimeoutError):
        return out | {"status":"network_or_timeout","error_type":"TimeoutError"}
    except (URLError, OSError, ssl.SSLError) as exc:
        return out | {"status":"network_or_timeout","error_type":type(getattr(exc,"reason",None) or exc).__name__}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", action="append")
    p.add_argument("--timeout", type=float, default=12)
    p.add_argument("--workers", type=int, default=5)
    p.add_argument("--out", type=Path)
    ns=p.parse_args()
    rows=read_registry()
    if ns.source:
        unknown=set(ns.source)-{r["id"] for r in rows}
        if unknown: p.error("Unknown source(s): "+", ".join(sorted(unknown)))
        rows=[r for r in rows if r["id"] in ns.source]
    with ThreadPoolExecutor(max_workers=min(8,max(1,ns.workers))) as pool:
        records=list(pool.map(lambda row:probe(row,min(40,max(1,ns.timeout))),rows))
    data=json.dumps(records,indent=2)+"\n"
    if ns.out: ns.out.write_text(data,encoding="utf-8")
    else: print(data,end="")
if __name__=="__main__":
    main()
