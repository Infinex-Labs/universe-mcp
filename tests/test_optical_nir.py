import gzip
import io
from unittest import TestCase
from unittest.mock import patch

from astropy.io import fits
from astropy.wcs import WCS
import numpy as np

import optical_nir as sky


COORD = (10.684708, 41.26875)
PATH = "https://irsa.ipac.caltech.edu:443/cgi-bin/2MASS/IM/nph-im?ds=asky&atdir=/ti08&dh=971024n&scan=008&name=ji0080033.fits"


def science_fits(ir=True, **extra):
    w = WCS(naxis=2)
    w.wcs.crpix, w.wcs.crval = [15.0, 15.0], list(COORD)
    w.wcs.cdelt, w.wcs.ctype = [-1/3600, 1/3600], ["RA---TAN", "DEC--TAN"]
    w.wcs.radesys = "ICRS"
    h = w.to_header()
    if ir:
        h["FILTER"] = "j"
        h["MAGZP"] = 20.8605
    else:
        h["HIERARCH FPA.FILTER"] = "r.00000"
        h["HIERARCH FPA.ZP"] = 25.0
    for k, v in extra.items():
        h[k] = v
    dst = io.BytesIO()
    fits.PrimaryHDU(np.ones((29, 29), dtype=np.float32), header=h).writeto(dst)
    return dst.getvalue()


class TestOpticalNIR(TestCase):
    def test_atlas_actual_format_and_calibration(self):
        blob = gzip.compress(science_fits())
        row = sky._inspect(blob, *COORD, True, "j", 20.8605)
        self.assertEqual(row["finite_pixels_local_5x5"], 25)
        self.assertAlmostEqual(row["target_pixel_xy_zero_indexed"][0], 14)
        self.assertEqual(row["zero_point_keyword"], "MAGZP")
        self.assertEqual(row["native_pixel_unit"], "DN")
        self.assertNotEqual(row["asset_sha256"], row["fits_sha256"])

    def test_ps1_linear_cutout(self):
        row = sky._inspect(science_fits(False), *COORD, False, "r", None)
        self.assertEqual(row["magnitude_zero_point"], 25)
        self.assertEqual(row["fits_sha256"], row["asset_sha256"])

    def test_wrong_band_or_zero_point(self):
        for filt, zp in [("k", 20.8605), ("j", 22.0)]:
            with self.subTest(filt=filt), self.assertRaises(sky.ProductError):
                sky._inspect(science_fits(), *COORD, True, filt, zp)

    def test_off_image(self):
        with self.assertRaisesRegex(sky.ProductError, "footprint"):
            sky._inspect(science_fits(), 10.8, 41.3, True, "j", None)

    def test_rejects_oversized_gzip_and_fake_product(self):
        for blob in [gzip.compress(b"x"*(sky.DECODED_CAP+1)), b"<html>preview</html>"]:
            with self.assertRaises(sky.ProductError):
                sky._inspect(blob, *COORD, True, "j", None)

    def test_rejects_nonlinear_stack(self):
        with self.assertRaisesRegex(sky.ProductError, "Nonlinear"):
            sky._inspect(science_fits(False, BSOFTEN=5.0), *COORD, False, "r", None)

    def test_only_atlas_locs_on_pinned_path(self):
        self.assertIn("name=ji0080033.fits", sky._atlas_url(PATH, "j"))
        for bad in [PATH.replace("irsa.ipac.caltech.edu", "example.com"), PATH.replace("ds=asky", "ds=ql"),
                    PATH.replace("ji008", "ji009"), PATH + "&x=2", PATH + "#frag"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                sky._atlas_url(bad, "j")

    def test_defused_irsa_xml(self):
        with patch.object(sky, "http_bytes", return_value=b"<!DOCTYPE a [<!ENTITY q 'z'>]><a>&q;</a>"):
            self.assertEqual(sky.get_calibrated_sky_image(*COORD, "2mass_j")["status"], "unexpected_response")

    def test_supported_footprint_is_no_substitute(self):
        with patch.object(sky, "http_bytes") as call:
            self.assertEqual(sky.get_calibrated_sky_image(90, -50, "ps1_r")["status"], "empty")
            call.assert_not_called()

    def test_native_window_row_order_and_nodata_without_clamping(self):
        dst = io.BytesIO()
        with fits.open(io.BytesIO(science_fits())) as file:
            y,x = np.mgrid[:29,:29]
            file[0].data[:,:] = y*100+x
            file[0].data[12,13] = np.nan
            file[0].data[14,14] = -17
            file.writeto(dst)
        row = sky._inspect(dst.getvalue(), *COORD, True, "j", None, True)
        native = row["native_5x5"]
        self.assertEqual(native["center_xy_zero_indexed"], [14,14])
        self.assertEqual(native["first_xy_zero_indexed"], [12,12])
        self.assertEqual(native["values_yx"][0], [1212,None,1214,1215,1216])
        self.assertEqual(native["values_yx"][2][2], -17)
        self.assertEqual(native["values_yx"][-1][-1], 1616)
        self.assertEqual(row["finite_pixels_local_5x5"], 24)

    def test_ps1_and_atlas_roles_credit_and_no_persistent_native_values(self):
        for band,ir,path,key,license_url in [
                ("2mass_j",True,PATH,"2mass_all_sky_atlas",sky.IRSA_FAQ),
                ("ps1_r",False,sky.PS1+"/fixture","panstarrs_stack_cutout",sky.MAST_USE)]:
            provider = "_atlas_rows" if ir else "_ps1_rows"
            with (self.subTest(band=band),
                  patch.object(sky,provider,return_value=[{"url":path,"product_id":"native-product"}]),
                  patch.object(sky,"http_bytes",return_value=science_fits(ir)),
                  patch.object(sky,"remember",return_value="survey:record") as save):
                d=sky.get_calibrated_sky_image(*COORD,band,True)["results"][0]
                self.assertEqual((d["use_policy"],d["provider_route"]),(license_url,key))
                self.assertIn("survey",d["reuse"])
                self.assertIn("native_5x5",d)
                self.assertNotIn("native_5x5",save.call_args.args[-1])
                info=sky.get_calibrated_sky_image(*COORD,band)["results"][0]
                self.assertNotIn("native_5x5",info)
