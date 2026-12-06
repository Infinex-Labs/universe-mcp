# Verified SDO AIA 335 Å browse frame

On December 6, 2026, the local MCP server searched Helioviewer's AIA 335 Å
archive for January 1, 2014 at 23:59:59 UTC. Exact stored observation
`32271665` has a FITS-derived timestamp of
`2014-01-02T00:00:02.620000Z` (3.62 seconds later). An eight-second
tolerance accepted the frame; two seconds correctly returned no match.

The 4,096 × 4,096 original Helioviewer JP2 decoded completely, and its
embedded metadata matched the independently retrieved exact-id header
for channel, timestamp and image grid. The independent v1 time lookup
returned the same 1,077,179 bytes as v2, with SHA-256
`85d1b2f58f3a4f7c28b1208e2cee126a9f8325264ec6ca7c057b4aa44d028b1e`.

Reproduce using `python tests/live_sdo_browse.py` in the Python 3.12
environment. No image is bundled, and this is a verified **browse**
product, not delivery of scientific FITS image values. Acknowledge
[NASA/SDO and the science teams](https://sdo.gsfc.nasa.gov/data/rules.php);
the same official rules require PI consent for scientific analysis or
publication using browse products. See the
[Helioviewer format documentation](https://api.helioviewer.org/docs/v2/api/api_groups/jpeg2000.html)
and [NASA SDO science archive routes](https://sdo.gsfc.nasa.gov/data/dataaccess.php).
