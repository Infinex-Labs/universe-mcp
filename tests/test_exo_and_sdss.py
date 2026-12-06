import unittest
from unittest.mock import patch
from server import search_exoplanets,_exo_reference
from sdss_lite import get_sdss_dr17_optical_spectrum


class ExoplanetAndSDSSTest(unittest.TestCase):
    @patch("server.remember")
    @patch("server.http_json")
    def test_limit_rows_distance_and_disposition_checked_before_storing(self,fetch,save):
        obj={"toi":"1027.01","tid":20318757,"tfopwg_disp":"PC","st_dist":56.3449}
        for rows in ([obj|{"tfopwg_disp":"CP"}],[obj|{"st_dist":151}],[obj,obj],[obj|{"pl_rade":float("nan")}]):
            fetch.return_value=rows
            self.assertEqual(search_exoplanets(150,population="tess_candidates")["status"],"unexpected_response")
        save.assert_not_called()

    def test_catalogue_reference_html_never_returned(self):
        self.assertIsNone(_exo_reference('<a href=https://example.com/bad>markup</a>'))
        self.assertEqual(_exo_reference('<a href=/docs/pscp_calc.html target=ref>calc</a>')["kind"],"archive_calculated")
        ref=_exo_reference('<a href=https://ui.adsabs.harvard.edu/abs/2019AJ....158..138S/abstract target=ref>ref</a>')
        self.assertEqual(ref["bibcode"],"2019AJ....158..138S")
        self.assertNotIn("<",ref["source_url"])

    @patch("sdss_lite.http_bytes",return_value=b"not a fit")
    def test_fixed_release_route_and_hash_conflict(self,fetch):
        self.assertEqual(get_sdss_dr17_optical_spectrum(266,51602,1,expected_asset_sha256="0"*64)["status"],"asset_changed")
        self.assertIn("/sas/dr17/sdss/spectro/redux/26/spectra/lite/0266/spec-0266-51602-0001.fits",fetch.call_args.args[0])
        self.assertEqual(get_sdss_dr17_optical_spectrum(266,51602,1)["status"],"unexpected_response")
        with self.assertRaises(ValueError):
            get_sdss_dr17_optical_spectrum(266,51602,641)
