import csv
from decimal import Decimal
import hashlib
import io
import json
import unittest
from unittest.mock import patch

import frb_release as frb


def fixture():
    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow(frb.COLUMNS)
    for i in range(1,94):
        writer.writerow([i, f"{Decimal('.4')+Decimal(i)/10000:f}", f"{Decimal(i)*Decimal('8.64'):f}",
                         600,100,20,120,10,4.5,7.9,1.2,5.0 if i%2 else 6.5])
    return text.getvalue().encode()


class TestFRBRelease(unittest.TestCase):
    def test_decimal_mjd_and_unit_names(self):
        row = frb._parse(fixture())[0]
        self.assertEqual(row["barycentric_mjd"],"57991.4001")
        self.assertEqual(row["barycentric_day_offset"],"0.4001")
        self.assertEqual(row["fluence_jy_microsecond"],100)
        self.assertEqual(row["peak_flux_density_mjy"],120)

    def test_schema_and_times_fail_closed(self):
        raw = fixture()
        for invalid in (raw.replace(b"Bary_TOA(MJD)",b"UTC"), raw.replace(b"0.4002,17.28",b"0.4002,999"),
                        raw.replace(b"0.4002,17.28",b"NaN,17.28"), raw.replace(b"1,0.4001",b"2,0.4001"),
                        raw[:len(raw)//2], raw.replace(b"4.5,7.9",b"7.6,7.9")):
            with self.assertRaises(ValueError):
                frb._parse(invalid)

    def test_filtered_page_counts_and_version(self):
        raw = fixture()
        sha = hashlib.sha256(raw).hexdigest()
        with patch.object(frb,"http_bytes",return_value=raw), patch.object(frb,"remember",return_value="fake") as keep:
            first = frb.get_frb121102_bursts(limit=2,min_peak_frequency_ghz=6)
            second = frb.get_frb121102_bursts(after_burst_index=first["next_after_burst_index"],limit=2,
                                               min_peak_frequency_ghz=6,catalogue_sha256=sha)
        self.assertEqual((first["catalogue_rows"],first["matched_rows"]), (93,46))
        self.assertEqual([r["burst_index"] for r in first["results"]+second["results"]],[2,4,6,8])
        self.assertEqual(first["matched_median_peak_frequency_ghz"],6.5)
        self.assertTrue(all(sha in c.args[1] and "attribution" in c.args[2] for c in keep.call_args_list))
        json.dumps(second,allow_nan=False)

    def test_request_bounds_version_change_and_empty(self):
        with patch.object(frb,"http_bytes",return_value=fixture()) as call:
            self.assertEqual(frb.get_frb121102_bursts(after_burst_index=1)["status"],"catalogue_version_required")
            self.assertEqual(frb.get_frb121102_bursts(limit=26)["status"],"invalid_request")
            self.assertEqual(frb.get_frb121102_bursts(min_peak_frequency_ghz=float("nan"))["status"],"invalid_request")
            call.assert_not_called()
            self.assertEqual(frb.get_frb121102_bursts(catalogue_sha256="f"*64)["status"],"catalogue_changed")
            self.assertEqual(frb.get_frb121102_bursts(min_peak_frequency_ghz=7)["status"],"empty")
