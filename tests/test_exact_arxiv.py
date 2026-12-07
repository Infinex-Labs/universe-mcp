"""Test the exact version contract against small synthetic Atom feeds."""
import unittest
from unittest.mock import patch

import research_tools as papers


def atom(identifier="http://arxiv.org/abs/2601.12345v2"):
    return f'''<feed xmlns="http://www.w3.org/2005/Atom">
    <entry><id>{identifier}</id><title>Example paper</title><author><name>A. Scientist</name></author></entry>
    </feed>'''.encode()


class ExactArxiv(unittest.TestCase):
    @patch.object(papers, "remember", return_value="record")
    @patch.object(papers, "http_bytes", return_value=atom())
    def test_exact_and_resolved_latest_preserve_returned_version(self, fetch, save):
        for requested in ("2601.12345v2", "2601.12345"):
            out = papers.search_research_papers(arxiv_id=requested)
            self.assertEqual(out["status"], "success")
            row, = out["results"]
            self.assertEqual(row["citation"]["arxiv_id"], "2601.12345v2")
            self.assertEqual(row["source_url"], "https://arxiv.org/abs/2601.12345v2")
            self.assertIsNone(out["next_offset"])
            self.assertEqual(fetch.call_args.kwargs["params"], {"id_list": requested, "start": 0, "max_results": 1})

    @patch.object(papers, "http_bytes")
    def test_wrong_or_untrusted_ids_and_malformed_data_are_not_empty(self, fetch):
        for raw in (atom(), atom("https://untrusted.invalid/abs/2601.12345v1"), b"<feed",
                    b"<!DOCTYPE feed>" + atom(), b"<html/>"):
            fetch.return_value = raw
            self.assertEqual(papers.search_research_papers(arxiv_id="2601.12345v1")["status"], "unexpected_response")

    @patch.object(papers, "http_bytes")
    def test_id_cannot_be_mixed_with_other_selectors(self, fetch):
        for kw in ({"query": "Andromeda"}, {"doi": "10.1234/id"}, {"offset": 1}, {"provider": "crossref"}):
            with self.assertRaises(ValueError):
                papers.search_research_papers(arxiv_id="2601.12345v1", **kw)
        with self.assertRaises(ValueError):
            papers.search_research_papers(arxiv_id="https://arxiv.org/abs/2601.12345v1")
        fetch.assert_not_called()
