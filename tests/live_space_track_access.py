"""Opt-in: verify a documented anonymous sign-in boundary, without reading orbit records."""
import asyncio
import json
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
PORTAL = "https://www.space-track.org/"
REGISTRATION = PORTAL + "auth/createAccount"
ISS_ONLY = PORTAL + "basicspacedata/query/class/gp/NORAD_CAT_ID/25544/limit/1/format/json"


async def main():
    sys.path.insert(0, str(ROOT))
    from verify import NoRedirect

    proc = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=str(ROOT))
    async with stdio_client(proc) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        for operation in ("search", "download"):
            reply = await asyncio.wait_for(session.call_tool("get_source_access", {
                "source": "space_track", "operation": operation}), timeout=12)
            assert not reply.isError
            result = reply.structuredContent
            assert result["status"] == "sign_in_required" and result["adapter_state"] == "policy_only"
            assert result["route"] == "registered_api" and result["portal_url"] == PORTAL
            assert result["registration_url"] == REGISTRATION
            assert "local_config_variable" not in result and "local_config_variables" not in result

    request = Request(ISS_ONLY, headers={"Accept": "application/json"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=20):
            raise AssertionError("Expected HTTP 401; no bytes read from successful response")
    except HTTPError as error:
        with error:
            assert error.code == 401
            raw = error.read(4097)
            assert len(raw) <= 4096
            assert "must be logged in" in json.loads(raw)["error"].casefold()
    print("Space-Track: MCP link-out and explicit HTTP 401 sign-in boundary verified; no rows read.")


if __name__ == "__main__":
    asyncio.run(main())
