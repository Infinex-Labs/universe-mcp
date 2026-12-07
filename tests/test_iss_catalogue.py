from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import iss_catalogue as iss
from core import UpstreamError

CSV = b"OBJECT_NAME,NORAD_CAT_ID,EPOCH,UNRELATED\nISS (ZARYA),25544,2026-06-15T03:04:05.123456,ignored\n"


class ISSCatalogueTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.folder = Path(tmp)
        self.enterContext(patch.object(iss, "DATA_DIR", self.folder))

    def test_only_exact_single_identity_and_valid_epoch(self):
        self.assertEqual(iss._decode(CSV), "2026-06-15T03:04:05.123456+00:00")
        for data in (CSV.replace(b"25544", b"25543"),
                     CSV + CSV.splitlines()[1] + b"\n",
                     CSV.replace(b"06-15", b"02-30"),
                     CSV.replace(b"ISS (ZARYA)", b"OTHER"),
                     b"<html>unavailable</html>"):
            with self.subTest(data=data):
                with self.assertRaises(UpstreamError):
                    iss._decode(data)

    def test_restart_uses_persisted_epoch_within_refresh_window(self):
        with patch.object(iss, "http_bytes", return_value=CSV) as first:
            epoch, cached = iss.catalogue_epoch()
            self.assertFalse(cached)
            first.assert_called_once_with(iss.URL, params={"CATNR": "25544", "FORMAT": "CSV"},
                                          headers={"Accept": "text/csv"}, cap=8192)
        with patch.object(iss, "http_bytes") as again:
            self.assertEqual(iss.catalogue_epoch(), (epoch, True))
            again.assert_not_called()

    def test_non_success_persists_review_required_without_retry(self):
        with patch.object(iss, "http_bytes", side_effect=UpstreamError("upstream_unavailable", 503)) as call:
            for _ in range(2):
                with self.assertRaises(UpstreamError) as e:
                    iss.catalogue_epoch()
                self.assertEqual((e.exception.status, e.exception.http_status),
                                 ("provider_review_required", 503))
            call.assert_called_once()
