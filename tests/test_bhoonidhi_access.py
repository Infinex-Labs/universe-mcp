import unittest

from archive_tools import get_archive_access


class BhoonidhiAccessTests(unittest.TestCase):
    def test_search_and_download_refer_to_the_official_portal(self):
        for operation in ("search", "download"):
            with self.subTest(operation=operation):
                info = get_archive_access("isro_bhoonidhi", operation)
                self.assertEqual(info["status"], "sign_in_required")
                self.assertEqual(info["adapter_state"], "policy_only")
                self.assertEqual(info["portal_url"], "https://bhoonidhi.nrsc.gov.in/bhoonidhi/home.html")
                self.assertEqual(info["terms_url"], "https://bhoonidhi.nrsc.gov.in/bhoonidhi/htmls/TnC.html")
                self.assertNotIn("results", info)
