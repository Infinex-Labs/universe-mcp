from datetime import datetime,timezone,timedelta
import json
import unittest
from unittest.mock import patch

from archive_tools import get_eumetsat_collection
from eumetsat_products import search_eumetsat_products,get_eumetsat_product

START=datetime(2025,10,21,0,0,tzinfo=timezone.utc)
END=START+timedelta(hours=1)
COLL="EO:EUM:DAT:0411"
PID="S3B_SL_1_RBT____sample.SEN3"


def feature(id=PID, coll=COLL, interval="2025-10-21T00:59:00Z/2025-10-21T01:02:00Z"):
    return {"id":id,"type":"Feature","properties":{"identifier":id,"parentIdentifier":coll,
             "date":interval,"updated":"2025-10-22T05:33:28.608Z","title":"Example product",
             "acquisitionInformation":[{"instrument":{"instrumentShortName":"SLSTR"},
                                        "platform":{"platformShortName":"Sentinel-3B"}}],
             "links":{"data":[{"href":"https://never-forward.invalid/signed"}]}}}


class EumetsatTests(unittest.TestCase):
    @patch("archive_tools.remember",return_value="fixture-record")
    @patch("archive_tools.http_json")
    def test_collection_unwraps_live_shape_and_checks_identity(self,upstream,remember):
        upstream.return_value={"collection":{"id":COLL,"properties":{"identifier":COLL,"title":"A genuine title"}}}
        self.assertEqual(get_eumetsat_collection(COLL)["results"][0]["title"],"A genuine title")
        upstream.return_value["collection"]["id"]="EO:EUM:DAT:0000"
        self.assertEqual(get_eumetsat_collection(COLL)["status"],"unexpected_response")

    @patch("eumetsat_products.remember",return_value="fixture-record")
    @patch("eumetsat_products.http_json")
    def test_search_pagination_and_interval_overlap(self, upstream, remember):
        upstream.return_value={"type":"FeatureCollection","features":[feature(),feature(PID+"X","EO:EUM:DAT:4001")],
                               "startIndex":0,"totalResults":8}
        answer=search_eumetsat_products(COLL,START,END,limit=2)
        self.assertEqual(answer["next_start_index"],2)
        self.assertEqual(answer["status"],"partial")
        self.assertEqual([a["product_id"] for a in answer["results"]],[PID])
        self.assertEqual(answer["results"][0]["observed_until"],"2025-10-21T01:02:00Z")
        self.assertEqual(answer["product_access"]["status"],"sign_in_required")
        self.assertNotIn("never-forward",json.dumps(answer))
        self.assertEqual(upstream.call_args.kwargs["params"]["si"],0)
        self.assertEqual(upstream.call_args.kwargs["params"]["c"],2)

    @patch("eumetsat_products.remember",return_value="fixture-record")
    @patch("eumetsat_products.http_json")
    def test_detail_is_exact_and_makes_no_download_request(self, upstream, remember):
        upstream.return_value=feature()
        answer=get_eumetsat_product(COLL,PID)
        self.assertEqual(answer["status"],"success")
        self.assertEqual(answer["results"][0]["instrument"],"SLSTR")
        self.assertIn("/data/browse/",upstream.call_args.args[0])
        upstream.return_value=feature(PID+"-mismatch")
        self.assertEqual(get_eumetsat_product(COLL,PID)["status"],"unexpected_response")

    @patch("eumetsat_products.http_json")
    def test_wrong_page_empty_and_bad_input(self, upstream):
        upstream.return_value={"type":"FeatureCollection","features":[],"totalResults":0,"startIndex":0}
        self.assertEqual(search_eumetsat_products(COLL,START,END)["status"],"empty")
        self.assertEqual(search_eumetsat_products(COLL,START,END,start_index=10)["status"],"unexpected_response")
        with self.assertRaises(ValueError):
            search_eumetsat_products(COLL,START.replace(tzinfo=None),END)
        with self.assertRaises(ValueError):
            get_eumetsat_product(COLL,"https://never-forward.invalid/")
        self.assertEqual(upstream.call_count,2)
