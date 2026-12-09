# ASF Sentinel-1A archive access

`search_earth_observations(source="asf", collection="Sentinel-1A", ...)`
returns public ASF catalogue metadata for a small area and date range.
Pass a native product ID to `get_earth_imagery(source="asf", product_id=...)`
to retrieve the provider's exact record. SAR observations do not have a
cloud-cover percentage. They are not optical previews.

For the Sentinel-1A IW GRD_HD sample, the result links to the matching
unsigned, fixed ASF product address, with source attribution and a
[download guide](https://docs.asf.alaska.edu/asf_search/downloading/).
The [ASF Search API instructions](https://docs.asf.alaska.edu/api/basics/)
say that its product downloads require NASA Earthdata Login. Public
metadata search and open data terms do not waive this account requirement.
The server neither signs in nor downloads the ZIP.

The opt-in `python tests/live_asf_sentinel_account.py` check resolves
the same historical Flevoland product through area search and exact
lookup. It checks the true acquisition time, VV/VH polarisation,
descending direction, footprint and exact archive reference. A direct
anonymous HEAD request is denied (or redirected to Earthdata Login);
the test does not follow the redirect, sign in, or read imagery bytes.
A denial alone does not prove the cause; the account requirement comes
from ASF's published instructions. No other ASF collection, HyP3
download or original archive contents are verified here.

For this Sentinel product, follow the
[Copernicus data use notice](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice)
and credit Copernicus Sentinel data, the acquisition year and ASF's
archive service. Use ASF Vertex with an Earthdata account for the
original radar product. If the research question only needs an optical
surface view, the verified Earth Search Sentinel-2 route is a public
alternative, not a replacement for SAR measurements.
