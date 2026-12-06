import base64
import struct
import unittest
from unittest.mock import patch

import heasarc_votable
import icecube_catalogue as ice


def votable(profile, body, status="OK"):
    cols = ""
    for n,t,u in profile:
        units = f' unit="{u}"' if u else ""
        size = ' arraysize="*"' if t=="char" else ""
        cols += f'<FIELD name="{n}" datatype="{t}"{units}{size}/>'
    return ('<VOTABLE xmlns="http://www.ivoa.net/xml/VOTable/v1.3"><RESOURCE type="results">'
            f'<INFO name="QUERY_STATUS" value="{status}"/><TABLE>{cols}<DATA><BINARY>'
            f'<STREAM encoding="base64">{base64.b64encode(body).decode()}</STREAM>'
            '</BINARY></DATA></TABLE></RESOURCE></VOTABLE>').encode()


def track(event=55507, ra=40.769, dec=.157):
    return ice.FIXED.pack(event,55041.9143812,ra,dec,.52,1412.53754462275,4)+b"IC59"


class TestIce(unittest.TestCase):
    def test_binary_units_and_overflows(self):
        payload=votable(ice.FIELDS,track())
        self.assertEqual(ice._parse(payload,1)[0],(55507,55041.9143812,40.769,.157,.52,1412.53754462275,"IC59"))
        for bad in (payload.replace(b'GeV',b'TeV'),votable(ice.FIELDS,track()[:-2]),votable(ice.FIELDS,track()*2),
                    votable(ice.FIELDS,track(),status="OVERFLOW"),payload.replace(b'encoding="base64"',b'href="https://example.invalid/" encoding="base64"')):
            with self.assertRaises(ValueError):
                ice._parse(bad,1)

    def test_empty_window_and_pagination(self):
        no=votable(ice.FIELDS,b"")
        both=votable(ice.FIELDS,track()+track(130068))
        with patch.object(ice,"http_bytes",side_effect=[both,no]) as request,patch.object(ice,"remember",return_value="icecube:fake"):
            got=ice.search_icecube_track_candidates(40.6696,-.0133,limit=1)
            self.assertEqual(got["next_after_event_number"],55507)
            self.assertEqual(got["results"][0]["data_kind"],"track_like_neutrino_candidate")
            empty=ice.search_icecube_track_candidates(40.6696,-.0133,limit=1,after_event_number=130068)
            self.assertEqual(empty["status"],"empty")
            self.assertIn("event_number>130068",request.call_args.kwargs["params"]["QUERY"])

    def test_off_cone_and_invalid_query(self):
        with patch.object(ice,"http_bytes",return_value=votable(ice.FIELDS,track(55507,60,5))) as call:
            self.assertEqual(ice.search_icecube_track_candidates(0,0,3)["status"],"invalid_request")
            self.assertEqual(ice.search_icecube_track_candidates(0,0,min_mjd=float("nan"))["status"],"invalid_request")
            call.assert_not_called()
            self.assertEqual(ice.search_icecube_track_candidates(40.6696,-.0133)["status"],"unexpected_response")
        self.assertAlmostEqual(ice._distance(359.9,0,.1,0),.2)

    def test_optical_xray_string_and_integer_id_profiles(self):
        fname=b"Crab"
        suffix=struct.pack(">i",len(fname))+fname+struct.pack(">dd",83.6331,22.0145)
        for cat, t, raw, expected in [("heasarc_chandra","int",struct.pack(">i",701),"701"),
                                     ("heasarc_xmm","char",struct.pack(">i",10)+b"0123456789","0123456789")]:
            d=votable([("obsid",t,None),("name","char",None),("ra","double","deg"),("dec","double","deg")],raw+suffix)
            self.assertEqual(heasarc_votable.observations(d,1,cat)[0]["obsid"],expected)
