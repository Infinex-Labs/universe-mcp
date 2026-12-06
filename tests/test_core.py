import json
import unittest
from datetime import date
from unittest.mock import patch
from verify import match, read_registry
from server import search_earth_observations, search_exoplanets, discover_datasets, get_source_status

class CoreTests(unittest.TestCase):
    def test_registry(self):
        rows=read_registry()
        self.assertEqual(len(rows),46)
        self.assertEqual(len({r["id"] for r in rows}),len(rows))
    def test_verifier(self):
        self.assertTrue(match("json",b'{"data":[{"a":"hello"}]}',"data.0.a=hello"))
        self.assertFalse(match("json",b'{"data":[{"a":"no"}]}',"data.0.a=hello"))
        self.assertTrue(match("xml",b'<a xmlns="urn:test"><b/></a>',"a/b"))
        self.assertFalse(match("xml",b'<!DOCTYPE a><a><b/></a>',"a/b"))
        self.assertTrue(match("csv",b'col1,col2\nvalue,9\n',"col1"))
        self.assertFalse(match("csv",b'col1,col2\n',"col1"))
    def test_discovery(self):
        first=discover_datasets("earth",limit=2)
        self.assertEqual(first["next_cursor"],2)
        self.assertNotEqual(first["results"],discover_datasets("earth",cursor=2,limit=2)["results"])
        self.assertEqual(get_source_status("unknown")["status"],"empty")
    def test_bounds(self):
        d=date(2024,1,1)
        with self.assertRaises(ValueError):
            search_earth_observations(-180,-90,180,90,d,d)
        with self.assertRaises(ValueError):
            search_exoplanets(float("nan"))
    @patch("server.http_json")
    def test_exoplanet(self,fetch):
        fetch.return_value=[{"pl_name":"Proxima Cen b","sy_dist":1.3}]
        result=search_exoplanets(2)
        self.assertEqual(result["results"][0]["planet_status"],"confirmed")
        self.assertIn("sy_dist <= 2.000000",result["query"])
if __name__=="__main__":
    unittest.main()
