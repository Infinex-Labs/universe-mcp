import unittest
from unittest.mock import patch

from core import UpstreamError
from research_tools import find_paper_datasets


class TestPaperDatasets(unittest.TestCase):
    def test_exact_declared_dataset_relationship_and_evidence(self):
        doi = "10.1103/PhysRevLett.116.061102"

        def entry(identifier, kind, related, relation="References"):
            return {"id": identifier, "attributes": {"types": {"resourceTypeGeneral": kind},
                    "titles": [{"title": "Calibrated measurements"}],
                    "relatedIdentifiers": [{"relationType": relation, "relatedIdentifierType": "DOI",
                                            "relatedIdentifier": related}]}}
        response = {"meta": {"totalPages": 4}, "data": [
            entry("10.5281/zenodo.100", "Dataset", doi.lower(), "IsSupplementTo"),
            entry("10.5281/ZENODO.100", "Dataset", doi.lower()),
            entry("10.5281/zenodo.101", "Text", doi),
            entry("10.5281/zenodo.102", "Dataset", doi + "7"),
            entry("10.5281/zenodo.103", "Dataset", doi, "IsNewVersionOf"),
        ]}
        with patch("research_tools.http_json", return_value=response) as http, patch(
                "research_tools.remember", return_value="fixture-record"):
            out = find_paper_datasets(doi)
        self.assertEqual(out["status"], "success")
        self.assertEqual(out["next_page"], 2)
        self.assertEqual(len(out["results"]), 1)
        row = out["results"][0]
        self.assertEqual(row["record_id"], "fixture-record")
        self.assertEqual(row["doi"], "10.5281/zenodo.100")
        self.assertEqual(row["relations"], [{"deposited_type": "IsSupplementTo", "meaning": "supplement_to_paper"}])
        self.assertEqual(row["relation_direction"], "dataset_to_paper")
        self.assertEqual(row["asset_access"], "not_verified")
        self.assertTrue(row["metadata_evidence"].endswith(row["doi"]))
        self.assertEqual(http.call_args.kwargs["params"]["page[number]"], 1)

    def test_invalid_doi_is_not_sent_upstream(self):
        with patch("research_tools.http_json") as http, self.assertRaises(ValueError):
            find_paper_datasets('10.1000/abc" OR *')
        http.assert_not_called()

    def test_empty_unexpected_and_rate_limit_remain_distinguishable(self):
        with patch("research_tools.http_json", return_value={"data": []}):
            self.assertEqual(find_paper_datasets("10.1000/foo")["status"], "empty")
        with patch("research_tools.http_json", return_value={"data": {}}):
            self.assertEqual(find_paper_datasets("10.1000/foo")["status"], "unexpected_response")
        with patch("research_tools.http_json", side_effect=UpstreamError("rate_limited", 429)):
            self.assertEqual(find_paper_datasets("10.1000/foo")["status"], "rate_limited")
