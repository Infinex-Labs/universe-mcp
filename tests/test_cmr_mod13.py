from copy import deepcopy
from datetime import date
from unittest import TestCase
from unittest.mock import patch

from cmr_mod13 import COLLECTION,DAAC,DOI
from earth_tools import get_earth_imagery,search_earth_observations,_cmr_record

GRANULE="G3284267399-LPCLOUD"
NATIVE="MOD13Q1.A2024289.h24v06.061.2024306180437"
BOUNDS=(77.09,28.65,77.13,28.7,date(2024,10,17),date(2024,10,17))


def fixture():
    return {"meta":{"collection-concept-id":COLLECTION,"provider-id":"LPCLOUD","native-id":NATIVE,
                    "concept-id":GRANULE,"revision-id":2},
            "umm":{"GranuleUR":NATIVE,"CollectionReference":{"ShortName":"MOD13Q1","Version":"061"},
                   "TemporalExtent":{"RangeDateTime":{"BeginningDateTime":"2024-10-15T00:00:00Z",
                                                     "EndingDateTime":"2024-10-30T23:59:59Z"}},
                   "DataGranule":{"Identifiers":[{"Identifier":NATIVE,"IdentifierType":"ProducerGranuleId"}]},
                   "SpatialExtent":{"HorizontalSpatialDomain":{"Geometry":{"GPolygons":[{"Boundary":{
                      "Points":[{"Longitude":x,"Latitude":y} for x,y in [[65,19],[74,20],[80,30],[69,30],[65,19]]]}}]}}},
                   "RelatedUrls":[
                       {"Type":"GET DATA","URL":f"{DAAC}/lp-prod-protected/MOD13Q1.061/{NATIVE}/{NATIVE}.hdf"},
                       {"Type":"GET RELATED VISUALIZATION","URL":f"{DAAC}/lp-prod-public/MOD13Q1.061/{NATIVE}/BROWSE.{NATIVE}.1.jpg"},
                       {"Type":"GET RELATED VISUALIZATION","URL":f"{DAAC}/lp-prod-public/MOD13Q1.061/{NATIVE}/BROWSE.{NATIVE}.2.jpg?signature=do-not-copy"},
                   ]}}


class CMRMod13Tests(TestCase):
    @patch("earth_tools.remember",return_value="earthdata_cmr:test")
    @patch("earth_tools.http_json")
    def test_search_uses_pinned_collection_and_overlapping_composite_interval(self,fetch,save):
        fetch.return_value={"items":[fixture()],"hits":1}
        d=search_earth_observations(*BOUNDS,source="earthdata_cmr")
        self.assertEqual(d["status"],"success")
        a,=d["results"]
        self.assertEqual(a["doi"],DOI)
        self.assertEqual((a["tile_id"],a["native_resolution"] if "native_resolution" in a else a["nominal_resolution_m"]),("h24v06",250))
        self.assertEqual(a["science_file_access"]["status"],"sign_in_required")
        self.assertFalse(a["science_file_access"]["fetched"])
        self.assertEqual(a["asset_ids"],["browse_1"])
        self.assertNotIn("signature",str(a))
        self.assertNotIn("lp-prod-protected",str(a))
        self.assertEqual(fetch.call_args.kwargs["params"]["collection_concept_id"],COLLECTION)
        self.assertEqual(fetch.call_args.kwargs["params"]["version"],"061")
        self.assertNotIn("Authorization",fetch.call_args.kwargs["headers"])
        fetch.assert_called_once()

    @patch("earth_tools.http_json")
    def test_exact_granule_never_swaps_collection_for_caller(self,fetch):
        fetch.return_value={"items":[fixture()],"hits":1}
        d=get_earth_imagery(GRANULE,source="earthdata_cmr",dataset_id="ATL03")
        self.assertEqual(d["status"],"error")
        self.assertNotIn("product",d)

    def test_bad_pinned_metadata_never_returns_a_record(self):
        changed=fixture()
        changed["meta"]["provider-id"]="INPE"
        wrong=fixture()
        wrong["umm"]["CollectionReference"]["Version"]="006"
        shifted=fixture()
        shifted["umm"]["TemporalExtent"]["RangeDateTime"]["BeginningDateTime"]="2024-10-16T00:00:00Z"
        unsigned=fixture()
        unsigned["umm"]["RelatedUrls"][0]["URL"]+="?signature=do-not-copy"
        outside=fixture()
        outside["umm"]["SpatialExtent"]["HorizontalSpatialDomain"]["Geometry"]["GPolygons"][0]["Boundary"]["Points"][1]["Latitude"]=91
        for d in (changed,wrong,shifted,unsigned,outside):
            with self.assertRaises(ValueError):
                _cmr_record(deepcopy(d))

    @patch("earth_tools.http_json")
    def test_nonoverlapping_composite_rejected(self,fetch):
        fetch.return_value={"items":[fixture()],"hits":1}
        a=search_earth_observations(*BOUNDS[:4],date(2024,11,15),date(2024,11,15),source="earthdata_cmr")
        self.assertEqual(a["status"],"error")
        self.assertEqual(a["results"],[])
