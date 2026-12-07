"""Offline contract with synthetic NED-shaped responses."""
import unittest
from unittest.mock import patch

import ned_redshifts as n


def response():
    fields = "".join(
        f'<FIELD ID="{key}" datatype="{kind}"' + (f' unit="{unit}"' if unit else "") + "/>"
        for key, kind, unit in n.FIELDS
    )
    cells = "".join(f"<TD>{x}</TD>" for x in [
        1, "-0.002", "", "-599.584916", "", "S", "UN", "?", "Optical", "2001TEST..001...01A", "1"
    ])
    return f'''<VOTABLE><RESOURCE type="results">
    <TABLE name="RedshiftsOfObject" ID="redshifts" nrows="1">
    <GROUP ID="QUERY"><PARAM name="TARGET" value="Example"/><PARAM name="MAXREC" value="1"/></GROUP>
    <GROUP ID="RESPONSE"><PARAM name="QUERY_STATUS" value="OK"/>
    <PARAM name="RECORDS_AVAILABLE" value="2"/><PARAM name="RECORDS_RETURNED" value="1"/></GROUP>
    {fields}<DATA><TABLEDATA><TR>{cells}</TR></TABLEDATA></DATA>
    </TABLE></RESOURCE></VOTABLE>'''.encode()


class NedRedshiftContract(unittest.TestCase):
    @patch.object(n, "http_bytes", return_value=response())
    def test_preserves_signed_data_blank_uncertainty_flags_and_origin(self, fetch):
        out = n.get_ned_redshift_measurements("Example", 1)
        self.assertEqual(out["status"], "success")
        self.assertEqual(out["reference_frame"], "heliocentric")
        self.assertTrue(out["truncated"])
        m, = out["measurements"]
        self.assertEqual(m["heliocentric_z"], -.002)
        self.assertIsNone(m["z_uncertainty"])
        self.assertEqual(m["quality_flag"], "?")
        self.assertTrue(m["fiducial"])
        self.assertEqual(m["bibcode"], "2001TEST..001...01A")
        self.assertEqual(fetch.call_args.args, (n.URL,))
        self.assertEqual(fetch.call_args.kwargs["params"], {"TARGET": "Example", "MAXREC": 1})

    @patch.object(n, "http_bytes")
    def test_no_call_for_unbounded_or_invalid_request(self, fetch):
        for target, limit in (("", 1), ("X\nY", 1), ("Example", 61), ("Example", True)):
            self.assertEqual(n.get_ned_redshift_measurements(target, limit)["code"], "invalid_request")
        fetch.assert_not_called()

    @patch.object(n, "http_bytes")
    def test_bad_schema_or_content_is_not_reported_as_empty(self, fetch):
        raw = response()
        for bad in (b"<html/>", b'<VOTABLE>' + b" " * n.CAP,
                    b'<!DOCTYPE VOTABLE [<!ENTITY test "x">]>' + raw,
                    raw.replace(b"Example", b"Other"), raw.replace(b"km/s", b"m/s"),
                    raw.replace(b"-0.002", b"NaN"), raw.replace(b"<TABLEDATA>", b"<BINARY>"),
                    raw.replace(b'nrows="1"', b'nrows="2"')):
            fetch.return_value = bad
            self.assertEqual(n.get_ned_redshift_measurements("Example", 1)["code"], "invalid_upstream_payload")

    @patch.object(n, "http_bytes")
    def test_only_known_resolution_fault_is_empty(self, fetch):
        el = b'<VOTABLE><RESOURCE type="results"><PARAM name="QUERY_STATUS" value="ERROR"><DESCRIPTION>%s</DESCRIPTION></PARAM></RESOURCE></VOTABLE>'
        fetch.return_value = el % b"Failed to resolve input object name (6)"
        self.assertEqual(n.get_ned_redshift_measurements("Example")["reason"], "unresolved_target")
        fetch.return_value = el % b"Something else failed"
        self.assertEqual(n.get_ned_redshift_measurements("Example")["code"], "invalid_upstream_payload")
