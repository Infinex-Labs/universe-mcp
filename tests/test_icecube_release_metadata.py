import unittest
from unittest.mock import patch

from research_tools import search_particle_observations


class IceCubeReleaseMetadataTest(unittest.TestCase):
    @patch("research_tools.remember",return_value="fixture:metadata")
    @patch("research_tools.http_json")
    def test_selects_event_file_not_same_named_uptime(self, fetch, save):
        doi="doi:10.7910/DVN/MMIIZA"
        event={"id":13597946,"filename":"IC40_exp.tab","originalFileName":"IC40_exp.csv",
               "originalFileSize":1000,"checksum":{"type":"MD5","value":"a"*32},
               "storageIdentifier":"private/internal"}
        value={"datasetPersistentId":doi,"versionState":"RELEASED","versionNumber":3,"versionMinorNumber":1,
               "license":{"rightsIdentifier":"CC0-1.0"},"files":[
                   {"directoryLabel":"uptime","restricted":False,"dataFile":event},
                   {"directoryLabel":"events","restricted":False,"dataFile":event},
               ]}
        fetch.return_value={"data":{"latestVersion":value}}
        row,=search_particle_observations()["results"]
        self.assertEqual(row["event_file"]["directory"],"events")
        self.assertFalse(row["event_file"]["original_verified"])
        self.assertNotIn("storageIdentifier",str(row))
        self.assertNotIn("verified_snapshot",row["event_file"])
        event["originalFileSize"]=4834042
        published,=search_particle_observations()["results"]
        snapshot=published["event_file"]["verified_snapshot"]
        self.assertEqual(snapshot["event_rows"],36900)
        self.assertEqual(snapshot["sha256"],"41524be76468a445266c295494d2fcc48319b0c7d75cf3ef959d49f25e716cf0")
        self.assertFalse(published["event_file"]["original_verified"])
        value["versionMinorNumber"]=2
        changed,=search_particle_observations()["results"]
        self.assertNotIn("verified_snapshot",changed["event_file"])
        value["versionMinorNumber"]=1
        self.assertEqual(row["coverage_years"],[2008,2022])
        self.assertEqual(search_particle_observations(release="point_source_2008_2018")["status"],"unexpected_response")
        value["license"]["rightsIdentifier"]="OTHER"
        self.assertEqual(search_particle_observations()["status"],"rights_restricted")
        value["license"]["rightsIdentifier"]="CC0-1.0"
        value["files"][1]["restricted"]=True
        self.assertEqual(search_particle_observations()["status"],"unexpected_response")
