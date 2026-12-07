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

**The LPI scan is not the original NTRS file.** The separate opt-in
`python tests/live_ntrs_lunar_expiry.py` check validates the original PDF
offered by the public NASA citation, through its temporary one-object
redirect. The verified NASA file has 213 pages, is 32,131,355 bytes, and
has SHA-256 `99b1984f2e0e66682d2a33331f39915447e89032055683d283620c52b2f9fdcb`.
The report number, title and lunar sample contents were checked in the
original; the 193-page LPI copy has a different hash.

On 2026-12-07, a 16-byte range against the original locator first
returned HTTP 206. The same range and locator returned HTTP 403 with
the object store's explicit expiry message after the advertised
expiration. Resolving a fresh locator from the same NASA citation
returned HTTP 206 and the identical bytes for the same object. See
[AWS signed URL expiration](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html).
This is one public report's transport check, not a test of signed
access to account-protected archives.

The test keeps the temporary download locator in memory and never
returns or records it. The MCP server itself still only returns stable
citation links and does not fetch or bundle either PDF. Credit NASA for
the report and LPI for the separate scan. Do not infer clearance for
other reports, other files, or redistribution of archive scans.
