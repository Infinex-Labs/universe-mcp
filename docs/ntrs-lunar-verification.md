# NASA NTRS lunar science citation

`search_technical_reports(query="NASA-SP-214")` finds the public Apollo 11 preliminary science report in NTRS. To request its exact catalogue metadata use `search_technical_reports(citation_id="19700000726")`. Other exact IDs are not supported; the general search still links to civilian report citations.

The independent NTRS search and exact citation endpoints agree on the record. The [official NTRS citation](https://ntrs.nasa.gov/citations/19700000726) identifies NASA-SP-214, public distribution, U.S. government work with public use permitted, and the listed STI PDF. The exact MCP route checks those flags and rejects unverified rights. It reports whether the original PDF is listed and links only to the NASA citation page. No abstract text, PDF bytes, or temporary download link is included in the MCP result.

Run `python tests/live_ntrs_lunar.py` for the opt-in check. It verifies the public search, exact metadata and stable record lookup using the local stdio server. NASA's download route is separate; this test did not retrieve the PDF or test a real expiring link. Do not generalize the clearance to other reports.
