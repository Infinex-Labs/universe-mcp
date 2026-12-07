from unittest.mock import patch
import unittest

from archive_tools import search_eso_public_observations
from eso_harps import DID, FIELDS, PID, get_eso_harps_spectrum


class EsoHarpsTest(unittest.TestCase):
    @patch("eso_harps.http_bytes")
    def test_never_downloads_other_or_unreleased_product(self, fetch):
        with self.assertRaises(ValueError):
            get_eso_harps_spectrum("ADP.anything")
        with self.assertRaises(ValueError):
            get_eso_harps_spectrum(PID, 313110, 2)
        fetch.assert_not_called()
        fetch.return_value = (FIELDS+"\n"+DID+",HD10700,HARPS,HARPS,spectrum,9998-12-01T00:00:00Z,3e-7,7e-7\n").encode()
        self.assertEqual(get_eso_harps_spectrum()["status"], "unexpected_response")
        fetch.assert_called_once()

    @patch("archive_tools.remember", return_value="eso.fixture")
    @patch("archive_tools.http_bytes")
    def test_cone_filters_invalid_and_unreleased_dates(self, fetch, save):
        fetch.return_value = (
            "obs_publisher_did,instrument_name,s_ra,s_dec,dataproduct_type,obs_release_date,em_min,em_max\n"
            "ok,HARPS,26,-16,spectrum,2007-01-01T00:00:00Z,3e-7,7e-7\n"
            "unreleased,HARPS,26,-16,spectrum,9998-01-01T00:00:00Z,3e-7,7e-7\n"
            "missing,HARPS,26,-16,spectrum,,3e-7,7e-7\n"
        ).encode()
        ans = search_eso_public_observations(26,-16)
        self.assertEqual([x["product_id"] for x in ans["results"]], ["ok"])
        save.assert_called_once()
