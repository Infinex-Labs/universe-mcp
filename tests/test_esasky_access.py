import unittest
from unittest.mock import patch

import archive_tools


class ESASkyAccessTest(unittest.TestCase):
    def test_preflight_lists_separate_alternatives_without_fetching(self):
        with patch.object(archive_tools, "http_bytes") as bytes_fetch, patch.object(
                archive_tools, "http_json") as json_fetch:
            for operation in ("search", "download"):
                with self.subTest(operation=operation):
                    item = archive_tools.get_archive_access("esasky", operation)
                    self.assertEqual(item["status"], "source_verification_pending")
                    self.assertEqual(item["source"], "esasky")
                    self.assertEqual(item["operation"], operation)
                    self.assertEqual(item["portal_url"], "https://sky.esa.int/")
                    records = item["suggested_alternatives"]
                    self.assertEqual({r["source"] for r in records}, {"mast", "irsa"})
                    self.assertTrue(all(r["tool"] == "get_calibrated_sky_image" for r in records))
                    self.assertNotIn("results", item)
            bytes_fetch.assert_not_called()
            json_fetch.assert_not_called()
