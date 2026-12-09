from datetime import date
from unittest import TestCase
from unittest.mock import patch

from core import UpstreamError
from earth_tools import get_earth_imagery, search_earth_observations

D = (77.1, 28.5, 77.3, 28.72, date(2025, 1, 1), date(2025, 1, 15))
NATIVE = "S2A_43RGL_20250113_0_L2A"
REF = "earth_search:" + "e" * 24
PREVIEW = "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/preview.jpg"

def feature(collection="sentinel-2-c1-l2a", cloud=5):
    return {"id": NATIVE, "collection": collection,
            "geometry": None, "properties": {"eo:cloud_cover": cloud, "datetime": "2025-01-13T10:00:00Z"},
            "links": [{"rel": "self", "href": "https://bad.example"}],
            "assets": {"preview": {"href": PREVIEW, "roles": ["thumbnail"]},
                       "private": {"href": "http://127.0.0.1/metadata", "roles": ["data"]},
                       "signed": {"href": PREVIEW + "?signature=SECRET", "roles": ["thumbnail"]}}}

class EarthTests(TestCase):
    @patch("earth_tools.remember", return_value=REF)
    @patch("earth_tools.http_json")
    def test_search_query_and_filtered_assets(self, http, remember):
        http.return_value = {"features": [feature(), feature(cloud=34), feature(cloud=None)]}
        data = search_earth_observations(*D)
        self.assertEqual(data["status"], "success")
        self.assertEqual(http.call_args.kwargs["payload"]["query"], {"eo:cloud_cover": {"lte": 30}})
        self.assertEqual([x["product_id"] for x in data["results"]], [NATIVE])
        row = data["results"][0]
        self.assertEqual(row["product_ref"], REF)
        self.assertEqual([a["url"] for a in row["assets"]], [PREVIEW, None, None])
        self.assertIn("earth-search.aws.element84.com", row["source_url"])

    @patch("earth_tools.remember", return_value=REF)
    @patch("earth_tools.http_json")
    def test_stac_preserves_numeric_calibration_without_treating_boolean_as_scale(self, http, remember):
        row = feature()
        row["assets"]["red"] = {"href": PREVIEW, "raster:bands": [
            {"scale": 0.0001, "offset": -0.1, "nodata": 0, "spatial_resolution": 10,
             "data_type": "uint16", "unit": "1", "unexpected": "unused"},
            {"scale": False, "offset": "not provided"},
        ]}
        http.return_value = {"features": [row]}
        response = search_earth_observations(*D)
        asset = next(x for x in response["results"][0]["assets"] if x["asset_id"] == "red")
        self.assertEqual(asset["raster_bands"], [
            {"scale": 0.0001, "offset": -0.1, "nodata": 0, "spatial_resolution": 10,
             "data_type": "uint16", "unit": "1"}, {},
        ])

    @patch("earth_tools.remember", return_value="usgs_earthexplorer:"+"a"*24)
    @patch("earth_tools.http_json")
    def test_landsatlook_is_public_metadata_not_m2m_and_applies_cloud_filter(self, http, remember):
        from auth_rules import provider_access
        landsat = "landsat-c2l2-sr"
        http.return_value = {"features":[feature(landsat,5),feature(landsat,95),feature()],
                             "links":[{"rel":"next","href":"https://external.invalid/never-follow"}]}
        result = search_earth_observations(*D, source="usgs_earthexplorer", collection=landsat)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(len(result["results"]), 1)
        row = result["results"][0]
        self.assertEqual(row["provider_route"], "landsatlook_stac")
        self.assertEqual(row["access"], "metadata_public_only")
        self.assertTrue(all(not x["url"] for x in row["assets"]))
        self.assertEqual(http.call_args.args[0], "https://landsatlook.usgs.gov/stac-server/search")
        self.assertNotIn("headers", http.call_args.kwargs)
        self.assertEqual(http.call_count, 1)
        self.assertEqual(provider_access("usgs_earthexplorer","search","m2m")["status"], "credential_required")
        self.assertEqual(provider_access("usgs_earthexplorer","search","landsatlook_stac")["status"], "no_user_credential_required")

    @patch("earth_tools.remember", return_value=REF)
    @patch("earth_tools.http_json")
    def test_mixed_provider_failure_is_partial(self, http, remember):
        def mock(url, **kwargs):
            if "copernicus" in url:
                self.assertEqual(kwargs["payload"]["filter-lang"], "cql2-json")
                raise UpstreamError("rate_limited", 429)
            return {"features": [feature()]}
        http.side_effect = mock
        data = search_earth_observations(*D, providers=["earth_search", "copernicus"])
        self.assertEqual(data["status"], "partial")
        self.assertEqual(data["failures"][0]["upstream_status"], 429)
        self.assertEqual(len(data["results"]), 1)

    @patch("earth_tools.remember", return_value=REF)
    @patch("earth_tools.http_json")
    def test_asf_does_not_fabricate_cloud_cover(self, http, remember):
        http.return_value = {"features": [{"properties": {"sceneName": NATIVE, "platform": "Sentinel-1A"}}]}
        data = search_earth_observations(*D, source="asf")
        self.assertEqual(data["results"][0]["cloud_cover_percent"], None)
        self.assertIn("cloud cover is not enforced", " ".join(data["warnings"]))
        self.assertIn("POLYGON", http.call_args.kwargs["params"]["intersectsWith"])

    @patch("earth_tools.lookup")
    @patch("earth_tools.http_json")
    def test_stable_lookup_does_not_contact_upstream(self, http, lookup):
        lookup.return_value = {"source": "earth_search", "dataset_id": "sentinel-2-c1-l2a",
                               "assets": [{"url": PREVIEW, "roles": ["thumbnail"]}]}
        data = get_earth_imagery(REF)
        self.assertEqual(data["preview_urls"], [PREVIEW])
        http.assert_not_called()
        with self.assertRaises(ValueError):
            get_earth_imagery(REF, source="copernicus")

    @patch("earth_tools.http_json")
    def test_rejects_url_and_bad_bounds_before_io(self, http):
        with self.assertRaises(ValueError):
            get_earth_imagery("https://example.org/a")
        with self.assertRaises(ValueError):
            search_earth_observations(75, 28, 82, 29, D[4], D[5])
        http.assert_not_called()

    @patch("earth_tools.remember", return_value=REF)
    @patch("earth_tools.http_json")
    def test_asf_exact_product_detail(self, http, remember):
        ident = NATIVE + "-RAW"
        http.return_value = {"features": [{"properties": {"sceneName": NATIVE, "fileID": ident}}]}
        data = get_earth_imagery(ident, source="asf")
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["product"]["product_id"], ident)
        self.assertEqual(http.call_args.kwargs["params"], {"product_list": ident, "output": "geojson"})

    @patch("earth_tools.remember", return_value=REF)
    @patch("earth_tools.http_json")
    def test_asf_grd_hd_zip_is_exact_and_link_only(self, http, remember):
        scene = "S1A_IW_GRDH_1SDV_20240102T123456_20240102T123521_012345_ABCDEF_AB12"
        ident = scene + "-GRD_HD"
        expected = "https://datapool.asf.alaska.edu/GRD_HD/SA/" + scene + ".zip"
        props = {"sceneName": scene, "fileID": ident, "platform": "Sentinel-1A",
                 "startTime": "2024-01-02T12:34:56Z", "processingLevel": "GRD_HD", "url": expected}
        http.return_value = {"features": [{"properties": props}]}
        row = get_earth_imagery(ident, source="asf")["product"]
        self.assertEqual(row["assets"], [{"asset_id": "product", "url": expected, "access": "earthdata_login"}])
        self.assertEqual(row["attribution"], "Copernicus Sentinel data 2024")
        self.assertIn("Earthdata", row["access_note"])
        self.assertEqual(http.call_count, 1)
        for bad in (expected + "?unexpected=value", expected.replace("AB12.zip", "AB13.zip")):
            props["url"] = bad
            unrouted = get_earth_imagery(ident, source="asf")["product"]
            self.assertEqual(unrouted["assets"], [])
            self.assertNotIn("rights_reference", unrouted)
        props.update(url=expected, startTime="2025-01-02T12:34:56Z")
        self.assertNotIn("attribution", get_earth_imagery(ident, source="asf")["product"])

    def test_sentinel_policy_applies_only_to_exact_public_collection_and_uses_utc_year(self):
        from earth_tools import sentinel_c1_rights, S2_C1, S2_DATA_NOTICE
        d=sentinel_c1_rights("earth_search",S2_C1,"2025-01-01T00:14:00+01:00",modified=True)
        self.assertEqual(d["attribution"],"Contains modified Copernicus Sentinel data 2024")
        self.assertEqual(d["rights_reference"],S2_DATA_NOTICE)
        self.assertEqual(sentinel_c1_rights("earth_search",S2_C1,"2024-01-02T14:00:00Z")["attribution"],
                         "Copernicus Sentinel data 2024")
        self.assertNotIn("attribution",sentinel_c1_rights("earth_search",S2_C1,"2024-01-01T00:00:00"))
        self.assertEqual(sentinel_c1_rights("copernicus",S2_C1,"2025-01-01"),{})
        self.assertEqual(sentinel_c1_rights("earth_search","cop-dem-glo-30","2025-01-01"),{})

    @patch("earth_tools.remember", return_value="planetary_computer:" + "a" * 24)
    @patch("earth_tools.http_json")
    def test_planetary_sentinel_credit_does_not_enable_asset_links(self, http, remember):
        row = feature("sentinel-2-l2a")
        row["assets"]["B04"] = {"href": "https://sentinel2l2a01.blob.core.windows.net/sentinel2-l2/B04.tif?opaque=fixture",
                               "roles": ["data"]}
        http.return_value = row
        product = get_earth_imagery(NATIVE, source="planetary_computer")["product"]
        self.assertEqual(product["attribution"], "Copernicus Sentinel data 2025")
        self.assertEqual(product["provider_route"], "planetary_computer_sentinel2_stac")
        self.assertEqual(product["access"], "metadata_public_signed_download")
        self.assertTrue(all(a["url"] is None for a in product["assets"]))
        self.assertNotIn("opaque=fixture", str(product))
        http.return_value = feature("sentinel-1-rtc")
        outside = get_earth_imagery(NATIVE, source="planetary_computer", dataset_id="sentinel-1-rtc")["product"]
        self.assertNotIn("rights_reference", outside)
        self.assertNotIn("attribution", outside)
