"""Opt-in checks for the two published IC40 original event files.

Public Dataverse download redirects are used only in memory. No event
rows, object URLs or other redirect parameters are printed or retained.
"""
import asyncio
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ORIGIN = "https://dataverse.harvard.edu"
STORAGE = "dvn-cloud-iqss.s3.amazonaws.com"
FIELDS = ("MJD[days]", "log10(E/GeV)", "AngErr[deg]", "RA[deg]", "Dec[deg]", "Azimuth[deg]", "Zenith[deg]")
RELEASES = {
    "dr2": ("MMIIZA", "3.1", 13597946, 4834042, "41524be76468a445266c295494d2fcc48319b0c7d75cf3ef959d49f25e716cf0"),
    "point_source_2008_2018": ("VKL316", "2.0", 10218360, 3763900, "23d633925cb22cccb9530376b1de51ccd3fa2696fc49c1955bc8a9dafef035a0"),
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_original(file_id, expected):
    assert file_id in {v[2] for v in RELEASES.values()}
    opener = build_opener(NoRedirect())
    headers = {"User-Agent": "UniverseMCP/0.3", "Accept-Encoding": "identity"}
    try:
        with opener.open(Request(f"{ORIGIN}/api/access/datafile/{file_id}?format=original",
                                 headers=headers), timeout=20):
            raise AssertionError("Expected the published original-file redirect; no bytes read")
    except HTTPError as error:
        with error:
            assert error.code == 303
            locator = error.headers["Location"]
    dest = urlsplit(locator)
    assert dest.scheme == "https" and dest.netloc == STORAGE and not dest.fragment
    assert re.fullmatch(r"/[A-Za-z0-9_.%:/-]+", dest.path)
    assert not any(s in (".", "..") for s in dest.path.split("/"))
    with opener.open(Request(locator, headers=headers), timeout=25) as response:
        assert response.status == 200 and int(response.headers["Content-Length"]) == expected
        assert response.headers.get_content_type() in ("text/csv", "text/comma-separated-values")
        raw = response.read(expected + 1)
    assert len(raw) == expected
    return raw


def parse(raw, modern):
    lines = raw.decode("ascii").splitlines()
    names = tuple(lines[0].split())
    assert names == ("#",) + (("run", "event", "subevent") if modern else ()) + FIELDS
    rows = []
    actual_columns = len(names) - 1
    for line in lines[1:]:
        fields = line.split()
        assert len(fields) == actual_columns
        if modern:
            assert all(v.isdecimal() for v in fields[:3])
        vals = tuple(Decimal(v) for v in fields[-7:])
        assert all(v.is_finite() for v in vals)
        mjd, log_e, err, ra, dec, azi, zen = vals
        assert 54500 < mjd < 55000 and -1 <= log_e <= 11 and 0 <= err <= 180
        assert 0 <= ra <= 360 and -90 <= dec <= 90 and 0 <= azi <= 360 and 0 <= zen <= 180
        rows.append(vals)
    assert len(rows) == 36900
    return rows


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    proc = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")], cwd=str(root), env=env)
    async with stdio_client(proc) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        for release, (doi, version, file_id, size, sha) in RELEASES.items():
            reply = await asyncio.wait_for(session.call_tool("search_particle_observations", {"release": release}), 30)
            assert not reply.isError and reply.structuredContent["status"] == "success"
            row, = reply.structuredContent["results"]
            assert row["product_id"] == "doi:10.7910/DVN/" + doi
            assert row["release_version"] == version and row["licence"] == "CC0-1.0"
            file = row["event_file"]
            assert file["file_id"] == file_id and file["original_size"] == size and file["directory"] == "events"
            assert file["original_filename"] == "IC40_exp.csv" and file["original_verified"] is False
            assert file["verified_snapshot"]["sha256"] == sha

    captured = {}
    for release, (_, version, file_id, size, sha) in RELEASES.items():
        raw = fetch_original(file_id, size)
        assert hashlib.sha256(raw).hexdigest() == sha
        captured[release] = parse(raw, release == "dr2")
        print(json.dumps({"release": release, "version": version, "file_id": file_id,
                          "bytes": size, "sha256": sha, "rows": len(captured[release])}), flush=True)
    print(json.dumps({"exact_shared_scientific_rows": len(set(captured["dr2"]) & set(captured["point_source_2008_2018"]))}))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as error:
        trace = error.__traceback__
        while trace and trace.tb_next:
            trace = trace.tb_next
        print(f"IceCube check failed: {type(error).__name__}, line {trace.tb_lineno if trace else 'unknown'}", flush=True)
        raise SystemExit(1) from None
