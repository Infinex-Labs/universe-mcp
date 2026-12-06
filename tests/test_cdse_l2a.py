from copy import deepcopy
from datetime import date
import json
from unittest import TestCase
from unittest.mock import patch

from earth_tools import _stac_record, get_earth_imagery, search_earth_observations
from cdse_l2a import COLLECTION, DOWNLOAD_PREFIX, NOTICE

ID="S2B_MSIL2A_20251020T052749_N0511_R105_T43RGM_20251020T074259"
UUID="b2fc661e-ca8c-4e4c-91c9-5d18d6fad9fd"
REF="copernicus:"+"b"*24

def scene():
    return {"id":ID,"collection":COLLECTION,"bbox":[77,27,78,29],
            "properties":{"datetime":"2025-10-20T05:27:49.024000Z","platform":"sentinel-2b","eo:cloud_cover":0.,
                          "processing:level":"L2","grid:code":"MGRS-43RGM"},
            "assets":{"Product":{"href":DOWNLOAD_PREFIX+UUID+")/$value","type":"application/zip",
                                 "auth:refs":["oidc"],"file:size":1204245180,"file:local_path":ID+".SAFE.zip"},
                      "B04_10m":{"href":"s3://protected.invalid/key","type":"image/jp2","gsd":10,"data_type":"uint16",
                                 "raster:scale":0.0001,"raster:offset":-0.1,"nodata":0,
                                 "alternate":{"https":{"href":"https://protected.invalid/?token=DO_NOT_COPY"}}},
                      "SCL_20m":{"type":"image/jp2","gsd":20,"data_type":"uint8","nodata":0}}}


class CdseTests(TestCase):
    @patch("earth_tools.remember",return_value=REF)
    @patch("earth_tools.http_json")
    def test_public_search_exact_metadata_and_no_download(self,http,remember):
        http.side_effect=[{"features":[scene()]},scene()]
        response=search_earth_observations(77.171,28.678,77.178,28.685,date(2025,10,20),date(2025,10,20),
                                           source="copernicus",max_cloud_percent=1)
        self.assertEqual(response["status"],"success")
        self.assertEqual(http.call_args.kwargs["payload"]["filter"]["op"],"<=")
        result=response["results"][0]
        self.assertEqual(result["attribution"],"Copernicus Sentinel data 2025")
        self.assertEqual(result["licence"],NOTICE)
        self.assertEqual(result["mgrs_tile"],"43RGM")
        self.assertEqual(result["processing_baseline"],"05.11")
        self.assertEqual(result["science_file_access"]["product_uuid"],UUID)
        self.assertEqual(result["science_file_access"]["status"],"sign_in_required")
        self.assertFalse(result["science_file_access"]["fetched"])
        self.assertNotIn("DO_NOT_COPY",json.dumps(result))
        self.assertNotIn(DOWNLOAD_PREFIX,json.dumps(result))
        self.assertTrue(all(a["url"] is None for a in result["assets"]))
        b04=next(a for a in result["assets"] if a["asset_id"]=="B04_10m")
        self.assertEqual(b04["raster_bands"],[{"spatial_resolution":10,"data_type":"uint16",
                                              "scale":0.0001,"offset":-0.1,"nodata":0}])
        exact=get_earth_imagery(ID,source="copernicus",dataset_id=COLLECTION)
        self.assertEqual(exact["status"],"success")
        self.assertEqual(exact["product"],result)
        self.assertEqual(exact["preview_urls"],[])
        self.assertEqual(http.call_count,2)
        self.assertTrue(all(call.args[0].startswith("https://stac.dataspace.copernicus.eu/") for call in http.call_args_list))

    def test_scope_and_bad_package_declarations(self):
        base=scene()
        for label, value in (("href",base["assets"]["Product"]["href"]+"?signature=hidden"),
                             ("href","https://elsewhere.invalid/archive.zip"),("file:size",True),
                             ("file:local_path","different.SAFE.zip"),("auth:refs",[])):
            with self.subTest(label=label,value=value):
                broken=deepcopy(base)
                broken["assets"]["Product"][label]=value
                with self.assertRaises(ValueError):
                    _stac_record("copernicus",COLLECTION,broken)
        del base["assets"]["Product"]
        # Other CDSE collections are not described by the named L2A route.
        outside=_stac_record("copernicus","sentinel-1-grd",base)
        self.assertNotIn("science_file_access",outside)
        self.assertNotIn("rights_reference",outside)

    def test_wrong_acquisition_grid_and_band_scaling(self):
        for key,value in (("datetime","2025-10-21T05:27:49Z"),("datetime","2025-10-20T05:27:49"),
                          ("platform","sentinel-2c"),("grid:code","MGRS-43RGL"),("eo:cloud_cover",False)):
            x=scene()
            x["properties"][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                _stac_record("copernicus",COLLECTION,x)
        x=scene()
        x["bbox"]=[77,27,77,29]
        with self.assertRaises(ValueError):
            _stac_record("copernicus",COLLECTION,x)
        x=scene()
        x["assets"]["B04_10m"]["raster:scale"]=True
        red=next(a for a in _stac_record("copernicus",COLLECTION,x)["assets"] if a["asset_id"]=="B04_10m")
        self.assertNotIn("scale",red["raster_bands"][0])
