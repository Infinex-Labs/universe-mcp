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
        self.assertEqual(len(failed),47+len(SCENARIOS))
        self.assertIn("project_license: maintainer-approved software license pending",failed)
        self.assertIn("local_clean_install: acceptance not verified",failed)
        self.assertIn("local_claude_code: acceptance not verified",failed)
        self.assertIn("local_codex: acceptance not verified",failed)
        self.assertNotIn("remote_claude: acceptance not verified",failed)

    def test_local_client_registration_alone_does_not_pass(self):
        failed=assess({},{"local_codex":{"status":"verified","evidence":"config registration only",
                                      "client_version":"Codex","transport":"stdio"}})
        self.assertIn("local_codex: requires actual local stdio client version and successful named tool call",failed)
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
        fetch.return_value={"success":True,"result":{"count":1,"results":[
            {"id":"cd05a161-3172-4e80-9654-a9e11fbbd3c6","name":"dust","title":"Dust",
             "license_title":"Not specified","maintainer_email":"test@example.invalid"}]}}
        r=a.search_nasa_datasets("cosmic dust",limit=1)
        self.assertEqual(r["results"][0]["license"],"Not specified")
        self.assertNotIn("test@example.invalid",json.dumps(r))
