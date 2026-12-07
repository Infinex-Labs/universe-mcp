"""Opt-in exact original NED catalogue measurement over local stdio; no payloads saved."""
import asyncio
import io
import json
import math
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from astropy.io.votable import parse_single_table
    from core import http_bytes

    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    process = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")], cwd=str(root), env=env)
    async with stdio_client(process) as (r, w), ClientSession(r, w) as c:
        await c.initialize()
        for limit in (5, 60):
            reply = await asyncio.wait_for(c.call_tool("get_ned_redshift_measurements", {
                "target": "MESSIER 031", "limit": limit,
            }), timeout=30)
            assert not reply.isError
            out = reply.structuredContent
            assert out["status"] == "success", out
            assert out["reference_frame"] == "heliocentric" and "Caltech/NASA" in out["acknowledgement"]
            if limit == 5:
                assert len(out["measurements"]) == 5 and out["truncated"]
                assert all(row["fiducial"] is None for row in out["measurements"])
            else:
                fiducial, = [row for row in out["measurements"] if row["fiducial"]]
                assert fiducial["bibcode"] == "2000UZC...C......0F"
                assert math.isclose(fiducial["heliocentric_z"], -0.000991, abs_tol=1e-10)
                assert math.isclose(fiducial["z_uncertainty"], 0.000003, abs_tol=1e-10)
                assert math.isclose(fiducial["cz_km_s"], -297.094325878, abs_tol=1e-6)
                assert math.isclose(fiducial["cz_uncertainty_km_s"], 0.899377374, abs_tol=1e-6)
                query = ("SELECT TOP 5 name,ra,dec,radial_velocity,radial_velocity_error FROM uzc "
                         "WHERE ra BETWEEN 10.679 AND 10.692 AND dec BETWEEN 41.264 AND 41.275")
                payload = await asyncio.to_thread(
                    http_bytes, "https://heasarc.gsfc.nasa.gov/xamin/vo/tap/sync",
                    params={"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "votable", "QUERY": query},
                    cap=48_000, timeout=20,
                )
                row, = parse_single_table(io.BytesIO(payload)).to_table()
                assert row["name"] == "UZC J004244.3+411608"
                assert row["radial_velocity"] == round(fiducial["cz_km_s"]) == -297
                assert row["radial_velocity_error"] == round(fiducial["cz_uncertainty_km_s"]) == 1
                print(json.dumps({"target": out["input_target"], "records": len(out["measurements"]),
                                  "truncated": out["truncated"], "fiducial": fiducial,
                                  "heasarc_uzc_match": str(row["name"])}))


if __name__ == "__main__":
    asyncio.run(main())
