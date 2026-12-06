import json
from datetime import date
import unittest
from unittest.mock import patch

from ghcn_daily import search_noaa_climate
from noaa_cdo import search_noaa_cdo_daily

D=date(2024,1,14)
S="USW00094728"

class GHCNTest(unittest.TestCase):
    @patch("ghcn_daily.http_bytes")
    @patch("noaa_cdo.http_json")
    def test_non_us_is_link_out_before_provider_requests(self,cdo,pub):
        self.assertEqual(search_noaa_climate("IN024140300",D,D)["status"],"rights_restricted")
        self.assertEqual(search_noaa_cdo_daily("GHCND:IN024140300",D,D)["status"],"rights_restricted")
        pub.assert_not_called()
        cdo.assert_not_called()

    @patch("ghcn_daily.remember",side_effect=lambda src,product,_:product)
    @patch("ghcn_daily.http_bytes")
    def test_trace_flags_are_preserved_and_udt_revisions_create_distinct_records(self,fetch,save):
        a={"STATION":S,"DATE":D.isoformat(),"PRCP":"0.0","PRCP_ATTRIBUTES":"T,,W,2400"}
        fetch.side_effect=[json.dumps([a]).encode(),json.dumps([dict(a,PRCP_ATTRIBUTES=",,W,2400")]).encode()]
        traced=search_noaa_climate(S,D,D)["results"][0]
        revised=search_noaa_climate(S,D,D)["results"][0]
        self.assertEqual(traced["native"]["PRCP"],"0.0")
        self.assertTrue(traced["quality_attributes"]["PRCP"]["is_trace"])
        self.assertIsNone(traced["quality_attributes"]["TMAX"])
        self.assertEqual(traced["quality_attributes"]["PRCP"]["observation_time_code"],"2400")
        self.assertNotEqual(traced["record_id"], revised["record_id"])

    @patch("ghcn_daily.http_bytes")
    def test_foreign_station_outside_day_missing_flag_or_invalid_units_value_fail_closed(self,fetch):
        sample={"STATION":S,"DATE":D.isoformat(),"PRCP":"1.0","PRCP_ATTRIBUTES":",,W,2400"}
        for drift in (dict(STATION="USW00094729"),dict(DATE="2024-01-13"),
                      dict(PRCP_ATTRIBUTES=None),dict(PRCP_ATTRIBUTES=",,W,2401"),dict(PRCP="-9999")):
            fetch.return_value=json.dumps([sample|drift]).encode()
            self.assertEqual(search_noaa_climate(S,D,D)["status"],"unexpected_response")

    def test_old_non_us_handle_cannot_export_restricted_data(self):
        from core import remember, lookup
        ref=remember("noaa_ncei","legacy-test",{"station":"IN024140300"})
        self.assertIsNone(lookup(ref))
        domestic=remember("noaa_ncei","legacy-us-test",{"station":S})
        self.assertEqual(lookup(domestic)["station"],S)
