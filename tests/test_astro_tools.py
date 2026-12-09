import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs

import astro_tools as a
from core import UpstreamError


class AstroToolsTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(a, "remember", side_effect=lambda source, native, record: f"{source}:handle")
        self.remember = patcher.start()
        self.addCleanup(patcher.stop)

    def test_simbad_alias_and_mirror_are_explicit(self):
        mock = [UpstreamError("test"), b"oid,main_id,ra,dec,otype,coo_bibcode\n42,M  31,10.68,41.27,G,2006AJ....131.1163S\n", b"id\nM 31\nNGC 224\n"]
        with patch.object(a, "http_bytes", side_effect=mock) as http:
            out = a.get_object_details("M 31")
        self.assertEqual(out["status"], "success")
        self.assertIn("mirror", out["warnings"][0])
        self.assertEqual(out["results"][0]["aliases"], ["M 31", "NGC 224"])
        self.assertEqual(out["results"][0]["product_id"], "42")
        self.assertEqual(out["results"][0]["record_id"], "simbad:handle")
        self.assertEqual(http.call_args_list[1].args[0], a.SIMBAD_MIRROR)
        self.assertIn("i.id='M  31'", http.call_args_list[1].kwargs["params"]["QUERY"])
        credit = out["results"][0]["attribution"]
        self.assertEqual(credit["database_licence"], "ODbL-1.0")
        self.assertEqual(credit["coordinate_reference"]["bibcode"], "2006AJ....131.1163S")

    def test_compact_messier_names_use_tap_canonical_padding(self):
        with patch.object(a, "http_bytes", return_value=b"oid,main_id\n") as http:
            for query, canonical in (("m1", "M   1"), ("M31", "M  31"), ("M110", "M 110"),
                                     ("M111", "M111"), ("NGC 224", "NGC 224")):
                self.assertEqual(a.search_astronomical_objects(name=query)["status"], "empty")
                self.assertIn(f"i.id='{canonical}'", http.call_args.kwargs["params"]["QUERY"])

    def test_bad_input_is_not_sent(self):
        with patch.object(a, "http_bytes") as http:
            self.assertEqual(a.search_astronomical_objects(name="x'; DROP TABLE basic")["status"], "error")
            self.assertEqual(a.search_astronomical_objects(ra_deg=14)["status"], "error")
            self.assertEqual(a.search_radio_observations(ra_deg=14, dec_deg=22, min_frequency_ghz=150, max_frequency_ghz=100)["status"], "error")
            self.assertEqual(a.get_sky_imagery(ra_deg=14, dec_deg=0, survey="https://evil.example/")["status"], "error")
        http.assert_not_called()

    def test_ned_uses_preferred_name_and_preserves_measured_values(self):
        data = b"prefname,pretype,ra,dec,z,zunc\nM 31,G,10.68,41.27,-0.001,0.0001\n"
        with patch.object(a, "http_bytes", return_value=data) as http:
            out = a.get_object_details("M 31", "ned")
        self.assertIn("NEDTAP.objdir", http.call_args.kwargs["params"]["QUERY"])
        self.assertEqual(out["results"][0]["redshift"], -0.001)

    def test_mast_filters_paging_and_rights(self):
        payload = {"status": "COMPLETE", "data": [{"obsid": 31, "obs_collection": "JWST", "dataRights": "PUBLIC"}], "paging": {"pagesFiltered": 2}}
        with patch.object(a, "http_json", return_value=payload) as req:
            out = a.search_telescope_observations(ra_deg=10, dec_deg=41, mission="JWST", start_date="2023-01-01", limit=1)
        sent = json.loads(req.call_args.kwargs["form"]["request"])
        self.assertEqual(sent["service"], "Mast.Caom.Filtered.Position")
        self.assertEqual(sent["params"]["filters"][0], {"paramName": "obs_collection", "values": ["JWST"]})
        self.assertEqual(out["next_page"], 2)
        self.assertEqual(out["results"][0]["access"], "public")

    def test_mast_products_only_keep_public_science_and_allowlisted_download(self):
        rows = {"status": "COMPLETE", "data": [{"obsid": 31, "dataRights": "PUBLIC"}]}
        products = {"status": "COMPLETE", "data": [
            {"dataURI": "https://example.com/foo.fits", "productType": "SCIENCE"},
            {"dataURI": "mast:JWST/product/private.fits", "productType": "SCIENCE", "dataRights": "PROPRIETARY"},
            {"dataURI": "mast:JWST/product/calibrated.fits", "productType": "SCIENCE"}
        ]}
        with patch.object(a, "http_json", side_effect=[rows, products]):
            out = a.search_telescope_observations(ra_deg=10, dec_deg=41, include_products=True)
        assets = out["results"][0]["products"]
        self.assertEqual(len(assets), 1)
        self.assertEqual(assets[0]["product_id"], "mast:JWST/product/calibrated.fits")
        self.assertEqual(urlsplit(assets[0]["assets"][0]["url"]).hostname, "mast.stsci.edu")

    def test_preview_verification_distinguishes_image_and_html(self):
        with patch.object(a, "http_bytes", side_effect=[b"GIF89a image", b"<html>not found</html>"]):
            valid = a.get_sky_imagery(ra_deg=30.125, dec_deg=-30.25, check_preview=True)
            invalid = a.get_sky_imagery(ra_deg=30.125, dec_deg=-30.25, check_preview=True)
        self.assertIs(valid["results"][0]["preview_verified"], True)
        self.assertEqual(invalid["status"], "partial")

    def test_dss_urls_advertise_formats_and_signed_sexagesimal_declination(self):
        out = a.get_sky_imagery(ra_deg=30.125, dec_deg=-30.25, angular_size_arcmin=2)
        assets = out["results"][0]["assets"]
        url = urlsplit(assets[0]["url"])
        params = parse_qs(url.query)
        self.assertEqual(url.hostname, "archive.stsci.edu")
        self.assertTrue(params["d"][0].startswith("-30 15"))
        self.assertEqual(params["f"], ["gif"])
        self.assertEqual(assets[1]["media_type"], "application/fits")

    def test_dss_and_dss_composite_are_noncommercial_reference_only(self):
        for survey in ("dss2_red","dss2_blue","dss2_ir","dss2_color"):
            d=a.get_sky_imagery(ra_deg=30,dec_deg=25,survey=survey)
            row=d["results"][0]
            self.assertFalse(row["commercial_reuse_permitted"])
            self.assertEqual(row["license"],"CC BY-NC-SA 4.0")
            self.assertEqual(row["use_policy"],a.DSS_RIGHTS)
            self.assertEqual(row["delivery"],"provider links only, not rehosted")
        self.assertNotIn("license",a.get_sky_imagery(ra_deg=30,dec_deg=25,survey="2mass_color")["results"][0])

    def test_alma_frequency_filter_and_seti_linkout(self):
        payload = b"member_ous_uid,proposal_id,data_rights,band_list\nuid://A002/X1/X2,2017.1.00001.S,Public,6\n"
        with patch.object(a, "http_bytes", return_value=payload) as http:
            out = a.search_radio_observations(ra_deg=10, dec_deg=41, band=6, min_frequency_ghz=100)
        query = http.call_args.kwargs["params"]["QUERY"]
        self.assertIn("data_rights='Public'", query)
        self.assertIn("em_min<=0.00299792458", query)
        self.assertEqual(out["results"][0]["product_id"], "uid://A002/X1/X2")
        self.assertEqual(a.search_radio_observations(source="breakthrough_listen")["status"], "partial")

    def test_registers_scoped_astro_tools(self):
        class Fake:
            names = []
            def tool(self, **kwargs):
                return lambda f: self.names.append(f.__name__)
        mcp = Fake()
        a.register(mcp)
        self.assertEqual(len(mcp.names), 6)
        self.assertIn("get_alma_dsharp_continuum", mcp.names)
        self.assertIn("get_sky_imagery", mcp.names)


if __name__ == "__main__":
    unittest.main()

