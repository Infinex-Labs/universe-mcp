"""Contract negatives for operational Kp and pinned historical strain."""
from hashlib import md5, sha256
import json
import unittest
from unittest.mock import patch

from analysis_tools import _product
from science_worker import ScienceError
from space_tools import get_space_weather

def wire(rows):
    return json.dumps(rows).encode()

def sample(kp=3, status="predicted", timestamp="2026-12-06T09:00:00"):
    return {"time_tag":timestamp,"kp":kp,"observed":status,"noaa_scale":None}

class ReleaseAssetsTest(unittest.TestCase):
    @patch("space_tools.remember",side_effect=lambda source,key,row:key)
    @patch("space_tools.http_bytes")
    def test_forecast_revisions_and_observations_do_not_overwrite(self,fetch,_save):
        fetch.side_effect=[wire([sample()]),wire([sample(4)]),wire([sample(4,"observed")])]
        first,next_version,obs=(get_space_weather()["results"][0] for _ in range(3))
        self.assertEqual(first["valid_at"],"2026-12-06T09:00:00Z")
        self.assertIsNone(first["observed_at"])
        self.assertEqual(obs["observed_at"],first["valid_at"])
        self.assertEqual(len({x["record_id"] for x in (first,next_version,obs)}),3)

    @patch("space_tools.http_bytes")
    def test_invalid_noaa_values_dates_slots_and_duplicates_are_not_data(self,fetch):
        for rows in ([sample(float("nan"))],[sample(15)],[sample(True)], [sample(status="other")],
                     [sample(timestamp="2026-02-30T00:00:00")],[sample(timestamp="2026-12-06T10:00:00")],
                     [sample(),sample()]):
            fetch.return_value=wire(rows)
            self.assertEqual(get_space_weather()["status"],"error")
            self.assertEqual(get_space_weather()["results"],[])

    @patch("analysis_tools.http_bytes",return_value=b"fixture")
    @patch("analysis_tools.lookup")
    def test_gwosc_product_verified_bytes_or_fails_before_parse(self,lookup,fetch):
        key={"href":"https://gwosc.org/s/events/GW150914/test.hdf5",
             "expected_sha256":sha256(b"fixture").hexdigest(),
             "published_md5":md5(b"fixture",usedforsecurity=False).hexdigest(),
             "checksum_reference":"https://gwosc.org/GW150914data/md5.txt"}
        lookup.return_value={"source":"gwosc","product_id":"test", "assets":{"strain":key},
                             "rights_reference":"https://gwosc.org/acknowledgement/"}
        _,meta=_product("fixture","strain")
        self.assertEqual(meta["asset_sha256"],key["expected_sha256"])
        self.assertEqual(meta["rights_reference"],lookup.return_value["rights_reference"])
        fetch.return_value=b"modified"
        with self.assertRaisesRegex(ScienceError,"pinned"):
            _product("fixture","strain")
        fetch.return_value=b"fixture"
        key["published_md5"]="0"*32
        with self.assertRaisesRegex(ScienceError,"archive checksum"):
            _product("fixture","strain")
