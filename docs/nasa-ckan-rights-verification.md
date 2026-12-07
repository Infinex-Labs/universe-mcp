# NASA Open Data catalogue: exact records and rights labels

Use `search_nasa_datasets(query="LADEE Lunar Dust Experiment")` to search NASA's public catalogue. To resolve a record exactly, pass `dataset_id` with its NASA catalogue slug or UUID instead of a query. The response preserves NASA's licence identifier and open flag as separate fields. It returns a NASA landing page and a count of listed resources, not their URLs or contents.

The opt-in `python tests/live_nasa_ckan.py` checks these public catalogue records through local MCP:

| NASA catalogue record | Observed label | Scope |
|---|---|---|
| [LADEE Lunar Dust Experiment](https://data.nasa.gov/dataset/ladee-lunar-dust-experiment) | `us-pd` | Exact CKAN entry and link-out; CKAN lists no direct resource. The original Planetary Data System bundle is separate. |
| [Meteorite Landings](https://data.nasa.gov/dataset/meteorite-landings) | `notspecified` | Preserve missing licence; the public listing and its third-party data origin do not grant permission to copy its files. |
| [GEOS British Columbia plume study](https://data.nasa.gov/dataset/pyrocumulonimbus-events-over-british-columbia-in-august-2017-results-from-the-nasa-geos-ea) | `cc-zero` | Exact catalogue and listed resources. The plume-height CSV route redirected and the unsigned storage request was denied; no original bytes or live expiry were verified. Use the provider page. |

No record, even one labelled public domain, is used to infer rights or stable access for an individual asset. No original files or temporary links are returned by this adapter.
