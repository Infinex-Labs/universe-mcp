import json
import unittest
from datetime import date,datetime,timezone,timedelta
from unittest.mock import patch
from pds_reuse import search_pds_collections,clean_urn
from release_check import assess,SCENARIOS
import archive_tools as a

class ArchiveAndReleaseTests(unittest.TestCase):
    def test_release_gates_default_red(self):
        failed=assess({}, {})
        self.assertEqual(len(failed),46+len(SCENARIOS))
        self.assertIn("remote_claude: acceptance not verified",failed)
    @patch("pds_reuse.http_json")
    def test_licensed_pds_helper_safe_filter(self,request):
        rid="urn:nasa:pds:test:collection::1.0"
        request.return_value={"data":[{"lidvid":rid,"title":"Test"}]}
        value=search_pds_collections(target="urn:nasa:pds:context:target:planet.mars::1.2")
        query=request.call_args.kwargs["params"]["q"]
        self.assertIn('ref_lid_target eq "urn:nasa:pds:context:target:planet.mars"',query)
        self.assertEqual(value["results"][0]["product_id"],rid)
        with self.assertRaises(ValueError):
            search_pds_collections(target='urn:nasa:pds:context:target:planet.mars") OR x')
    @patch("archive_tools.http_json")
    def test_metadata_never_returns_maintainer_email(self,fetch):
        fetch.return_value={"success":True,"result":{"results":[{"id":"1","name":"dust","title":"Dust",
                                  "license_title":"Not specified","maintainer_email":"test@example.invalid"}]}}
        r=a.search_nasa_datasets("cosmic dust",limit=1)
        self.assertEqual(r["results"][0]["license"],"Not specified")
        self.assertNotIn("test@example.invalid",json.dumps(r))
