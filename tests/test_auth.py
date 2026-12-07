import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from auth_rules import provider_access, RULES
from firms import get_hotspots
from verify import read_registry

class CredentialTests(unittest.TestCase):
    def test_all_providers_have_rule(self):
        self.assertEqual(set(RULES),{r["id"] for r in read_registry()})
    def test_anonymous_is_not_same_as_download(self):
        self.assertEqual(provider_access("copernicus","search")["status"],"no_user_credential_required")
        self.assertEqual(provider_access("copernicus","download")["status"],"sign_in_required")
        self.assertEqual(provider_access("earth_search","download","unknown_route")["status"],"not_verified")
    def test_ads_token_not_public_permission(self):
        self.assertEqual(provider_access("nasa_ads","search")["status"],"rights_restricted")
        self.assertEqual(provider_access("nasa_ads","search","authorized_private")["status"],"credential_required")
    @patch("firms.build_opener")
    def test_missing_does_not_contact_provider(self, opener):
        with patch.dict(os.environ,{},clear=True):
            r=get_hotspots(77.1,28.55,77.3,28.75,1,20,None)
        self.assertEqual(r["status"],"credential_required")
        self.assertEqual(r["access"]["credential_name"],"FIRMS MAP_KEY")
        opener.assert_not_called()
    @patch("firms.build_opener")
    def test_valid_mocked_response_and_no_key_in_tool_output(self, opener):
        key="SYNTHETIC_KEY_NOT_REAL_12345"
        opener.return_value.open.return_value=io.BytesIO(
            b"latitude,longitude,acq_date,acq_time,confidence\n28.6,77.2,2024-01-01,0300,n\n")
        with patch.dict(os.environ,{"UNIVERSE_FIRMS_MAP_KEY":key},clear=True):
            r=get_hotspots(77.1,28.55,77.3,28.75,1,20,None)
        self.assertEqual(r["status"],"success")
        self.assertNotIn(key,json.dumps(r))
        self.assertTrue(opener.return_value.open.call_args.args[0].full_url.startswith(
             "https://firms.modaps.eosdis.nasa.gov/api/area/csv/"))
    @patch("firms.build_opener")
    def test_firms_only_classifies_exact_invalid_key_400(self, opener):
        key="SYNTHETIC_KEY_NOT_REAL_12345"
        for body, expected in (
            (b"Invalid MAP_KEY.\n", "invalid_credential"),
            (b"Invalid coordinates.", "error"),
        ):
            with self.subTest(expected=expected):
                opener.return_value.open.side_effect=HTTPError(
                    "https://example.invalid/"+key,400,key,{},io.BytesIO(body))
                with patch.dict(os.environ,{"UNIVERSE_FIRMS_MAP_KEY":key},clear=True):
                    r=get_hotspots(77.1,28.55,77.3,28.75,1,20,None)
                self.assertEqual(r["status"],expected)
                self.assertNotIn(key,json.dumps(r))

    @patch("firms.build_opener")
    def test_error_does_not_echo_upstream_secret(self, opener):
        key="SYNTHETIC_KEY_NOT_REAL_12345"
        opener.return_value.open.side_effect=HTTPError("https://example.invalid/"+key,403,key,{},None)
        with patch.dict(os.environ,{"UNIVERSE_FIRMS_MAP_KEY":key},clear=True):
            r=get_hotspots(77.1,28.55,77.3,28.75,1,20,None)
        self.assertEqual(r["status"],"access_denied")
        self.assertNotIn(key,json.dumps(r))
if __name__=="__main__": unittest.main()
