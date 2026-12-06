# Universe MCP: provider credentials and what Claude should say

**Make authentication a per-provider, per-route, per-operation feature.** Keep public search available even when downloads require a connected account. A valid credential grants only what the provider permits; embargoes, licensing, export restrictions and quotas are separate.

## What users may need

| Provider or route | Required setup and when |
|---|---|
| NASA FIRMS Area API | Free [MAP_KEY](https://firms.modaps.eosdis.nasa.gov/api/map_key/) for active-fire queries. Enter it in the local server's secret environment or the future secure setup page, not in Claude. |
| NOAA Climate Data Online v2 | [CDO API token](https://www.ncei.noaa.gov/cdo-web/token). Separate from the public NCEI Access Data Service. |
| Selected api.nasa.gov endpoints | [NASA API key](https://api.nasa.gov/assets/html/authentication.html) when a route requires it; some offer quota-limited DEMO_KEY. No blanket NASA key requirement: replacement APOD latest and direct CCMC DONKI flare queries tested anonymously. |
| USGS M2M / EarthExplorer | Eligible USGS ERS account and [M2M application token](https://www.usgs.gov/media/files/m2m-application-token-documentation) for M2M search/download. Do not request the user's password. Separately published Landsat assets can have an anonymous path. Public LandsatLook Collection 2 metadata uses a separate no-token route. |
| NASA Earthdata / ASF | Public catalogue search. Use [Earthdata Login](https://urs.earthdata.nasa.gov/documentation/for_users/user_token) for protected granules, including applicable [ASF downloads](https://docs.asf.alaska.edu/asf_search/downloading/). Some datasets also need approval. |
| Copernicus | Public STAC search; [Copernicus account/bearer token](https://documentation.dataspace.copernicus.eu/APIs/Token.html) for applicable product downloads. [Sentinel Hub processing](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Overview/Authentication.html) needs an OAuth client. |
| EUMETSAT | Public Browse API; [User Portal OAuth2 for v2 / EUMDAC 4.0](https://user.eumetsat.int/news-events/events/tra.events.2776) for protected downloads; legacy consumer key/secret only on compatible paths. |
| ISRO Bhoonidhi | [Registered account and bearer-token flow](https://bhoonidhi.nrsc.gov.in/bhoonidhi-api/index.html) for the protected programmatic route. The public portal and API need not have the same policy. Some items have ordering or access restrictions. |
| JAXA G-Portal | Public metadata subset; [registered JAXA account](https://www.gportal.jaxa.jp/user/regist?lang=en) for eligible downloads. Link to the provider, not a password collection prompt. |
| Space-Track | [Registered account](https://www.space-track.org/documentation), approved API use, and data-class-specific rules. Only authorized public-product pathways; no advanced/restricted tier. |
| NASA ADS | [API bearer token](https://ui.adsabs.harvard.edu/help/api/) for eligible private requests. [Redistribution restrictions](https://ui.adsabs.harvard.edu/help/terms/) mean public Universe MCP should use official links only unless permission is obtained. A token does not clear redistribution. |
| MAST / ESO / ALMA | Public released data remain anonymous. Exclusive/proprietary data separately need eligible account authorization (and [Auth.MAST](https://jwst-docs.stsci.edu/accessing-jwst-data/mast-api-access) or [ESO token](https://archive.hq.eso.org/cms/eso-data/programmatic-access/authentication-and-authorisation.html) where supported; [ALMA archive policy](https://almascience.eso.org/alma-data/alma-data-b-1)). Don't offer to unlock embargoed products on the public product. |
| Gaia | No credential for bounded local noncommercial DR3 catalogue queries. [ESA archive conditions](https://www.cosmos.esa.int/web/esdc/terms-and-conditions) require separate authorization for commercial use; even with a Gaia account, hosted Universe only links out. |
| Microsoft Planetary Computer | [Expiring SAS](https://planetarycomputer.microsoft.com/docs/concepts/sas/) is generated through the signing API/SDK when needed. Do not describe it as an API key the user must paste. |
| Launch Library | [Public default quota](https://thespacedevs.com/llapi); optional [higher-quota key](https://github.com/TheSpaceDevs/Tutorials/blob/main/faqs/faq_TSD.md), not a general credential requirement. |
| SDO JSOC / direct ESA Planck archive | Provider portal/export routes. Do not invent an API key. Planck PR3 instrument-model files on the separate NASA/IPAC IRSA mirror were verified without credentials. |

The matrix lists all 46 named providers and every documented route/operation captured in this pass. Where a narrow public catalogue was observed, it is labelled as such; unverified asset routes should never be marked anonymous by default. No new accounts, keys or credentials were created or tested live.

## Product behavior

- **Anonymous:** run the operation without asking for anything, subject to limits.
- **Credential missing:** return credential_required with provider, route, operation, official setup URL and a clear retry instruction.
- **OAuth/account needed:** return sign_in_required or provider_portal_required. User connects directly. If the client advertises [MCP URL elicitation](https://ts.sdk.modelcontextprotocol.io/v2/servers/elicitation), send them to a short-lived secure connection page. Otherwise return an ordinary verified URL. Do not use MCP form elicitation for keys or passwords.
- **Signing, entitlement and rights:** server_signing_required, entitlement_required and rights_restricted are different; none means “paste your key.”
- **Auth vs service problems:** distinguish 401/invalid or expired credential from 403/access denied and 429/quota; timeouts and unrecognized routes should not trigger a credential request. Don't return exception bodies, full request URLs containing secrets, signed URLs in logs, or provider tokens to the model.
- **Hosted production:** authenticate a Universe user first; scope secrets to user, provider and adapter in an encrypted secret store. Use short-lived provider tokens, least scope, secure callback state, tenant isolation, connect/revoke controls, and a server-side re-check on retry. Distinguish Claude-to-Universe authorization from Universe-to-provider credentials. Provider terms determine whether to use user-supplied credentials, a shared server credential or link-outs only. The hosted connection page and vault are not implemented here.

Example copy:

> NASA FIRMS needs a MAP_KEY for this request. Create one on NASA’s site, add it in Universe MCP’s secure configuration, then retry. Please don’t paste the key into this chat.

## What's implemented

- get_source_access: returns the rule for a named provider, route and operation; unknown combinations don't solicit a secret.
- search_active_fires: returns the above status without contacting NASA if the local key is missing. Loads UNIVERSE_FIRMS_MAP_KEY from trusted local server configuration when set, performs a bounded request against the official FIRMS Area endpoint, and never returns the key to Claude. If running in a shell, use a silent prompt or a local secret manager to supply it, not a command with the literal secret or a tracked file.
- `search_noaa_cdo_daily`: configure `UNIVERSE_NOAA_CDO_TOKEN` in the trusted server environment. The protected [CDO v2 data endpoint](https://www.ncei.noaa.gov/cdo-web/webservices/v2) receives it in a header, never in the URL. The public `search_noaa_climate` route stays usable without it. Protected results are not inserted into the shared record store or anonymous upstream cache.
- Unit and MCP transport tests cover missing keys, mocked authenticated responses, provider denial, no secret echo, and rights restrictions. No real protected FIRMS or NOAA CDO request was attempted. Other credential rules remain documentation and preflight, not functioning sign-in.


## USGS M2M local development route

USGS requires an EROS Registration System account with M2M approval and an M2M-scoped application token (see [official token setup](https://www.usgs.gov/media/files/m2m-application-token-documentation)). The public LandsatLook tool uses neither. The dedicated local search is opt-in: set `UNIVERSE_USGS_M2M_ENABLED=1` and configure `UNIVERSE_USGS_M2M_USERNAME` plus `UNIVERSE_USGS_M2M_APP_TOKEN` through a trusted local secret environment, after authorizing account use. Never paste these values into a prompt. Use a local-only MCP instance; staging ignores the workstation variables.

The adapter uses the documented `login-token` endpoint (not the password endpoint), one bounded Landsat 8/9 Collection 2 Level-2 scene search, then best-effort logout. It does not persist protected records, auth responses, credentials, signed links or raw provider bodies. It does not request downloads or retry a denied login. Its accepted metadata shape, paging, expiry and redaction were tested with synthetic fixtures, not a live authorized ERS account. Detailed provider docs may require sign-in.
