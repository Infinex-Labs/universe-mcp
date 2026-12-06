"""Use the SDK HTTP client against the application's real ASGI transport in-process."""
import asyncio
import io
import json
import os
import tempfile
import time
from urllib.error import HTTPError
from unittest.mock import patch
import sys
from pathlib import Path
import httpx
from mcp import ClientSession, McpError
from pydantic import AnyUrl
from mcp.client.streamable_http import streamable_http_client

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import mcp

class Response(io.BytesIO):
    status = 200


async def test_provider_faults(session):
    # Exercise transport, router and real bounded HTTP/error mapping; only the
    # remote provider response is substituted. No outbound request is made.
    endpoint = "https://api.datacite.org/dois"
    for index, (fault, expected) in enumerate([
        (401, "credential_required"), (403, "access_denied"), (429, "rate_limited"),
        (503, "upstream_unavailable"), (b"<html>unavailable</html>", "unexpected_response"),
        (b'{"data":[]}', "empty"), (b"x" * 1_500_001, "response_over_byte_cap"),
    ]):
        with patch("core.build_opener") as create:
            opening = create.return_value.open
            if isinstance(fault, int):
                opening.side_effect = HTTPError(endpoint, fault, "fixture", None, None)
            else:
                opening.return_value = Response(fault)
            reply = await session.call_tool("find_paper_datasets", {"paper_doi": f"10.1000/fixture-{index}"})
            assert not reply.isError, reply
            output = reply.structuredContent
            assert output["status"] == expected and output["results"] == [], output
            req = opening.call_args.args[0]
            assert req.full_url.startswith(endpoint+"?"), req.full_url
            assert req.get_header("Authorization") is None
    absent = await session.call_tool("get_data_product", {"record_id": "unknown"})
    assert absent.structuredContent["status"] == "not_found"
    with tempfile.TemporaryDirectory(prefix="universe-artifact-expiry-") as root:
        path = Path(root)
        token = "0"*32
        (path/f"{token}.json").write_text('{"fixture":true}')
        (path/f"{token}.artifact").write_bytes(b"fixture")
        uri = AnyUrl(f"universe://artifacts/{token}")
        with patch("analysis_tools._artifact_root", return_value=path):
            active = await session.call_tool("get_analysis_manifest", {"analysis_id": token})
            assert active.structuredContent["status"] == "success"
            fresh = await session.read_resource(uri)
            assert fresh.contents
            expired = time.time()-86401
            for item in path.iterdir():
                os.utime(item, (expired, expired))
            stale = await session.call_tool("get_analysis_manifest", {"analysis_id": token})
            assert stale.structuredContent["status"] == "not_found"
            try:
                await session.read_resource(uri)
            except McpError:
                pass
            else:
                raise AssertionError("Expired artifact remained readable over MCP")
    print("Provider permission, rate-limit, outage, malformed, empty, oversize and local artifact expiry cases: pass (local ASGI)")


async def test_cdo_transport(session):
    import json
    token = "fixture-transport-token-12345"
    query = {"station":"GHCND:USW00094728","start":"2024-01-01","end":"2024-01-01",
             "datatypes":["TMAX","PRCP"]}
    with patch.dict(os.environ, {"UNIVERSE_NOAA_CDO_TOKEN": ""}), patch("core.build_opener") as opening:
        state = await session.call_tool("get_source_access", {"source":"noaa_ncei","route":"cdo_v2"})
        assert state.structuredContent["configuration_state"] == "missing"
        missing = await session.call_tool("search_noaa_cdo_daily", query)
        assert missing.structuredContent["status"] == "credential_required"
        opening.assert_not_called()
    data = json.dumps({"results": [{"station":query["station"],"date":"2024-01-01T00:00:00",
                                  "datatype":"PRCP","value":0.1,"attributes":token}]}).encode()
    with patch.dict(os.environ, {"UNIVERSE_NOAA_CDO_TOKEN": token}), patch("core.build_opener") as opening:
        opening.return_value.open.side_effect = [Response(data), Response(data)]
        state = await session.call_tool("get_source_access", {"source":"noaa_ncei","route":"cdo_v2"})
        assert state.structuredContent["configuration_state"] == "configured_unverified"
        for _ in range(2):  # authenticated responses must not hit the public-cache path
            reply = await session.call_tool("search_noaa_cdo_daily", query)
            assert not reply.isError and reply.structuredContent["status"] == "success"
            assert reply.structuredContent["results"][0]["units"] == "mm"
            assert token not in json.dumps(reply.structuredContent)
        requests = opening.return_value.open.call_args_list
        assert len(requests) == 2
        for request in requests:
            req = request.args[0]
            assert req.get_header("Token") == token and token not in req.full_url
            assert "datatypeid=TMAX&datatypeid=PRCP" in req.full_url
    print("NOAA CDO missing-key and authenticated routes: pass (synthetic token and response, local ASGI)")


async def test_usgs_transport(session):
    # End-to-end SDK -> ASGI -> typed adapter -> urllib request. Network is
    # replaced only at the opener; none of these synthetic values leave locally.
    from test_usgs_m2m import CONFIG, KEY, TOKEN, USER, envelope, page
    import usgs_m2m
    query = {"west":77.1,"south":28.6,"east":77.2,"north":28.7,"start":"2025-10-01","end":"2025-10-31"}
    route = {"source":"usgs_earthexplorer", "route":"m2m"}
    env = dict(os.environ)
    for k in CONFIG:
        env.pop(k,None)
    with patch.dict(os.environ, env, clear=True), patch("core.build_opener") as create:
        state = await session.call_tool("get_source_access", route)
        assert state.structuredContent["configuration_state"] == "disabled_locally"
        disabled = await session.call_tool("search_usgs_m2m_landsat", query)
        assert disabled.structuredContent["status"] == "provider_not_enabled"
        os.environ[usgs_m2m.OP_ENV]="1"
        missing = await session.call_tool("search_usgs_m2m_landsat", query)
        assert missing.structuredContent["status"] == "credential_required"
        create.assert_not_called()
        os.environ.update(CONFIG)
        responses = iter([envelope(KEY), page(), envelope(),
                          envelope(KEY), envelope(error="AUTH_TOKEN_EXPIRED"), envelope()])
        calls = []
        def serve(req, **_):
            calls.append(req)
            return Response(json.dumps(next(responses)).encode())
        create.return_value.open.side_effect=serve
        for status in ("success", "session_rejected_or_expired"):
            out=await session.call_tool("search_usgs_m2m_landsat", query)
            assert not out.isError and out.structuredContent["status"]==status
            assert out.structuredContent["session_cleanup"]=="completed"
            assert all(x not in out.model_dump_json() for x in (USER,TOKEN,KEY))
        assert [r.full_url.removeprefix(usgs_m2m.BASE) for r in calls] == [
            "login-token","scene-search","logout","login-token","scene-search","logout"]
        for login, search, logout in (calls[:3],calls[3:]):
            assert json.loads(login.data)=={"username":USER,"token":TOKEN}
            assert login.get_header("X-auth-token") is None
            assert search.get_header("X-auth-token")==logout.get_header("X-auth-token")==KEY
            assert TOKEN not in search.data.decode()
    print("USGS M2M SDK/ASGI opt-in, uncached login, expiry, logout and redaction: pass (synthetic, no provider calls)")


async def main():
    app = mcp.streamable_http_app()
    async with mcp.session_manager.run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://127.0.0.1:8000") as client:
            async with streamable_http_client("http://127.0.0.1:8000/mcp",http_client=client) as (r,w,_):
                async with ClientSession(r,w) as session:
                    await session.initialize()
                    names={tool.name for tool in (await session.list_tools()).tools}
                    assert "get_source_status" in names
                    result=await session.call_tool("get_source_status",{"source":"earth_search"})
                    assert not result.isError and result.structuredContent
                    assert result.structuredContent.get("result",result.structuredContent)["source"]=="earth_search"
                    gate=await session.call_tool("get_source_access",{"source":"nasa_ads","operation":"search"})
                    assert gate.structuredContent.get("result",gate.structuredContent)["status"]=="rights_restricted"
                    await test_provider_faults(session)
                    await test_cdo_transport(session)
                    await test_usgs_transport(session)
                    print("Streamable HTTP handshake, tool calls and rights gate: pass (local ASGI)")
if __name__=="__main__":
    asyncio.run(main())
