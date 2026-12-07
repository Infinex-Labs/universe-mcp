"""Opt-in native SIMBAD row verification over stdio and a second official mirror."""
import asyncio
import csv
import io
import json
import math
import os
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

CFA = "https://simbad.cfa.harvard.edu/simbad/sim-tap/sync"
KNOWN = {"M1": ("795871", "M   1"), "M31": ("1575544", "M  31")}


async def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from core import NoRedirect, UA

    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    proc = StdioServerParameters(command=sys.executable, args=[str(root/"server.py")], cwd=str(root), env=env)
    results = {}
    async with stdio_client(proc) as (r, w), ClientSession(r, w) as c:
        await c.initialize()
        for target, (oid, canonical) in KNOWN.items():
            reply = await asyncio.wait_for(c.call_tool("get_object_details", {"name": target}), timeout=50)
            assert not reply.isError
            out = reply.structuredContent
            assert out["status"] == "success", out
            row, = out["results"]
            assert row["native_id"] == oid and row["designation"] == canonical and row["frame"] == "ICRS"
            assert row["attribution"]["database_licence"] == "ODbL-1.0"
            assert len(row["aliases"]) <= 24
            results[oid] = row

    query = "SELECT TOP 2 oid,main_id,ra,dec,coo_bibcode FROM basic WHERE oid IN (795871,1575544)"
    params = urlencode({"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "MAXREC": 2, "QUERY": query})
    url = CFA + "?" + params
    with build_opener(NoRedirect()).open(Request(url, headers={"User-Agent": UA, "Accept": "text/csv"}), timeout=20) as response:
        assert response.status == 200 and response.geturl() == url
        data = response.read(10_001)
    assert len(data) <= 10_000
    native = {row["oid"]: row for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig")))}
    assert native.keys() == results.keys()
    for oid, row in results.items():
        check = native[oid]
        assert check["main_id"] == row["designation"]
        assert row["attribution"]["coordinate_reference"]["bibcode"] == check["coo_bibcode"]
        for col in ("ra", "dec"):
            assert math.isclose(row[col+"_deg"], float(check[col]), rel_tol=0, abs_tol=1e-9)
        print(json.dumps({"native_id": oid, "designation": row["designation"],
                          "coordinate_bibcode": check["coo_bibcode"],
                          "queried_service": row["service_url"], "comparison_service": CFA}))


if __name__ == "__main__":
    asyncio.run(main())
