from datetime import date
import hashlib
import io
from unittest import TestCase
from unittest.mock import patch
from xml.sax.saxutils import escape

from PIL import Image

import gibs_modis as g


def caps():
    xml=['<Capabilities xmlns="http://www.opengis.net/wmts/1.0" xmlns:o="http://www.opengis.net/ows/1.1" version="1.0.0"><Contents>']
    for key,(name,_,_) in g.LAYERS.items():
        xml.append(f"""<Layer><o:Title>MODIS {key}</o:Title><o:Identifier>{name}</o:Identifier>
        <o:WGS84BoundingBox><o:LowerCorner>-180 -90</o:LowerCorner><o:UpperCorner>180 90</o:UpperCorner></o:WGS84BoundingBox>
        <Style><o:Identifier>default</o:Identifier></Style><Format>image/jpeg</Format>
        <TileMatrixSetLink><TileMatrixSet>250m</TileMatrixSet></TileMatrixSetLink>
        <Dimension><o:Identifier>Time</o:Identifier><o:UOM>ISO8601</o:UOM>
        <Value>2012-07-04/2012-07-10/P1D</Value><Value>2012-07-12</Value></Dimension>
        <ResourceURL resourceType="tile" format="image/jpeg" template="{escape(g._template(name))}"/></Layer>""")
    xml.append(f"<TileMatrixSet><o:Identifier>{g.MATRIX}</o:Identifier><o:SupportedCRS>{g.CRS}</o:SupportedCRS>")
    for z in range(9):
        w,h,_=g._grid(z)
        xml.append(f"""<TileMatrix><o:Identifier>{z}</o:Identifier><ScaleDenominator>{g.SCALE0/2**z}</ScaleDenominator>
        <TopLeftCorner>-180 90</TopLeftCorner><TileWidth>512</TileWidth><TileHeight>512</TileHeight>
        <MatrixWidth>{w}</MatrixWidth><MatrixHeight>{h}</MatrixHeight></TileMatrix>""")
    return ("".join(xml)+"</TileMatrixSet></Contents></Capabilities>").encode()


def jpg(size=(512,512), uniform=False):
    out=io.BytesIO()
    im=Image.new("RGB",size, (11,71,25))
    if not uniform:
        for x in range(25):
            for y in range(25):
                im.putpixel((x,y),(100,20,240))
    im.save(out,format="JPEG")
    return out.getvalue()


class GIBS(TestCase):
    def setUp(self):
        restore=patch.object(g,"_cached",None)
        restore.start()
        self.addCleanup(restore.stop)

    @patch("gibs_modis.remember",return_value="nasa_gibs:test")
    @patch("gibs_modis.http_bytes")
    def test_provider_grid_and_partial_edge_not_generic_grid(self,fetch,_):
        d=g.get_gibs_tile(date(2012,7,9),39,79,6)["results"][0]
        self.assertEqual(d["matrix_tile_bbox_deg"],[175.5,-90.0,180.0,-85.5])
        self.assertEqual((d["matrix_width"],d["matrix_height"]),(80,40))
        self.assertIsNone(d["day_advertised"])
        edge=g.get_gibs_tile(date(2012,7,9),0,1,0)["results"][0]
        self.assertEqual(edge["matrix_tile_bbox_deg"],[108,-198,396,90])
        self.assertEqual(edge["nominal_earth_bbox_deg"],[108,-90,180,90])
        with self.assertRaises(ValueError):
            g.get_gibs_tile(date(2012,7,9),0,3,1)
        fetch.assert_not_called()

    @patch("gibs_modis.remember",return_value="nasa_gibs:test")
    @patch("gibs_modis.http_bytes")
    def test_decode_and_reuse_small_parsed_capabilities(self,fetch,_):
        raw,im=caps(),jpg()
        fetch.side_effect=[raw,im,im]
        a=g.get_gibs_tile(date(2012,7,9),13,36,6,verify_bytes=True)["results"][0]
        b=g.get_gibs_tile(date(2012,7,9),13,36,6,"aqua",verify_bytes=True)["results"][0]
        self.assertEqual(a["product_kind"],"rendered")
        self.assertEqual(a["tile_byte_length"],len(im))
        self.assertTrue(a["tile_bytes_verified"])
        self.assertTrue(a["day_advertised"])
        self.assertEqual(a["nominal_earth_bbox_deg"],[-18.0,27.0,-13.5,31.5])
        self.assertEqual(a["native_jpeg_sha256"],hashlib.sha256(im).hexdigest())
        self.assertEqual(a["capabilities_sha256"],hashlib.sha256(raw).hexdigest())
        self.assertNotEqual(a["layer_attribution_url"],b["layer_attribution_url"])
        self.assertEqual(fetch.call_count,3)
        self.assertTrue(fetch.call_args.args[0].endswith("250m/6/13/36.jpeg"))

    @patch("gibs_modis.http_bytes")
    def test_never_substitute_nearby_day(self,fetch):
        fetch.return_value=caps()
        d=g.get_gibs_tile(date(2012,7,11),0,0,0,verify_bytes=True)
        self.assertEqual(d["status"],"date_not_advertised")
        fetch.assert_called_once_with(g.CAPABILITIES,cap=8_000_000)

    @patch("gibs_modis.http_bytes")
    def test_reject_service_profile_changes_before_fetching_tile(self,fetch):
        for broken in (caps().replace(b">320<",b">512<"),caps().replace(b"P1D",b"P1M"),
                       caps().replace(b"CRS84",b"CRS99"),caps().replace(b".jpeg",b".png"),
                       b'<!DOCTYPE a [<!ENTITY x "data">]><a>&x;</a>'):
            fetch.reset_mock()
            fetch.return_value=broken
            d=g.get_gibs_tile(date(2012,7,9),0,0,0,verify_bytes=True)
            self.assertEqual(d["status"],"unexpected_response")
            fetch.assert_called_once()

    @patch("gibs_modis.http_bytes")
    def test_jpeg_must_fully_decode_not_placeholder(self,fetch):
        for tile,status in [(b"\xff\xd8\xff","unexpected_response"),(jpg((64,64)),"unexpected_response"),
                            (jpg()[:128]+b"\xff\xd9","unexpected_response"),(jpg(uniform=True),"empty_tile")]:
            g._cached=None
            fetch.side_effect=[caps(),tile]
            self.assertEqual(g.get_gibs_tile(date(2012,7,9),0,0,0,verify_bytes=True)["status"],status)
