import unittest
from unittest.mock import patch

import research_tools as research


class CRS8CatalogueTest(unittest.TestCase):
    def test_returns_only_allowlisted_calendar_fields(self):
        upstream = {"identifier": "SpaceX-8", "startDate": "04/08/2016", "endDate": "05/11/2016",
                    "title": "discard this text", "name": {"arbitrary": "untrusted"},
                    "unrelated": [{"data": "not retained"}]}
        with patch.object(research, "http_json", return_value=upstream) as get, patch.object(
                research, "remember", return_value="test-handle") as remember:
            outcome = research.search_space_biology()
        self.assertEqual(outcome["status"], "success")
        row, = outcome["results"]
        self.assertEqual(row["mission_start_date"], "2016-04-08")
        self.assertEqual(row["mission_end_date"], "2016-05-11")
        self.assertEqual(set(row), {"source", "product_id", "source_url", "title", "mission_start_date",
                                   "mission_end_date", "attribution", "access", "record_id"})
        self.assertNotIn("unrelated", remember.call_args.args[-1])
        get.assert_called_once_with(research._OSDR_CRS8, cap=65536, cache=False)

    def test_out_of_scope_never_contacts_provider(self):
        with patch.object(research, "http_json") as get:
            self.assertEqual(research.search_space_biology("another-mission")["status"], "out_of_scope")
            get.assert_not_called()

    def test_unexpected_date_or_record_id_cannot_be_published(self):
        for data in ([], {"identifier": "SpaceX-8"}, {"identifier": "unrelated"},
                     {"identifier": "SpaceX-8", "startDate": "04/09/2016", "endDate": "05/11/2016"}):
            with self.subTest(data=data), patch.object(research, "http_json", return_value=data):
                self.assertEqual(research.search_space_biology()["status"], "unexpected_response")

    def test_older_stored_expanded_records_are_not_returned(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import core

        with TemporaryDirectory() as folder, patch.object(core, "DATA_DIR", Path(folder)):
            handle = core.remember("nasa_osdr", "SpaceX-8", {"native": {"unexpected": "old"}})
            self.assertIsNone(core.lookup(handle))
