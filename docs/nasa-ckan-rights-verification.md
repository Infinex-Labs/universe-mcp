# NASA Open Data catalogue: exact records and rights labels

Use `search_nasa_datasets(query="LADEE Lunar Dust Experiment")` to search NASA's public catalogue. To resolve a record exactly, pass `dataset_id` with its NASA catalogue slug or UUID instead of a query. The response preserves NASA's licence identifier and open flag as separate fields. It returns a NASA landing page and a count of listed resources, not their URLs or contents.

The opt-in `python tests/live_nasa_ckan.py` checks these public catalogue records through local MCP:

| NASA catalogue record | Observed label | Scope |
|---|---|---|
| [LADEE Lunar Dust Experiment](https://data.nasa.gov/dataset/ladee-lunar-dust-experiment) | `us-pd` | Exact CKAN entry and link-out; CKAN lists no direct resource. The original Planetary Data System bundle is separate. |
| [Meteorite Landings](https://data.nasa.gov/dataset/meteorite-landings) | `notspecified` | Preserve missing licence; the public listing and its third-party data origin do not grant permission to copy its files. |
| [GEOS British Columbia plume study](https://data.nasa.gov/dataset/pyrocumulonimbus-events-over-british-columbia-in-august-2017-results-from-the-nasa-geos-ea) | `cc-zero` | Exact catalogue and listed resources. The plume-height CSV route redirected and the unsigned storage request was denied; no original bytes or live expiry were verified. Use the provider page. |

No record, even one labelled public domain, is used to infer rights or stable access for an individual asset. No original files or temporary links are returned by this adapter.

## Verified catalogue resource: Updated Zwicky Catalog

`search_nasa_datasets(dataset_id="updated-zwicky-catalog")` or exact UUID
`55e3b2cb-44d0-479b-864b-f801adb4f01f` resolves the
[NASA record](https://data.nasa.gov/dataset/updated-zwicky-catalog).
When its identity, public access label, declared rights reference and
resource ID match, the result includes a link to the pinned
[NASA HEASARC UZC cone service](https://heasarc.gsfc.nasa.gov/W3Browse/galaxy-catalog/uzc.html).
CKAN labels the resource BIN, but it is a parameterized service,
not a downloadable bulk binary; the example returns a VOTable.

The opt-in `python tests/live_nasa_ckan_uzc.py` exercise verifies the
record and its returned UUID through local MCP stdio, then checks an exact
M31 UZC row from the discovered cone endpoint. The separate HEASARC TAP
route returns the same native identifier and heliocentric apparent
velocity and RMS uncertainty (`-297 ± 1 km/s`), and agrees on sky
position at the cone response's printed precision. The original queried
catalogue row is verified, not a spectrum or a full catalogue dump.

CKAN's top-level licence is `other-license-specified`, despite a
[U.S. government works](https://www.usa.gov/government-works) reference in
the harvested NASA metadata. The result says to review provider terms.
A NASA-curated archive record does not put the underlying astronomical
observations in the public domain. Credit HEASARC and the Updated Zwicky
Catalog authors; this feature links out and does not rehost table data.
