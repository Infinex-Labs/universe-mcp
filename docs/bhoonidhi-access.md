# ISRO Bhoonidhi catalogue access

Bhoonidhi's [API guide](https://bhoonidhi.nrsc.gov.in/bhoonidhi-api/index.html) documents registered account access and a bearer token for the catalogue. A one-day, one-result ocean-colour query for the historical `EOS-06_OCM-LAC_L1C` collection returned the provider's HTTP 401 invalid-session response without credentials. This verifies the access boundary, not the existence, availability or content of a matching granule.

Universe MCP reports the sign-in requirement with links to the [Bhoonidhi portal](https://bhoonidhi.nrsc.gov.in/bhoonidhi/home.html) and [official terms](https://bhoonidhi.nrsc.gov.in/bhoonidhi/htmls/TnC.html). It does not handle Bhoonidhi credentials or proxy the query. An eligible account is separate from any ordering, approval, cost, or reuse terms for an individual product. No authenticated session, download or product-rights clearance was tested.
