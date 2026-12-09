"""Opt-in check of the named real ROSAT survey row over local stdio."""
import asyncio
import json
import math
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

NAME = "1RXS J004241.8+411535"


async def main():
    root = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE",
        "SSL_CERT_DIR", "UNIVERSE_DATA_DIR",
    }}
    args = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")],
                                 cwd=str(root), env=env)
    async with stdio_client(args) as (r, w), ClientSession(r, w) as client:
        await client.initialize()

        async def call(tool, kwargs):
            out = await asyncio.wait_for(client.call_tool(tool, kwargs), timeout=55)
            assert not out.isError, tool
            return out.structuredContent

        meta = await call("get_rosat_bright_source", {"source_id": NAME})
        assert meta["status"] == "success" and not meta["results"][0]["native_row_verified"]
        verified = await call("get_rosat_bright_source", {"source_id": NAME, "verify_native": True})
        assert verified["status"] == "success", verified
        row, = verified["results"]
        assert row["source_name"] == NAME and row["sass_source_number"] == "0031"
        assert row["native_row_verified"] and len(row["native_table_sha256"]) == 64
        assert row["exposure_s"] == 496 and row["dataset_id"] == "rassbsc"
        for key, value in (("ra_deg", 10.67417), ("dec_deg", 41.25972),
                           ("count_rate_ct_s", 0.9602), ("count_rate_error_ct_s", 0.04497)):
            assert math.isclose(row[key], value, abs_tol=1e-7, rel_tol=0)
        stored = await call("get_data_product", {"record_id": row["record_id"]})
        assert stored["record"]["native_table_sha256"] == row["native_table_sha256"]
        print(json.dumps({"source": NAME, "sass": row["sass_source_number"], "native_tdat_verified": True,
                          "sha256": row["native_table_sha256"], "exposure_s": row["exposure_s"]}))


if __name__ == "__main__":
    asyncio.run(main())
