import unittest
from unittest.mock import patch

from archive_tools import NASA_CKAN, search_nasa_datasets


class NasaCkanTest(unittest.TestCase):
    def setUp(self):
        self.item = {"id": "cd05a161-3172-4e80-9654-a9e11fbbd3c6", "name": "fixture",
                     "license_id": "us-pd", "isopen": False, "title": "Example",
                     "resources": [{"url": "https://provider.invalid/some.csv"}]}
        self.addCleanup(patch.stopall)
        patch("archive_tools.remember", return_value="fixture:test").start()
        self.read = patch("archive_tools.http_json").start()
        self.read.return_value = {"success": True, "result": self.item}

    def test_exact_catalogue_rights_are_not_a_download_grant(self):
        record, = search_nasa_datasets(dataset_id="fixture")["results"]
        self.assertEqual(record["catalogue_rights"], "public_domain_labelled_by_catalogue")
        self.assertFalse(record["catalog_open"])
        self.assertEqual(record["catalog_asset_count"], 1)
        self.assertNotIn("resources", record)
        self.assertEqual(record["source_url"], "https://data.nasa.gov/dataset/fixture")
        self.read.assert_called_once_with(NASA_CKAN + "package_show", params={"id": "fixture"}, cap=500_000)
        self.item["license_id"] = "notspecified"
        self.assertEqual(search_nasa_datasets(dataset_id="fixture")["results"][0]["catalogue_rights"],
                         "not_specified_by_catalogue")

    def test_exact_mismatch_or_unexpected_result_fails_closed(self):
        for bad in ("../fixture", "https://else.invalid", "fixture?x=y"):
            with self.assertRaises(ValueError):
                search_nasa_datasets(dataset_id=bad)
        self.read.assert_not_called()
        self.assertEqual(search_nasa_datasets(dataset_id="different")["status"], "unexpected_response")

    def test_bounded_pagination_uses_reported_count(self):
        self.read.return_value = {"success": True, "result": {"count": 3, "results": [self.item]}}
        self.assertEqual(search_nasa_datasets(query="science", limit=1, offset=1)["next_offset"], 2)
        self.assertIsNone(search_nasa_datasets(query="science", limit=1, offset=2)["next_offset"])
        self.read.return_value["result"]["count"] = True
        self.assertEqual(search_nasa_datasets(query="science")["status"], "unexpected_response")
