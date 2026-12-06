"""Private staging preflight with synthetic RSA signer and two SDK clients; no real credentials."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from mcp import ClientSession, McpError
from mcp.client.streamable_http import streamable_http_client
from pydantic import AnyUrl

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stage_app import META_PATH, SCOPE, StageSettings, create_app
from server import mcp

RESOURCE = "https://universe.example.com/mcp"
ISSUER = "https://identity.example.com/oauth"
FIXTURE = [{"pl_name":"Fixture planet","sy_dist":1.25}]


async def main():
    key = generate_private_key(public_exponent=65537,key_size=2048)
    pem = key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    cfg = StageSettings.from_dict({"issuer":ISSUER,"resource":RESOURCE,"allowed_subjects":["alice","bob"],
                                   "public_keys":{"fixture":pem.decode()},"requests_per_minute":30})
    app = create_app(cfg)

    def token(sub, **updates):
        iat=int(time.time())
        payload={"iss":ISSUER,"aud":RESOURCE,"sub":sub,"scope":SCOPE,"iat":iat,"exp":iat+3*60}
        payload.update(updates)
        return jwt.encode(payload,key,algorithm="RS256",headers={"kid":"fixture","typ":"at+jwt"})

    def transport():
        return httpx.ASGITransport(app=app)

    with tempfile.TemporaryDirectory(prefix="universe-staging-fixture-") as root:
        p=Path(root)
        with patch("core.DATA_DIR",p),patch("analysis_tools.DATA_DIR",p),patch("server.http_json",return_value=FIXTURE):
            async with mcp.session_manager.run():
                async with httpx.AsyncClient(transport=transport()) as bare:
                    unauth = await bare.post(RESOURCE,json={})
                    assert unauth.status_code==401 and META_PATH in unauth.headers["www-authenticate"]
                    meta = await bare.get("https://universe.example.com"+META_PATH)
                    assert meta.status_code==200 and meta.json()["resource"]==RESOURCE
                    for t in (token("unlisted"),token("alice",aud="https://other.example.com/mcp"),
                              token("alice",exp=int(time.time())-1)):
                        denied=await bare.post(RESOURCE,json={},headers={"Authorization":"Bearer "+t})
                        assert denied.status_code==401
                    insufficient=await bare.post(RESOURCE,json={},headers={"Authorization":"Bearer "+token("alice",scope="other")})
                    assert insufficient.status_code==403 and 'error="insufficient_scope"' in insufficient.headers["www-authenticate"]
                    other=await bare.post(RESOURCE,json={},headers={"Origin":"https://other.example.com"})
                    assert other.status_code==421
                alice_headers={"Authorization":"Bearer "+token("alice")}
                bob_headers={"Authorization":"Bearer "+token("bob")}
                async with httpx.AsyncClient(transport=transport(),headers=alice_headers) as a, \
                           httpx.AsyncClient(transport=transport(),headers=bob_headers) as b:
                    async with streamable_http_client(RESOURCE,http_client=a) as (ar,aw,_), \
                               streamable_http_client(RESOURCE,http_client=b) as (br,bw,_):
                        async with ClientSession(ar,aw) as alice,ClientSession(br,bw) as bob:
                            await alice.initialize()
                            await bob.initialize()
                            fixture=await alice.call_tool("search_exoplanets",{"limit":1})
                            assert fixture.structuredContent["status"]=="success"
                            rec=fixture.structuredContent["results"][0]["record_id"]
                            owner,other=await asyncio.gather(
                                alice.call_tool("get_data_product",{"record_id":rec}),
                                bob.call_tool("get_data_product",{"record_id":rec}))
                            assert owner.structuredContent["status"]=="success"
                            assert other.structuredContent["status"]=="not_found"
                            plotted=await alice.call_tool("plot_scientific_data",{"x":[0,1,2],"y":[0,1,0],
                                                                                   "x_unit":"s","y_unit":"Jy"})
                            uri=AnyUrl(plotted.structuredContent["analysis"]["artifact"]["uri"])
                            assert (await alice.read_resource(uri)).contents
                            try:
                                await bob.read_resource(uri)
                            except McpError:
                                pass
                            else:
                                raise AssertionError("An artifact resolved outside its owner partition")
                            with patch.dict(os.environ,{"UNIVERSE_NOAA_CDO_TOKEN":"fixture-local-token-123456",
                                                       "UNIVERSE_FIRMS_MAP_KEY":"fixture-local-firms-123456",
                                                       "UNIVERSE_USGS_M2M_ENABLED":"1",
                                                       "UNIVERSE_USGS_M2M_USERNAME":"fixture-only",
                                                       "UNIVERSE_USGS_M2M_APP_TOKEN":"fixture-only-123456789"}):
                                cdo=await alice.call_tool("search_noaa_cdo_daily",{"station":"GHCND:USW00094728",
                                                                            "start":"2024-01-01","end":"2024-01-01"})
                                fires=await alice.call_tool("search_active_fires",{"west":77.1,"south":28.5,
                                                                             "east":77.3,"north":28.7})
                                usgs=await alice.call_tool("search_usgs_m2m_landsat",{"west":77.1,"south":28.6,"east":77.2,
                                                                                    "north":28.7,"start":"2025-10-01","end":"2025-10-31"})
                                assert cdo.structuredContent["status"]==fires.structuredContent["status"]==usgs.structuredContent["status"]=="provider_credentials_disabled"
                                gaia=await alice.call_tool("get_gaia_dr3_source",{"source_id":"137338902210136064",
                                                                                 "gaia_use":"noncommercial_research"})
                                vizier=await alice.call_tool("search_vizier",{"ra_deg":45.039785,"dec_deg":35.28898,
                                                                              "gaia_use":"noncommercial_research"})
                                for restricted in (gaia,vizier):
                                    assert restricted.structuredContent["status"]=="rights_restricted"
                                    assert restricted.structuredContent["results"]==[]
                assert not (p/"records.sqlite3").exists()
                assert not (p/"artifacts").exists()
    print(json.dumps({"scenario":"private_staging_asgi","status":"verified",
                    "checks":["resource_metadata","missing_wrong_expired_scope_and_subject_denied",
                              "two_principals_real_mcp_record_and_artifact_isolation","local_provider_credentials_disabled","gaia_and_gaia_vizier_links_only"],
                    "not_verified":["real identity provider","public HTTPS","remote Claude","production tenant operations"]}))


if __name__=="__main__":
    asyncio.run(main())
