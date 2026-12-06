from io import BytesIO
import unittest
from unittest.mock import patch
from PIL import Image

from moon_trek import get_moon_trek_tile, LAYER, MATRIX, CRS
from hirise_ard import get_hirise_ard_sample, ASSET_BASE, COLL

CAPS=f'''<Capabilities xmlns="http://www.opengis.net/wmts/1.0" xmlns:o="http://www.opengis.net/ows/1.1" version="1.0.0">
<Contents><Layer><o:Identifier>{LAYER}</o:Identifier><Format>image/jpeg</Format><Style><o:Identifier>default</o:Identifier></Style>
<o:BoundingBox><o:LowerCorner>-180 -90</o:LowerCorner><o:UpperCorner>180 90</o:UpperCorner></o:BoundingBox>
<TileMatrixSetLink><TileMatrixSet>{MATRIX}</TileMatrixSet></TileMatrixSetLink></Layer>
<TileMatrixSet><o:Identifier>{MATRIX}</o:Identifier><o:SupportedCRS>{CRS}</o:SupportedCRS>
<TileMatrix><o:Identifier>0</o:Identifier><TopLeftCorner>-180 90</TopLeftCorner>
<MatrixWidth>2</MatrixWidth><MatrixHeight>1</MatrixHeight><TileWidth>256</TileWidth><TileHeight>256</TileHeight></TileMatrix>
</TileMatrixSet></Contents></Capabilities>'''.encode()
IDENT="ESP_094199_1825_RED"

class TestNativePlanetaryAssets(unittest.TestCase):
    @patch("moon_trek.remember",return_value="test")
    @patch("moon_trek.http_bytes")
    def test_lunar_validates_both_profile_and_complete_tile(self,fetch,_save):
        jpg=BytesIO()
        Image.new("L",(256,256),color=160).save(jpg,format="JPEG")
        fetch.side_effect=[CAPS,jpg.getvalue()]
        item=get_moon_trek_tile(col=1)["results"][0]
        self.assertEqual(item["lunar_bounds_lonlat_deg"],[0,-90,180,90])
        self.assertTrue(item["tile_bytes_verified"])
        self.assertEqual(item["product_kind"],"rendered")
        fetch.reset_mock()
        fetch.side_effect=[CAPS.replace(b"104903",b"4326")]
        self.assertEqual(get_moon_trek_tile()["status"],"unexpected_response")
        self.assertEqual(fetch.call_count,1)

    @patch("moon_trek.remember",return_value="test")
    @patch("moon_trek.http_bytes")
    def test_invalid_dimensions_and_no_unverified_bounds(self,fetch,_save):
        jpg=BytesIO()
        Image.new("L",(8,8)).save(jpg,format="JPEG")
        fetch.side_effect=[CAPS,jpg.getvalue()]
        self.assertEqual(get_moon_trek_tile()["status"],"unexpected_response")
        ref=get_moon_trek_tile(verify_bytes=False)["results"][0]
        self.assertIsNone(ref["lunar_bounds_lonlat_deg"])

    @patch("hirise_ard.raster_sample")
    @patch("hirise_ard.http_json")
    def test_unverified_licence_and_redirect_asset_fail_before_data_transfer(self,fetch,read):
        url=f"{ASSET_BASE}{IDENT}/{IDENT}.tif"
        p={"ssys:targets":["Mars"],"license":"CC0-1.0"}
        asset={"href":url,"roles":["data"],"type":"image/tiff; profile=cloud-optimized"}
        def feature(p,a):
            return {"id":IDENT,"collection":COLL,"type":"Feature","properties":p,"assets":{"image":a}}
        fetch.side_effect=[feature(p|{"license":"proprietary"},asset),feature(p,asset|{"href":url+"?user=1"})]
        for _ in range(2):
            self.assertEqual(get_hirise_ard_sample(IDENT)["status"],"unexpected_response")
        read.assert_not_called()
