import json
import unittest
from unittest.mock import patch

from archive_tools import get_archive_access
from core import UpstreamError
from jaxa_catalogue import ENDPOINT, search_jaxa_collections

FIXTURE = b"""<csw:GetRecordsResponse xmlns:csw="http://www.opengis.net/cat/csw/3.0"
 xmlns:c2="http://www.opengis.net/cat/csw/2.0.2" xmlns:dc="http://purl.org/dc/elements/1.1/"
 xmlns:dct="http://purl.org/dc/terms/">
 <csw:SearchResults numberOfRecordsMatched="9" numberOfRecordsReturned="2" nextRecord="3">
 <c2:Record><dc:identifier>ADEOS_OCTS_L2_RTC_SST</dc:identifier>
 <dc:title>Sea Surface Temperature</dc:title><dct:modified>2023-02-14T00:00:00Z</dct:modified>
 <dct:references>https://external.invalid/private</dct:references></c2:Record>
 <c2:Record><dc:identifier>https://external.invalid/id</dc:identifier><dc:title>Unrelated</dc:title></c2:Record>
 </csw:SearchResults></csw:GetRecordsResponse>"""


class TestJaxaCatalogue(unittest.TestCase):
    def test_bounded_route_and_no_upstream_links(self):
        with patch("jaxa_catalogue.http_bytes", return_value=FIXTURE) as query, patch(
                "jaxa_catalogue.remember", return_value="jaxa:test"):
            answer = search_jaxa_collections("sea surface", 2)
        self.assertEqual(answer["status"], "partial")
        self.assertEqual(answer["next_position"], 3)
        self.assertEqual(answer["results"][0]["product_kind"], "collection_metadata")
        self.assertEqual(answer["results"][0]["title"], "Sea Surface Temperature")
        self.assertEqual(answer["results"][0]["metadata_modified"], "2023-02-14T00:00:00Z")
        self.assertEqual(answer["results"][0]["doi"], "10.57746/EO.01gs73ap5hwekq1tbqc58m3k41")
        self.assertEqual(answer["results"][0]["citation_url"], "https://eolp.jaxa.jp/ADEOS_OCTS_L2_RTC_SST.html")
        self.assertNotIn("external.invalid", json.dumps(answer))
        self.assertEqual(query.call_args.args[0], ENDPOINT)
        self.assertEqual(query.call_args.kwargs["params"]["startPosition"], 1)
        self.assertEqual(query.call_args.kwargs["params"]["maxRecords"], 2)

    @patch("jaxa_catalogue.remember", return_value="jaxa:test")
    @patch("jaxa_catalogue.http_bytes", return_value=FIXTURE.replace(b"RTC_SST", b"RTC_OTHER"))
    def test_unknown_collection_has_no_curated_citation(self, query, remember):
        answer = search_jaxa_collections("sst")
        self.assertNotIn("doi", answer["results"][0])
        self.assertNotIn("citation_url", answer["results"][0])

    @patch("jaxa_catalogue.http_bytes")
    def test_wrong_schema_unsafe_xml_and_outage_are_distinct(self, query):
        for fixture in (b"<html/>", b"not xml", b'<!DOCTYPE x [<!ENTITY x "y">]><x>&x;</x>'):
            query.return_value = fixture
            self.assertEqual(search_jaxa_collections("sst")["status"], "unexpected_response")
        query.side_effect = UpstreamError("upstream_unavailable", 503)
        self.assertEqual(search_jaxa_collections("sst")["upstream_status"], 503)

    @patch("jaxa_catalogue.http_bytes")
    def test_invalid_input_and_distinct_download_gate(self, query):
        with self.assertRaises(ValueError):
            search_jaxa_collections("sst&limit=1000000")
        with self.assertRaises(ValueError):
            search_jaxa_collections("sst", start_position=999)
        query.assert_not_called()
        self.assertEqual(get_archive_access("jaxa_gportal", "search")["status"], "no_user_credential_required")
        self.assertEqual(get_archive_access("jaxa_gportal", "download")["status"], "provider_portal_required")
