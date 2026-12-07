import gzip
import unittest
from unittest.mock import patch

from rosat_bsc import DATA_COLS, _verify_native, get_rosat_bright_source

NAME = "1RXS J004241.8+411535"


class RosatBrightCatalogueTest(unittest.TestCase):
    @patch("rosat_bsc.http_bytes")
    def test_designation_and_malformed_response(self, fetch):
        with self.assertRaises(ValueError):
            get_rosat_bright_source("1RXS J004241.8+411535' OR 1=1")
        fetch.assert_not_called()
        fetch.return_value = b"<VOTABLE/>"
        response = get_rosat_bright_source(NAME, verify_native=True)
        self.assertEqual(response["status"], "unexpected_response")
        fetch.assert_called_once()

    def test_native_layout_mismatch_and_no_name_only_match(self):
        row = {"ra_deg": 11.0, "dec_deg": 42.0, "count_rate_ct_s": 0.5,
               "count_rate_error_ct_s": 0.1, "exposure_s": 500, "sass_source_number": "0031"}
        cells = [b"0"] * 29 + [b""]
        for index, val in {0: NAME.encode(), 3:b"11", 4:b"42", 10:b"0.5", 11:b"0.1",
                           13:b"500", 28:b"0031"}.items():
            cells[index] = val
        data = (b"<HEADER>\ntable_name = heasarc_rassbsc\nline[1] = " + DATA_COLS +
                b"\n<DATA>\n" + b"|".join(cells) + b"\n<END>\n")
        self.assertEqual(len(_verify_native(gzip.compress(data), NAME, row)), 64)
        with self.assertRaises(ValueError):
            _verify_native(gzip.compress(data), NAME, {**row, "sass_source_number": "0041"})
        with self.assertRaises(ValueError):
            _verify_native(gzip.compress(data), NAME, {**row, "count_rate_ct_s": 2.5})
        with self.assertRaises(ValueError):
            _verify_native(gzip.compress(data.replace(b"dec lii", b"moved lii")), NAME, row)
