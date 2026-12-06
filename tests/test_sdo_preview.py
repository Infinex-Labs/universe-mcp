"""Fixtures for exact-id AIA browse provenance without a net request."""
from datetime import datetime, timedelta, timezone
import struct
import unittest
from unittest.mock import patch
from defusedxml.common import DefusedXmlException

import sdo_preview as s
from core import UpstreamError

UTC=datetime(2014,1,1,23,59,59,tzinfo=timezone.utc)
NATIVE={"id":"32271665","date":"2014-01-02 00:00:03","name":"AIA 335","scale":.589960683,
        "scaleCorrection":1.0170169,"width":4096,"height":4096}
XML=b'''<meta><fits><TELESCOP>SDO</TELESCOP><INSTRUME>AIA_1</INSTRUME><WAVELNTH>335</WAVELNTH>
<WAVEUNIT>angstrom</WAVEUNIT><NAXIS1>4096</NAXIS1><NAXIS2>4096</NAXIS2><DATE-OBS>2014-01-02T00:00:02.62</DATE-OBS>
<CTYPE1>HPLN-TAN</CTYPE1><CTYPE2>HPLT-TAN</CTYPE2><CDELT1>0.6</CDELT1><CDELT2>0.6</CDELT2>
<CUNIT1>arcsec</CUNIT1><CUNIT2>arcsec</CUNIT2></fits><helioviewer /></meta>'''


def box(t,body):
    return struct.pack(">I4s",8+len(body),t)+body


class SdoPreviewTests(unittest.TestCase):
    @patch("sdo_preview.remember",return_value="sdo:"+"1"*24)
    @patch("sdo_preview.http_bytes")
    @patch("sdo_preview.http_json",return_value=NATIVE)
    def test_exact_header_local_timezone_and_science_caveat(self,metadata,raw,remember):
        raw.return_value=XML
        r=s.get_sdo_observation(UTC.astimezone(timezone(timedelta(hours=5,minutes=30))))
        self.assertEqual(r["status"],"success")
        row,=r["results"]
        self.assertEqual(row["observed_at"],"2014-01-02T00:00:02.620000Z")
        self.assertEqual(row["offset_seconds"],3.62)
        self.assertEqual(row["product_kind"],"rendered_browse")
        self.assertFalse(row["calibrated_fits_retrieved"])
        self.assertIn("NASA/SDO",row["attribution"])
        self.assertEqual(metadata.call_args.kwargs["params"],{"date":"2014-01-01T23:59:59Z","sourceId":14})
        self.assertEqual(raw.call_args.kwargs["params"],{"id":"32271665"})
        self.assertNotIn("requested_at",remember.call_args.args[2])

    @patch("sdo_preview.http_bytes",return_value=XML)
    @patch("sdo_preview.http_json",return_value=NATIVE)
    def test_time_tolerance_checks_exact_fits_then_no_blind_match(self,meta,raw):
        self.assertEqual(s.get_sdo_observation(UTC,max_delta_seconds=3)["status"],"empty")
        raw.assert_called_once()
        raw.reset_mock()
        self.assertEqual(s.get_sdo_observation(UTC-timedelta(hours=2))["status"],"empty")
        raw.assert_not_called()
        with self.assertRaises(ValueError):s.get_sdo_observation(UTC.replace(tzinfo=None))
        with self.assertRaises(ValueError):s.get_sdo_observation(UTC,max_delta_seconds=901)

    @patch("sdo_preview.remember",return_value="sdo:"+"1"*24)
    @patch("sdo_preview.http_bytes")
    @patch("sdo_preview.http_json",return_value=NATIVE)
    def test_upstream_jp2_failure_returns_metadata_not_verified(self,meta,raw,remember):
        raw.side_effect=[XML,UpstreamError("upstream_unavailable")]
        x=s.get_sdo_observation(UTC,verify_browse=True)
        self.assertEqual(x["status"],"partial")
        self.assertFalse(x["results"][0]["browse_verified"])
        self.assertEqual(raw.call_args.kwargs["params"],{"sourceId":14,"date":"2014-01-02T00:00:03Z"})

    def test_exact_xml_representation_and_defensive_parsing(self):
        m=box(b"xml ",XML+b"\x00")
        codestream=box(b"jp2c",b"x")
        w=s.JP2_SIGNATURE
        self.assertEqual(s.extract_xml(w+m+codestream),XML)
        for failed in (b"fake",w+m,w+m+m+codestream,w+m+codestream[:-1]):
            with self.subTest(size=len(failed)),self.assertRaises(ValueError):s.extract_xml(failed)
        with self.assertRaises(ValueError):s.header(XML.replace(b">335<",b">94<"))
        with self.assertRaises(DefusedXmlException):
            s.header(b'<!DOCTYPE meta [<!ENTITY evil "altered">]><meta>&evil;</meta>')
        wrong=XML.replace(b"02.62",b"03.62")
        with self.assertRaises(ValueError):s.verify_jp2(w+box(b"xml ",wrong)+codestream,s.header(XML))
