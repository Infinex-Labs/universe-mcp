import unittest
from unittest.mock import patch

from archive_tools import NASA_LUNAR_ASSET_ROOT, NASA_LUNAR_IMAGE, NASA_LUNAR_ORIGINAL, get_nasa_image


class NasaLunarImageTest(unittest.TestCase):
    @staticmethod
    def catalogue(url=NASA_LUNAR_ORIGINAL):
        return {"collection": {"items": [{
            "href": NASA_LUNAR_ASSET_ROOT + "collection.json",
            "data": [{"nasa_id": NASA_LUNAR_IMAGE, "media_type": "image", "center": "JSC",
                      "date_created": "1969-07-20T00:00:00Z", "title": "Lunar science fixture"}],
            "links": [{"href": url, "rel": "canonical", "render": "image"}],
        }]}}

    @patch("archive_tools.http_bytes")
    @patch("archive_tools.http_json")
    def test_no_unreviewed_original_or_alternate_host(self, metadata, fetch):
        with self.assertRaises(ValueError):
            get_nasa_image("any other photo", verify_original=True)
        metadata.assert_not_called()
        metadata.return_value = self.catalogue("https://images-assets.nasa.gov.example.invalid/image.jpg")
        self.assertEqual(get_nasa_image(NASA_LUNAR_IMAGE, verify_original=True)["status"], "unexpected_response")
        fetch.assert_not_called()

    @patch("archive_tools.http_bytes", return_value=b"not an image")
    @patch("archive_tools.http_json")
    def test_bad_original_fails_closed(self, metadata, fetch):
        metadata.return_value = self.catalogue()
        self.assertEqual(get_nasa_image(NASA_LUNAR_IMAGE.upper(), verify_original=True)["status"], "unexpected_response")
        self.assertEqual(fetch.call_args.args, (NASA_LUNAR_ORIGINAL,))
        self.assertEqual(fetch.call_args.kwargs["cap"], 5_000_000)
