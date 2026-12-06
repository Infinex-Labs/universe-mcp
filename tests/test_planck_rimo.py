import io
from unittest import TestCase
from unittest.mock import patch

from astropy.io import fits

import planck_rimo as planck
from core import UpstreamError


def fixture(band=100, duplicate=False, mismatch=False, wrong_unit=False, wrong_scale=False):
    lfi = band in planck.LFI
    amount = [band-1, band, band+1, band+2] if lfi else [3, 3.25, 3.25, 3.5]
    width = "1D" if lfi else "1E"
    cols = [fits.Column(name="WAVENUMBER", format=width, unit="Hz" if wrong_unit else "GHz" if lfi else "1/cm", array=amount),
            fits.Column(name="TRANSMISSION", format=width, unit="n/a", array=[0., 1., 0.9, -0.0001])]
    if lfi:
        cols.append(fits.Column(name="UNCERTAINITY", format="1E", unit="n/a", array=[0., 0.01, 0.02, 0.0]))
    cols.append(fits.Column(name="FLAG", format="1A", array=["F", "T", "F", "F"]))
    h = fits.BinTableHDU.from_columns(cols, name=planck._profile(band)[2])
    if wrong_scale:
        h.header["TSCAL2"] = 2
    hdus = [fits.PrimaryHDU(), h]
    if duplicate or mismatch:
        h2 = h.copy()
        if mismatch:
            h2.data["TRANSMISSION"][1] = 0.5
        hdus.append(h2)
    dst = io.BytesIO()
    fits.HDUList(hdus).writeto(dst)
    return dst.getvalue()


class TestPlanckRimo(TestCase):
    def test_hfi_conversion_and_exact_duplicate(self):
        out = planck._summarize(fixture(duplicate=True),100,95,100,3)
        self.assertEqual(out["hdu_indices"],[1,2])
        self.assertEqual(out["adjacent_duplicate_axis_samples"],1)
        self.assertAlmostEqual(out["published_sample_peak_ghz"],97.43254885)
        self.assertEqual(out["native_axis_unit"],"1/cm")
        self.assertEqual([r["native_row_zero_indexed"] for r in out["sampled_rows"]],[1,2])
        self.assertIsNone(out["sampled_rows"][0]["native_uncertainty"])

    def test_lfi_frequency_is_already_ghz(self):
        out = planck._summarize(fixture(30),30,29,32,4)
        self.assertEqual(out["native_axis_unit"],"GHz")
        self.assertEqual(out["published_sample_peak_ghz"],30.)
        self.assertAlmostEqual(out["sampled_rows"][1]["native_uncertainty"],.01)
        self.assertEqual(out["sampled_rows"][-1]["native_flag"],"F")
        self.assertLess(out["sampled_rows"][-1]["native_relative_response"],0)

    def test_schema_guards_and_ambiguous_duplicates(self):
        for bad in (fixture(mismatch=True),fixture(wrong_scale=True),fixture(wrong_unit=True),fixture()[:-2880]):
            with self.assertRaises(planck.PlanckFormatError):
                planck._summarize(bad,100,None,None,0)

    def test_empty_window_is_not_an_upstream_error(self):
        with patch.object(planck,"http_bytes",return_value=fixture(30)), patch.object(planck,"remember",return_value="esa_planck:fake"):
            out = planck.get_planck_bandpass(30,1,2,4)
        self.assertEqual(out["status"],"empty_window")
        self.assertEqual(out["results"][0]["sampled_rows"],[])

    def test_request_limits_and_errors(self):
        with patch.object(planck,"http_bytes") as call:
            for args in [(False,), (31,), (30,20,None,4),(30,-5,15,4),(30,26,40,31),(30,None,None,2)]:
                with self.subTest(args=args):
                    self.assertEqual(planck.get_planck_bandpass(*args)["status"],"invalid_request")
            call.assert_not_called()
        with patch.object(planck,"http_bytes",side_effect=UpstreamError("rate_limited",429)):
            out = planck.get_planck_bandpass(143)
        self.assertEqual((out["status"],out["upstream_status"]),("rate_limited",429))
