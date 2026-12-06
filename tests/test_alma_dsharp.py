import hashlib
import struct
import unittest
from unittest.mock import patch

from astropy.io.fits import Header

import alma_dsharp as a
from astro_tools import search_radio_observations
from core import UpstreamError


def profile():
    raw=[]
    for i in range(300):
        positive=i%2==0
        raw.append(f"{i+.5} {(i+.5)/121} "+
                   ("1e-5 2e-6 0.1 0.03 1.2 0.03" if positive else "-1e-5 2e-6 -0.1 0.03 NAN NAN"))
    return ("# synthetic data; original downloaded in live test\n"+"\n".join(raw)).encode()


def header(overrides=None):
    vals={"SIMPLE":True,"BITPIX":-32,"NAXIS":4,"NAXIS1":3000,"NAXIS2":3000,"NAXIS3":1,"NAXIS4":1,
          "BSCALE":1.0,"BZERO":0.0,"BUNIT":"Jy/beam","OBJECT":"as_209","RADESYS":"FK5","EQUINOX":2000.0,
          "CTYPE1":"RA---SIN","CTYPE2":"DEC--SIN","CTYPE3":"FREQ","CUNIT3":"Hz","CTYPE4":"STOKES",
          "CRPIX1":1501.0,"CRPIX2":1501.0,"CRPIX3":1.0,"CRPIX4":1.0,"CRVAL4":1.0,
          "CRVAL1":252.313,"CRVAL2":-14.369,"CRVAL3":238e9,"BMAJ":1.06e-5,"BMIN":1e-5,"BPA":60.0,
          "CDELT1":-8e-7,"CDELT2":8e-7}
    h=Header()
    for k,v in {**vals,**(overrides or {})}.items():
        h[k]=v
    while len(h)<80:
        h.add_history("Synthetic ALMA FITS test card")
    return h.tostring().encode()


class AlmaTests(unittest.TestCase):
    def test_profile_undefined_temperature_and_sanity(self):
        records=a.profile_rows(profile())
        self.assertEqual(len(records),300)
        self.assertEqual(records[0]["radius_au"],.5)
        self.assertEqual(records[1]["intensity_jy_per_beam"],-1e-5)
        self.assertIsNone(records[1]["brightness_temperature_planck_k"])
        for invalid in (profile().replace(b"NAN NAN",b"0 0",1),profile().replace(b"2e-6",b"-2e-6",1),
                        profile().replace(b"0.5 ",b"0.4 ",1),b"0.5 1",profile()+b"\n2 3 4 5 6 7 8 9"):
            with self.subTest(length=len(invalid)),self.assertRaises(ValueError):
                a.profile_rows(invalid)

    @patch("alma_dsharp.public_byte_range")
    def test_exact_native_fits_reads_bounded_unsigned_ranges(self,net):
        h=header()
        self.assertEqual(a._fits_info(h,a.FITS_BYTES)["native_unit"],"Jy/beam")
        span=bytearray(24012)
        for j in range(3):
            struct.pack_into(">fff",span,j*12000,j+1,j+2,j+3)
        net.side_effect=[(h,a.FITS_BYTES),(bytes(span),a.FITS_BYTES)]
        with patch("alma_dsharp.HEADER_SHA",hashlib.sha256(h).hexdigest()), patch("alma_dsharp.CENTER_SPAN_SHA",hashlib.sha256(span).hexdigest()):
            data=a._fits_center()
        self.assertEqual(data["native_samples_yx"],[[1,2,3],[2,3,4],[3,4,5]])
        self.assertEqual(data["zero_based_origin_xy"],[1499,1499])
        self.assertEqual(data["bytes_read"],32652)
        calls=net.call_args_list
        self.assertEqual(calls[0].args,(a.ROOT+a.FITS_PATH,0,8640))
        self.assertEqual(calls[1].args,(a.ROOT+a.FITS_PATH,8640+4*(1499*3000+1499),24012))
        for malformed in (header({"RADESYS":"ICRS"}),header({"BSCALE":2}),header({"BUNIT":"deg"}),
                          header({"BMIN":2e-5}),h[:-1],h[:6480]+b"x"+h[6481:]):
            with self.subTest(size=len(malformed)),self.assertRaises(ValueError):
                a._fits_info(malformed,a.FITS_BYTES)

    @patch("alma_dsharp.remember",return_value="alma:"+"a"*24)
    @patch("alma_dsharp._fits_center")
    @patch("alma_dsharp.http_bytes")
    def test_profile_pages_credits_and_fits_failure_are_separate(self,http,center,remember):
        http.return_value=profile()
        center.side_effect=UpstreamError("range_unavailable")
        self.assertEqual(a.get_alma_dsharp_continuum()["status"],"unexpected_response")
        with patch("alma_dsharp.PROFILE_SHA",hashlib.sha256(profile()).hexdigest()):
            x=a.get_alma_dsharp_continuum(start_bin=299,limit=20,verify_native_pixels=True)
            self.assertEqual(x["status"],"partial")
            self.assertEqual(x["native_fits_sample"]["status"],"unverified")
            self.assertEqual(x["acknowledgement_id"],"ADS/JAO.ALMA#2016.1.00484.L")
            self.assertEqual(x["profile_bins"],300)
            self.assertEqual(len(x["results"]),1)
            self.assertIsNone(x["next_start_bin"])
            self.assertNotIn("results",remember.call_args.args[2])
            self.assertEqual(a.get_alma_dsharp_continuum(start_bin=20,limit=5)["next_start_bin"],25)
        with self.assertRaises(ValueError): a.get_alma_dsharp_continuum(start_bin=300)

    @patch("astro_tools._record")
    @patch("astro_tools._tap")
    def test_radio_filters_proprietary_and_missing_rights_rows(self,tap,record):
        tap.return_value=[{"member_ous_uid":"uid://one","data_rights":"Proprietary"},
                          {"member_ous_uid":"uid://two"}]
        x=search_radio_observations(ra_deg=252.313,dec_deg=-14.369)
        self.assertEqual(x["status"],"empty")
        record.assert_not_called()
