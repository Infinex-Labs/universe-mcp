import csv
import io
import unittest
from unittest.mock import patch

import esasky_cheops as route


def response(row=route.ROW):
    out = io.StringIO()
    csv.writer(out).writerows([route.FIELDS, row])
    return out.getvalue().encode()


class EsaskyCheopsTests(unittest.TestCase):
    @patch("esasky_cheops.http_bytes")
    def test_rejects_changed_asset_without_fetching_it(self, fetch):
        fetch.return_value = response([*route.ROW[:-1], "https://example.net/x.fits"])
        self.assertEqual(route.get_esasky_cheops_sample()["status"], "unexpected_response")
        fetch.assert_called_once()

    @patch("esasky_cheops.fits.open")
    @patch("esasky_cheops.http_bytes")
    def test_rejects_unpinned_bytes_before_opening_fits(self, fetch, fits_open):
        fetch.side_effect = [response(), b"SIMPLE  ="+b" "*100]
        self.assertEqual(route.get_esasky_cheops_sample()["status"], "unexpected_response")
        self.assertEqual(fetch.call_args.args, (route.ASSET,))
        fits_open.assert_not_called()

    @patch("esasky_cheops.http_bytes", side_effect=route.UpstreamError("upstream_unavailable", 503))
    def test_preserves_provider_failure_without_substituting(self, fetch):
        got = route.get_esasky_cheops_sample()
        self.assertEqual((got["source"], got["upstream_status"], got["results"]), ("esasky", 503, []))
        fetch.assert_called_once()
