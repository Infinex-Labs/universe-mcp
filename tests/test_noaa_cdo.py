import json
import unittest
from datetime import date
from unittest.mock import patch

from auth_rules import provider_access
from core import UpstreamError
from noaa_cdo import search_noaa_cdo_daily, TOKEN_ENV

STATION = "GHCND:USW00094728"
DAY = date(2024, 1, 1)
TOKEN = "fixture-credential-0123456789"


class TestNoaaCDO(unittest.TestCase):
    def test_route_specific_preflight(self):
        public = provider_access("noaa_ncei", "search")
        protected = provider_access("noaa_ncei", "search", "cdo_v2")
        self.assertEqual(public["status"], "no_user_credential_required")
        self.assertNotIn("local_config_variable", public)
        self.assertEqual(protected["adapter_state"], "implemented_local")
        self.assertEqual(protected["local_config_variable"], TOKEN_ENV)

    @patch("noaa_cdo.http_json")
    def test_missing_malformed_and_invalid_station_never_contact_noaa(self, upstream):
        with patch.dict("os.environ", {TOKEN_ENV: ""}):
            self.assertEqual(search_noaa_cdo_daily(STATION, DAY, DAY)["status"], "credential_required")
        with patch.dict("os.environ", {TOKEN_ENV: "oops\nheader"}):
            self.assertEqual(search_noaa_cdo_daily(STATION, DAY, DAY)["status"], "invalid_credential")
        with self.assertRaises(ValueError):
            search_noaa_cdo_daily("GHCND:USW00&foo", DAY, DAY)
        upstream.assert_not_called()

    @patch("noaa_cdo.http_json")
    def test_success_uses_only_header_and_filters_mismatched_landing_records(self, upstream):
        one = {"station": STATION, "date": "2024-01-01T00:00:00", "datatype": "PRCP",
               "value": 5.2, "attributes": "fixture flags", "secret": TOKEN}
        upstream.return_value = {"metadata": {"resultset": {"count": 4}},
                                 "results": [one, {**one, "station": "GHCND:TESTSTATION"}]}
        with patch.dict("os.environ", {TOKEN_ENV: TOKEN}):
            output = search_noaa_cdo_daily(STATION, DAY, DAY, ["TMAX", "PRCP"], 2)
        self.assertEqual(output["status"], "partial")
        self.assertEqual(output["results"][0]["units"], "mm")
        self.assertEqual(output["results"][0]["provider_attributes"], "fixture flags")
        self.assertEqual(output["next_offset"], 3)
        self.assertNotIn(TOKEN, json.dumps(output))
        self.assertEqual(upstream.call_args.kwargs["headers"], {"token": TOKEN})
        self.assertNotIn(TOKEN, str(upstream.call_args.kwargs["params"]))

    @patch("noaa_cdo.http_json")
    def test_empty_and_provider_failures_do_not_echo_secrets(self, upstream):
        with patch.dict("os.environ", {TOKEN_ENV: TOKEN}):
            upstream.return_value = {}
            self.assertEqual(search_noaa_cdo_daily(STATION, DAY, DAY)["status"], "empty")
            for code, status in ((401, "invalid_credential"), (403, "access_denied"), (429, "rate_limited")):
                upstream.side_effect = UpstreamError(TOKEN, code)
                out = search_noaa_cdo_daily(STATION, DAY, DAY)
                self.assertEqual(out["status"], status)
                self.assertNotIn(TOKEN, json.dumps(out))
