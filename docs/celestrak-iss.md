# CelesTrak ISS catalogue summary

`search_orbital_objects` accepts only `iss`. It checks the provider's single-object CSV for the International Space Station (catalogue ID 25544) and returns only its identity and published UTC epoch, credited to CelesTrak. The epoch is not a live location, a prediction, or an observation time. The raw catalogue row is not published or bundled.

The [GP format documentation](https://celestrak.org/NORAD/documentation/gp-data-formats.php) and [CelesTrak usage policy](https://celestrak.org/usage-policy.php) describe the two-hour update cadence and when clients must halt. Clients using the same local data directory share a two-hour request interval, and an upstream failure pauses automated retrieval pending review. Keep the same data directory between runs. Use the provider documentation to investigate an error rather than retrying or switching hosts. The general catalogue audit does not make requests for this source; its dedicated opt-in smoke uses the same local rate state.

Live availability remains unverified: the local smoke did not obtain a usable response or an HTTP status and entered review-required state. This is not evidence of sign-in, rate limiting, or a service-wide outage.
