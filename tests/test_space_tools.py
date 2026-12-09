import json
import unittest
from datetime import date
from unittest.mock import patch

from space_tools import (
    get_ephemeris, get_planetary_data, get_solar_activity, get_space_weather, register,
    search_asteroids, search_launches, search_missions, search_technical_reports,
)

DAY = date(2024, 5, 10)


class SpaceToolsTests(unittest.TestCase):
    def setUp(self):
        p = patch("space_tools.remember", side_effect=lambda source, native_id, record: f"{source}:{native_id}")
        self.addCleanup(p.stop)
        p.start()
        p = patch("space_tools.http_json")
        self.addCleanup(p.stop)
        self.upstream = p.start()

    def test_registration(self):
        names = []
        class Fake:
            def tool(self, *, structured_output):
                return lambda fn: names.append(fn.__name__)
        register(Fake())
        self.assertEqual(set(names), {"get_planetary_data", "get_solar_activity", "get_space_weather",
                                      "search_asteroids", "get_ephemeris", "search_missions",
                                      "search_launches", "search_technical_reports"})

    def test_planetary_never_substitutes_body(self):
        self.upstream.return_value = {"features": [
            {"id":"m1", "collection":"mars", "properties":{"ssys:targets":["Mars"]}},
            {"id":"v1", "collection":"venus", "properties":{"ssys:targets":["Venus"]}},
        ]}
        rows = get_planetary_data("mars")["results"]
        self.assertEqual([r["product_id"] for r in rows], ["m1"])
        self.assertEqual(rows[0]["record_id"], "usgs_astrogeology:m1")

    def test_pds_rejects_arbitrary_identifier(self):
        with self.assertRaises(ValueError):
            get_planetary_data(product_id="https://other.invalid")
        self.upstream.assert_not_called()

    def test_pds_record(self):
        self.upstream.return_value = {"id":"urn:nasa:pds:example::1", "type":"Product_Observational", "targets":[{"id":"mars"}]}
        self.assertEqual(get_planetary_data(product_id="urn:nasa:pds:example")["results"][0]["source"], "nasa_pds")

    def test_donki_and_date_bounds(self):
        self.upstream.return_value = [{"flrID":"a", "beginTime":"2024-05-10T02:00Z", "classType":"M1.3"},
                                      {"flrID":"b"}]
        r = get_solar_activity(DAY, DAY, limit=1)
        self.assertEqual(r["status"], "partial")
        self.assertEqual(r["results"][0]["product_id"], "a")
        with self.assertRaises(ValueError):
            get_solar_activity(date(2024, 1, 1), DAY)

    def test_donki_flare_version_and_catalogue_context(self):
        self.upstream.return_value = [{
            "flrID": "fixture", "link": "https://ccmc.gsfc.nasa.gov/DONKI/view/FLR/123/-1",
            "versionId": 2, "catalog": "M2M_CATALOG", "activeRegionNum": 13842,
            "note": "upstream text not copied"
        }]
        r = get_solar_activity(DAY, DAY)
        row, = r["results"]
        self.assertEqual(row["source_url"], "https://ccmc.gsfc.nasa.gov/DONKI/events/123/2/")
        self.assertEqual(row["native_version"], 2)
        self.assertEqual(row["event_status"], "historical_research_catalogue")
        self.assertIn("not an operational alert", r["warnings"][0])
        self.assertNotIn("note", row)
        self.upstream.return_value[0]["link"] = "https://ccmc.gsfc.nasa.gov.evil.invalid/DONKI/view/FLR/123/-1"
        row, = get_solar_activity(DAY, DAY)["results"]
        self.assertTrue(row["source_url"].startswith("https://ccmc.gsfc.nasa.gov/DONKI-API/get/FLR?"))
        self.assertNotIn("native_version", row)

    def test_donki_bad_identifiers_are_not_empty_results(self):
        for body in ([None], [{"flrID": 23}], [{"flrID": ""}]):
            self.upstream.return_value = body
            self.assertEqual(get_solar_activity(DAY, DAY)["status"], "error")

    def test_noaa_observation_status(self):
        fixture = [{"time_tag":"2024-05-10T00:00:00", "kp":3, "observed":"observed", "noaa_scale":None},
                   {"time_tag":"2024-05-10T03:00:00", "kp":4, "observed":"predicted", "noaa_scale":None}]
        with patch("space_tools.http_bytes", return_value=json.dumps(fixture).encode()):
            row, = get_space_weather("predicted")["results"]
        self.assertIsNone(row["observed_at"])
        self.assertEqual(row["observation_type"], "predicted")
        self.assertEqual(row["valid_at"], "2024-05-10T03:00:00Z")

    def test_jpl_date_table(self):
        self.upstream.return_value = {"signature":{"source":"NASA/JPL Horizons API","version":"1.2"},
                                      "result":"""
Target body name: Mars (499) {source: mar099}
Center body name: Earth (399) {source: DE441}
Center-site name: GEOCENTRIC
Date__(UT)__HR:MN, , , R.A._(a-app), DEC_(a-app),
$$SOE
2024-May-10 00:00, , , 7.09591, 1.70224,
2024-May-11 00:00, , , 7.2, 1.8,
$$EOE
"""}
        r = get_ephemeris("Mars", DAY, DAY)
        self.assertEqual(r["results"], [{"valid_at":"2024-May-10 00:00", "ra_deg":7.09591, "dec_deg":1.70224}])
        self.assertEqual(self.upstream.call_args.kwargs["params"]["CENTER"], "'500@399'")
        self.assertEqual(self.upstream.call_args.kwargs["params"]["CAL_TYPE"], "GREGORIAN")
        fixture = self.upstream.return_value["result"]
        for a,b in (("Earth (399)", "Earth (3)"), ("Mars (499)", "Jupiter (599)"),
                    ("2024-May-11", "2024-May-10"), ("7.09591", "nan"),
                    ("R.A._(a-app)", "R.A._(ICRF)")):
            self.upstream.return_value["result"] = fixture.replace(a,b)
            self.assertEqual(get_ephemeris("Mars", DAY, DAY)["status"], "error")
        with self.assertRaises(ValueError):
            get_ephemeris("ISS", DAY, DAY)

    def test_asteroid_designation(self):
        self.upstream.return_value = {"object":{"kind":"an","des":"1","fullname":"Ceres","neo":False},
                                      "orbit":{"elements":[{"name":"e","value":"0.08","sigma":"1e-6"}]}}
        r = search_asteroids("Ceres")
        self.assertEqual(r["results"][0]["orbit_elements"][0]["uncertainty"], "1e-6")
        self.assertEqual(search_asteroids("Ceres", near_earth_only=True)["status"], "empty")

    def test_launch_filter_and_pagination(self):
        uuid = "d0fa4bb2-80ea-4808-af08-7785dde53bf6"
        self.upstream.return_value = {"results":[{"id":"a","name":"NROL-9"},
                                                   {"id":"bad/url","name":"Other"},
                                                   {"id":uuid,"url":"https://do-not-follow.example",
                                                    "name":"Webb","mission":{"type":"Astrophysics","description":"civilian mission"}}],
                                      "next":"https://do-not-follow.example"}
        r = search_launches(limit=3)
        self.assertEqual([x["product_id"] for x in r["results"]], [uuid])
        self.assertEqual(r["results"][0]["source_url"], "https://ll.thespacedevs.com/2.3.0/launches/"+uuid+"/")
        self.assertEqual(r["next_cursor"], 3)
        self.assertNotIn("description", r["results"][0])
        self.assertNotIn("offset", self.upstream.call_args.kwargs["params"])

    def test_reports_public_metadata_only(self):
        self.upstream.return_value = {"results":[
            {"id":123,"title":"Rocket nozzle modelling","abstract":"Guidance for a missile system"},
            {"id":321,"title":"Heat shield materials","abstract":"Civilian work","downloads":[{"url":"opaque"}]},
        ], "stats":{"total":2}}
        r = search_technical_reports("thermal materials")
        self.assertEqual([x["product_id"] for x in r["results"]], ["321"])
        self.assertNotIn("downloads", r["results"][0])

    def test_exact_ntrs_lunar_citation_only_exposes_public_catalogue(self):
        citation = "19700000726"
        self.upstream.return_value = {
            "id": 19700000726, "title": "Apollo 11 - Preliminary science report",
            "otherReportNumbers": ["NASA-SP-214"], "distribution": "PUBLIC",
            "disseminated": "DOCUMENT_AND_METADATA",
            "copyright": {"determinationType": "GOV_PUBLIC_USE_PERMITTED",
                          "containsThirdPartyMaterial": False},
            "downloads": [{"name": citation + ".pdf", "draft": False, "mimetype": "application/pdf",
                           "links": {"original": f"/api/citations/{citation}/downloads/{citation}.pdf"}}],
        }
        r = search_technical_reports(citation_id=citation)
        row, = r["results"]
        self.assertTrue(row["pdf_catalogued"])
        self.assertEqual(row["report_number"], "NASA-SP-214")
        self.assertEqual(row["source_url"], "https://ntrs.nasa.gov/citations/" + citation)
        self.assertNotIn("downloads", row)
        self.assertEqual(row["archive_copy"]["kind"], "separate_archive_copy")
        self.assertEqual(row["archive_copy"]["pdf_url"], "https://www.lpi.usra.edu/lunar/documents/NASA-SP-214.pdf")
        self.assertIn("did not retrieve PDF bytes", r["warnings"][0])
        self.upstream.return_value["downloads"][0]["links"]["original"] = "https://other.invalid/report.pdf"
        bad = search_technical_reports(citation_id=citation)["results"][0]
        self.assertFalse(bad["pdf_catalogued"])
        self.assertIsNone(bad["archive_copy"])
        self.upstream.return_value["copyright"]["containsThirdPartyMaterial"] = True
        self.assertEqual(search_technical_reports(citation_id=citation)["status"], "rights_restricted")
        self.upstream.return_value["id"] = 123
        self.assertEqual(search_technical_reports(citation_id=citation)["status"], "error")

    def test_exact_ntrs_rejects_arbitrary_requests(self):
        for opts in ({"citation_id": "../downloads"}, {"citation_id": "19700000726", "query": "Moon"},
                     {"citation_id": "19700000726", "offset": 5}):
            with self.assertRaises(ValueError):
                search_technical_reports(**opts)
        self.upstream.assert_not_called()


if __name__ == "__main__":
    unittest.main()
