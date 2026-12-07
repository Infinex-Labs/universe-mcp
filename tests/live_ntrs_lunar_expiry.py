"""Opt-in, approximately five-minute public NTRS PDF and upstream expiry check.

No account, credentials, stored URL, or output containing a redirect query.
Only NASA-SP-214 is in scope, and the URL is held in memory for the test.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from defusedxml.ElementTree import fromstring

ID = "19700000726"
ORIGIN = "https://ntrs.nasa.gov"
PATH = f"/api/citations/{ID}/downloads/{ID}.pdf"
STORAGE = "sti-public.s3.us-gov-west-1.amazonaws.com"
CAP = 34_000_000
HEADERS = {"User-Agent": "UniverseMCP/0.3", "Cache-Control": "no-cache, no-store",
           "Pragma": "no-cache", "Accept-Encoding": "identity"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(url, extra=None):
    return build_opener(NoRedirect()).open(Request(url, headers={**HEADERS, **(extra or {})}), timeout=25)


def public_record():
    with request(f"{ORIGIN}/api/citations/{ID}", {"Accept": "application/json"}) as response:
        blob = response.read(500_001)
    assert len(blob) <= 500_000
    record = json.loads(blob)
    assert str(record["id"]) == ID and "NASA-SP-214" in record["otherReportNumbers"]
    assert record["distribution"] == "PUBLIC" and record["disseminated"] == "DOCUMENT_AND_METADATA"
    assert record["copyright"]["determinationType"] == "GOV_PUBLIC_USE_PERMITTED"
    assert record["copyright"]["containsThirdPartyMaterial"] is False
    matches = [x for x in record["downloads"] if x["links"]["original"] == PATH]
    assert len(matches) == 1 and matches[0]["mimetype"] == "application/pdf" and matches[0]["draft"] is False


def original_location():
    try:
        with request(ORIGIN + PATH):
            raise AssertionError("NTRS no longer has the expected redirect transport")
    except HTTPError as error:
        with error:
            assert error.code in (302, 303, 307)
            url = error.headers["Location"]
    parsed = urlsplit(url)
    assert parsed.scheme == "https" and parsed.netloc == STORAGE and not parsed.fragment
    assert re.fullmatch(r"(?:/[A-Za-z0-9_.-]+)*/" + ID + r"\.pdf", parsed.path)
    assert all(part not in (".", "..") for part in parsed.path.split("/"))
    expiry, = parse_qs(parsed.query)["Expires"]
    assert re.fullmatch(r"[0-9]{10}", expiry)
    return url, int(expiry), parsed.path


def pdf_document(url):
    with request(url, {"Accept": "application/pdf"}) as response:
        assert response.status == 200 and response.headers.get_content_type() == "application/pdf"
        expected = int(response.headers["Content-Length"])
        assert 0 < expected <= CAP
        pdf = response.read(expected + 1)
    assert len(pdf) == expected and pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF")
    with TemporaryDirectory() as tmp:
        file = Path(tmp) / "ntrs.pdf"
        file.write_bytes(pdf)
        info = subprocess.check_output(["pdfinfo", str(file)], stderr=subprocess.DEVNULL, text=True, timeout=15)
        text = subprocess.check_output(["pdftotext", "-f", "1", "-l", "12", str(file), "-"],
                                       stderr=subprocess.DEVNULL, text=True, timeout=30)
    pages = int(re.search(r"(?m)^Pages:\s+(\d+)", info)[1])
    plain = " ".join(text.split()).upper()
    assert pages > 150 and re.search(r"NASA\s*SP\s*[-–—]?\s*214", plain)
    assert "PRELIMINARY SCIENCE REPORT" in plain and "LUNAR SAMPLES" in plain
    return pdf, pages


def denial(url):
    try:
        with request(url, {"Range": "bytes=0-15"}):
            raise AssertionError("Expected the original URL to be rejected after expiry")
    except HTTPError as error:
        with error:
            assert error.code == 403
            body = fromstring(error.read(32_001))
        code, message = body.findtext("Code"), body.findtext("Message")
        assert code == "ExpiredToken" or (code == "AccessDenied" and message == "Request has expired")
        return code


def matching_range(url, pdf):
    with request(url, {"Range": "bytes=0-15"}) as response:
        assert response.status == 206 and response.headers.get("Content-Range") == f"bytes 0-15/{len(pdf)}"
        assert response.read(17) == pdf[:16]


def main():
    public_record()
    locator, expiry, path = original_location()
    assert 20 < expiry - time.time() <= 370
    pdf, pages = pdf_document(locator)
    assert time.time() < expiry
    # Use the exact same range before expiry, after expiry and as a fresh control.
    matching_range(locator, pdf)
    print(json.dumps({"stage": "before_expiry", "status": 206, "bytes": len(pdf), "pages": pages,
                      "sha256": hashlib.sha256(pdf).hexdigest(), "expires_unix": expiry}), flush=True)
    time.sleep(max(0, expiry + 5 - time.time()))
    code = denial(locator)
    fresh, fresh_expiry, fresh_path = original_location()
    assert fresh != locator and fresh_path == path and fresh_expiry > time.time() + 20
    matching_range(fresh, pdf)
    print(json.dumps({"stage": "expiry_verified", "expired_status": 403, "expired_code": code,
                      "fresh_status": 206, "same_object": True}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Never print exception contents: HTTP/URL errors may contain the redirect.
        trace = error.__traceback__
        while trace and trace.tb_next:
            trace = trace.tb_next
        print(f"NTRS check failed: {type(error).__name__}, line {trace.tb_lineno if trace else 'unknown'}", flush=True)
        raise SystemExit(1) from None
