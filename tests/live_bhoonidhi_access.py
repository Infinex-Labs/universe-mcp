"""Opt-in anonymous Bhoonidhi catalogue access-boundary check."""
import asyncio
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SOURCE = "isro_bhoonidhi"
API = "https://bhoonidhi-api.nrsc.gov.in/data/search"
GUIDE = "https://bhoonidhi.nrsc.gov.in/bhoonidhi-api/index.html"
PORTAL = "https://bhoonidhi.nrsc.gov.in/bhoonidhi/home.html"
TERMS = "https://bhoonidhi.nrsc.gov.in/bhoonidhi/htmls/TnC.html"


async def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    from verify import NoRedirect

    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}}
    proc = StdioServerParameters(command=sys.executable, args=[str(root / "server.py")], cwd=str(root), env=env)
    async with stdio_client(proc) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        for operation in ("search", "download"):
            args = {"source": SOURCE, "operation": operation}
            reply = await asyncio.wait_for(session.call_tool("get_archive_access", args), timeout=12)
            assert not reply.isError
            result = reply.structuredContent
            assert result["status"] == "sign_in_required" and result["route"] == "stac_api"
            assert result["portal_url"] == PORTAL and result["terms_url"] == TERMS
            assert GUIDE in result.values()

    query = {"collections": ["EOS-06_OCM-LAC_L1C"], "limit": 1,
             "bbox": [74.0, 15.0, 74.1, 15.1],
             "datetime": "2025-01-01T00:00:00Z/2025-01-01T23:59:59Z"}
    request = Request(API, data=json.dumps(query).encode(),
                      headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=20):
            raise AssertionError("Expected the documented anonymous search denial; no bytes read")
    except HTTPError as error:
        with error:
            assert error.code == 401
            raw = error.read(4097)
            assert len(raw) <= 4096
            body = json.loads(raw)
        assert body["ErrorCode"] == "401" and body["Description"] == "UNAUTHORIZED"
        assert "invalid session" in body["Action"].casefold()
    print("Bhoonidhi: MCP preflight and observed 401 for the credential-free catalogue request. No data rows read.")


if __name__ == "__main__":
    asyncio.run(main())
