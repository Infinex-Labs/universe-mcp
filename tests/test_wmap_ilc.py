from unittest import TestCase
from unittest.mock import patch

from astropy.io.fits import Header

import wmap_ilc as w
from core import UpstreamError


def fixture(primary_changes=None, table_changes=None):
    grid = {"PIXTYPE": "HEALPIX", "ORDERING": "NESTED", "NSIDE": 512, "FIRSTPIX": 0, "LASTPIX": 3145727}
    a = {"SIMPLE": True, "BITPIX": 32, "NAXIS": 0, "EXTEND": True, "TELESCOP": "WMAP", "RELEASE": "DR5",
         "VERSION": "PASS 5", "SKYCOORD": "Galactic", "NPIX": 3145728, "STOKES": "Intensity",
         "FREQ": "K-W bands combined", **grid, **(primary_changes or {})}
    b = {"XTENSION": "BINTABLE", "EXTNAME": "Archive Map Table", "BITPIX": 8, "NAXIS": 2, "NAXIS1": 8,
         "NAXIS2": 3145728, "PCOUNT": 0, "GCOUNT": 1, "TFIELDS": 2,
         "TTYPE1": "TEMPERATURE", "TFORM1": "E", "TUNIT1": "mK, thermodynamic",
         "TTYPE2": "N_OBS", "TFORM2": "E", "TUNIT2": "counts", **grid, **(table_changes or {})}
    return b"".join(Header(value).tostring().encode("ascii") for value in (a, b))


class TestWmapILC(TestCase):
    @patch("wmap_ilc.public_byte_range")
    @patch("wmap_ilc.remember", return_value="wmap:test")
    def test_preserves_native_order_and_sign_without_implying_counts(self, remember, get):
        get.side_effect = [(fixture(), w.OBJECT_LENGTH), (w.ROW.pack(-0.25, 1) + w.ROW.pack(0.125, 1), w.OBJECT_LENGTH)]
        result = w.get_wmap_ilc_sample(1337, 2)
        self.assertEqual(result["status"], "success")
        item = result["results"][0]
        self.assertEqual(item["sampled_pixels"], [{"pixel_index": 1337, "temperature_mk_thermodynamic": -0.25},
                                                  {"pixel_index": 1338, "temperature_mk_thermodynamic": 0.125}])
        self.assertEqual(item["ordering"], "NESTED")
        self.assertIn("placeholder", item["native_count_column"]["role"])
        get.assert_called_with(w.URL, w.DATA_OFFSET + 1337*8, 16, timeout=18)
        self.assertNotIn("sampled_pixels", remember.call_args.args[-1])

    @patch("wmap_ilc.public_byte_range")
    def test_bad_native_bounds_never_contact_archive(self, get):
        for args in [(-1, 1), (True, 1), (2, False), (0, 33), (0, 0), (w.PIXELS-1, 2), (w.PIXELS, 1)]:
            self.assertEqual(w.get_wmap_ilc_sample(*args)["status"], "invalid_request")
        get.assert_not_called()

    @patch("wmap_ilc.public_byte_range")
    def test_refuses_changed_profile_before_reading_rows(self, get):
        for a,b in [({"ORDERING":"RING"},{}), ({"SKYCOORD":"Ecliptic"},{}),
                    ({},{"TUNIT1":"K"}), ({},{"PCOUNT":16}), ({},{"TZERO1":3}), ({},{"TFORM1":"D"})]:
            get.reset_mock()
            get.return_value=(fixture(a,b),w.OBJECT_LENGTH)
            self.assertEqual(w.get_wmap_ilc_sample(0,1)["status"],"unexpected_response")
            get.assert_called_once()

    @patch("wmap_ilc.public_byte_range")
    def test_refuses_short_replaced_missing_or_nonplaceholder_rows(self, get):
        for raw,size in [(b"",w.OBJECT_LENGTH), (w.ROW.pack(1,1),w.OBJECT_LENGTH+2880),
                         (w.ROW.pack(float("nan"),1),w.OBJECT_LENGTH), (w.ROW.pack(-1.6e30,1),w.OBJECT_LENGTH),
                         (w.ROW.pack(1,32),w.OBJECT_LENGTH)]:
            get.side_effect=[(fixture(),w.OBJECT_LENGTH),(raw,size)]
            self.assertEqual(w.get_wmap_ilc_sample(0,1)["status"],"unexpected_response")

    @patch("wmap_ilc.public_byte_range", side_effect=UpstreamError("range_unavailable", 503))
    def test_upstream_failure_remains_failure(self,_):
        d=w.get_wmap_ilc_sample(0,1)
        self.assertEqual(d["status"],"range_unavailable")
        self.assertEqual(d["results"],[])

    def test_operation_access_does_not_require_an_account_or_claim_full_map_capability(self):
        from auth_rules import provider_access
        for operation in ("search", "download"):
            item=provider_access(w.SOURCE,operation,w.ROUTE)
            self.assertEqual(item["status"],"no_user_credential_required")
            self.assertEqual(item["adapter_state"],"implemented_public")
            self.assertEqual(item["official_setup_url"],w.PRODUCT_PAGE)
        self.assertEqual(provider_access(w.SOURCE,"process",w.ROUTE)["status"],"not_verified")
