# NASA NTRS lunar science citation and archival copy

`search_technical_reports(query="NASA-SP-214")` finds the Apollo 11
preliminary science report in NTRS. To request the exact catalogue record,
use `search_technical_reports(citation_id="19700000726")`. Other exact IDs
are not supported. General search links to civilian report citations.

The NTRS search and exact citation endpoints agree. The
[official NTRS citation](https://ntrs.nasa.gov/citations/19700000726)
identifies NASA-SP-214, public distribution, U.S. government work with
public use permitted, and an original STI PDF listing. The exact MCP
route checks the rights and file metadata. It links to the citation
rather than passing through temporary download URLs.

When the original PDF is listed, the exact result also gives a separate
[Lunar and Planetary Institute archive copy](https://www.lpi.usra.edu/lunar/documents/NASA-SP-214.pdf).
The [LPI document index](https://www.lpi.usra.edu/lunar/documents/) ties
that PDF to the NASA report number. The opt-in
`python tests/live_ntrs_lunar.py` check validates the NTRS record over
local stdio and independently verifies the unsigned 193-page LPI scan.
It checks the report number on the cover, table of contents, a seismic
experiment page and the glossary; then it records the file hash and
deletes the temporary file. Install Poppler's `pdfinfo` and `pdftotext`
to run the scan check.

**The LPI scan is not the original NTRS file.** The original NTRS
download URL returned a redirect in this environment and was not
followed. The NTRS bytes and a real signed-link expiry are still
unverified. The server does not fetch or bundle either PDF. Credit NASA
for the report and LPI for access to the scan. Do not infer clearance for
any other report or for redistribution of archive scans.
