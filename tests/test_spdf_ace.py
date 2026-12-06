from datetime import datetime, timezone, timedelta
import json
import unittest
from unittest.mock import patch

from spdf_ace import get_space_plasma_timeseries

START=datetime(2009,6,1,tzinfo=timezone.utc)
END=START+timedelta(minutes=1)
TIME={"name":"Time","type":"isotime","length":24,"units":"UTC","fill":None}
MAG={"name":"Magnitude","type":"double","units":"nT","fill":"-1.0E31"}
VEC={"name":"BGSEc","type":"double","units":"nT","size":[3],"fill":"-1.0E31"}
STAMP="2009-06-01T00:00:09.000Z"

def body(rows,columns=(TIME,MAG)):
    return json.dumps({"HAPI":"2.0","status":{"code":1200},"format":"json","parameters":list(columns),"data":rows}).encode()

class ACETests(unittest.TestCase):
    @patch("spdf_ace.remember",return_value="test")
    @patch("spdf_ace.http_bytes")
    def test_native_values_quality_and_identity(self,fetch,save):
        fetch.return_value=body([[STAMP,-1e31,[-1e31,2.0,-4.2]],
                                 ["2009-06-01T00:00:25.000Z",700.0,[0,0,1]]],(TIME,MAG,VEC))
        out=get_space_plasma_timeseries(START,END,include_gse_vector=True)
        item=out["results"][0]
        self.assertEqual(item["vector_frame"],"GSE")
        self.assertEqual(item["measured_units"],"nT")
        self.assertEqual(item["samples"][0]["gse_xyz_nt"],[None,2.0,-4.2])
        self.assertIsNone(item["samples"][0]["magnitude"])
        self.assertEqual(item["samples"][0]["magnitude_quality"],"fill")
        self.assertEqual(item["samples"][1]["magnitude_quality"],"out_of_provider_valid_range")
        self.assertEqual(fetch.call_args.kwargs["params"]["time.min"],"2009-06-01T00:00:00.000Z")
        limited=get_space_plasma_timeseries(START,END,include_gse_vector=True,limit=1)
        self.assertTrue(limited["truncated"])
        self.assertNotEqual(limited["results"][0]["product_id"],item["product_id"])

    @patch("spdf_ace.http_bytes")
    def test_tightly_scoped_malformed_provider_empty(self,fetch):
        fetch.return_value=body([]).replace(b'"data": []}',b'"data": [ , "status": {"code":1201,"message":"OK - no data for time range"}}')
        out=get_space_plasma_timeseries(START,END)
        self.assertEqual((out["status"],out["hapi_status_code"]),("empty",1201))
        fetch.return_value=fetch.return_value.replace(b"1201",b"1400")
        self.assertEqual(get_space_plasma_timeseries(START,END)["status"],"unexpected_response")

    @patch("spdf_ace.http_bytes")
    def test_reject_metadata_drift_invalid_data_or_cadence_order(self,fetch):
        for payload in (body([[STAMP,2]],(TIME,dict(MAG,units="T"))),
                        body([[STAMP,2],[STAMP,3]]),
                        body([["2009-06-01T00:01:00.000Z",2]]),
                        body([[STAMP,True]]),body([[STAMP,float("nan")]])):
            fetch.return_value=payload
            self.assertEqual(get_space_plasma_timeseries(START,END)["status"],"unexpected_response")

    @patch("spdf_ace.http_bytes")
    def test_reject_sub_millisecond_ambiguous_or_unbounded_times_before_fetch(self,fetch):
        for start,end in ((START.replace(tzinfo=None),END),(START,START+timedelta(days=1)),
                          (START+timedelta(microseconds=1),END),(END,START)):
            with self.assertRaises(ValueError):
                get_space_plasma_timeseries(start,end)
        fetch.assert_not_called()
