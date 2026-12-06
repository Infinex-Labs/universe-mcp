from datetime import date
import io
import json
import os
import unittest
from unittest.mock import patch

import core
from request_scope import verified_partition
import usgs_m2m as usgs

USER = "fixtures_only_user"
TOKEN = "SYNTHETIC_Fixture_Application_Token"
KEY = "SYNTHETIC_Fixture_Session_Key"
CONFIG = {usgs.OP_ENV:"1",usgs.USER_ENV:USER,usgs.TOKEN_ENV:TOKEN}
PARAMS = (77.1, 28.6, 77.2, 28.7, date(2025,10,1),date(2025,10,31))
ROW = {"displayId":"LC08_L2SP_146040_20251020_20251023_02_T1", "entityId":"LC81460402025293",
       "temporalCoverage":{"startDate":"2025-10-20 05:06:30.000000","endDate":"2025-10-20 05:06:30.000000"},
       "cloudCover":11.5,"downloadUrl":"https://example.invalid/?sig="+KEY,"rawUsername":USER}


def envelope(data=None,error=None):
    return {"errorCode":error,"data":data,"errorMessage":f"do not echo {TOKEN} {KEY} {USER}"}


def page(rows=None,nxt=0):
    rows = [ROW] if rows is None else rows
    return envelope({"results":rows,"recordsReturned":len(rows),"nextRecord":nxt})


class TestUSGS(unittest.TestCase):
    def test_gates_before_credential_reads(self):
        with patch.object(usgs,"http_json") as call, patch.dict(os.environ,{},clear=True):
            self.assertEqual(usgs.search_usgs_m2m_landsat(*PARAMS)["status"],"provider_not_enabled")
            os.environ[usgs.OP_ENV]="1"
            self.assertEqual(usgs.search_usgs_m2m_landsat(*PARAMS)["status"],"credential_required")
            call.assert_not_called()
        with verified_partition("a"*64), patch.object(usgs.os.environ,"get",side_effect=AssertionError("no local lookups")):
            self.assertEqual(usgs.search_usgs_m2m_landsat(*PARAMS)["status"],"provider_credentials_disabled")
        self.assertEqual(usgs.search_usgs_m2m_landsat(-40,-10,10,10,*PARAMS[4:])["status"],"invalid_request")

    def test_exact_auth_payload_scene_query_logout(self):
        with patch.dict(os.environ,CONFIG,clear=True), patch.object(usgs,"http_json",side_effect=[envelope(KEY),page(nxt=6),envelope()]) as call:
            out=usgs.search_usgs_m2m_landsat(*PARAMS,offset=5,limit=1)
        self.assertEqual(out["status"],"success")
        self.assertEqual((out["next_offset"],out["session_cleanup"]),(6,"completed"))
        self.assertEqual(out["results"][0]["scene_cloud_cover_percent"],11.5)
        self.assertNotIn("record_id",out["results"][0])
        for secret in (USER,TOKEN,KEY):
            self.assertNotIn(secret,json.dumps(out))
        one,two,three=call.call_args_list
        self.assertEqual([x.args[0].removeprefix(usgs.BASE) for x in (one,two,three)],["login-token","scene-search","logout"])
        self.assertEqual(one.kwargs["payload"],{"username":USER,"token":TOKEN})
        self.assertIsNone(one.kwargs["headers"])
        self.assertTrue(all(x.kwargs["cache"] is False for x in (one,two,three)))
        self.assertEqual(two.kwargs["headers"],{"X-Auth-Token":KEY})
        self.assertEqual(three.kwargs["headers"],{"X-Auth-Token":KEY})
        query=two.kwargs["payload"]
        self.assertEqual(query["sceneFilter"]["spatialFilter"]["lowerLeft"],{"latitude":28.6,"longitude":77.1})
        self.assertEqual(query["sceneFilter"]["cloudCoverFilter"]["includeUnknown"],False)
        self.assertEqual(query["datasetName"],"landsat_ot_c2_l2")
        self.assertNotIn(TOKEN,json.dumps(query))

    def test_provider_expiry_no_spurious_relogin(self):
        with patch.dict(os.environ,CONFIG,clear=True), patch.object(usgs,"http_json",side_effect=[
            envelope(KEY),envelope(error="AUTH_TOKEN_EXPIRED"),core.UpstreamError("credential_required",401),
        ]) as call:
            out=usgs.search_usgs_m2m_landsat(*PARAMS)
        self.assertEqual((out["status"],out["session_cleanup"]),("session_rejected_or_expired","logout_unverified"))
        self.assertEqual(call.call_count,3)
        self.assertNotIn(TOKEN,json.dumps(out))
        self.assertNotIn(KEY,json.dumps(out))

    def test_refusals_and_fail_closed_pagination(self):
        scenarios=[(envelope(error="AUTH_INVALID"),"invalid_credential"),
                   (core.UpstreamError("access_denied",403),"access_denied"),
                   (core.UpstreamError("rate_limited",429),"rate_limited")]
        for answer,expected in scenarios:
            with patch.dict(os.environ,CONFIG,clear=True), patch.object(usgs,"http_json",side_effect=[answer]) as call:
                result=usgs.search_usgs_m2m_landsat(*PARAMS)
            self.assertEqual(result["status"],expected)
            self.assertEqual(call.call_count,1)
        with patch.dict(os.environ,CONFIG,clear=True), patch.object(usgs,"http_json",side_effect=[envelope(KEY),page(nxt=5000),envelope()]):
            self.assertEqual(usgs.search_usgs_m2m_landsat(*PARAMS)["status"],"unexpected_response")

    def test_excludes_wrong_day_unknown_cloud_and_duplicate(self):
        with patch.dict(os.environ,CONFIG,clear=True), patch.object(usgs,"http_json", side_effect=[
            envelope(KEY),page([ROW,ROW,{**ROW,"cloudCover":-1},{**ROW,"temporalCoverage":{"startDate":"2024-02-03"}}]),envelope(),
        ]):
            out=usgs.search_usgs_m2m_landsat(*PARAMS)
        self.assertEqual(out["status"],"partial")
        self.assertEqual((len(out["results"]),out["omitted_rows"]),(1,3))

    def test_core_explicit_uncached_login_keys_and_bodies_never_cached(self):
        class Response(io.BytesIO):
            status=200
        with patch.object(core,"build_opener") as factory, patch.object(core,"_CACHE",{}):
            factory.return_value.open.side_effect=lambda *_a,**_kw: Response(json.dumps(envelope(KEY)).encode())
            for _ in range(2):
                got=core.http_json(usgs.BASE+"login-token",payload={"username":USER,"token":TOKEN},cache=False)
                self.assertEqual(got["data"],KEY)
            self.assertEqual(factory.return_value.open.call_count,2)
            self.assertEqual(core._CACHE,{})
