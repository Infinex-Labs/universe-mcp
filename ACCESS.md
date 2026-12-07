# Access and release notes

Every one of the 46 source targets in the PRD is in registry.tsv. “Response verified” means only the recorded query returned the expected response, not that all of the provider's datasets work. A service capabilities document, catalogue record, and actual data asset are three different things. Access hints are not redistribution approval. An HTTP error or timeout describes this run, not a global outage.

| PRD source | Integration and verification still required |
|---|---|
| Earthdata / CMR | Exact public LP DAAC MOD13Q1 v061 catalogue and date interval; provider browse links only. The original HDF requires Earthdata Login. Other DAACs and collections have their own rules. |
| GIBS | Selected MODIS Terra/Aqua geographic WMTS rendered JPEGs, with advertised day, real rectangular tile grid and named Earthdata attribution. Original radiometry is separate. |
| Copernicus Data Space | Public Sentinel-2 Level-2A STAC search and exact scene metadata, including native JP2 band declarations and the protected SAFE package UUID. Use the [provider’s account and access-token workflow](https://documentation.dataspace.copernicus.eu/notebook-samples/sentinelhub/getting_started/migration_from_scihub_guide.html) for the original OData SAFE package. The open Earth Search COG route below is separate. |
| USGS EarthExplorer | Public [LandsatLook STAC](https://landsatlook.usgs.gov/stac-server) metadata now integrated for Collection 2 Level 2; no file delivery. Separate [M2M application token](https://www.usgs.gov/media/files/m2m-application-token-documentation) and approved account. The local M2M scene-metadata adapter is fixture-tested, not verified against a live account. Landsat public-domain rights do not apply to every EarthExplorer product. |
| Earth Search | Public Sentinel-2 Collection 1 Level-2A COG path. Bounded crops retain the Copernicus notice, source scene and asset in the file as well as the manifest. Other collections and requester-pays assets are separate. |
| Planetary Computer | STAC search; [expiring SAS](https://planetarycomputer.microsoft.com/docs/concepts/sas/) where required. Preserve asset rights and expiry; do not relay credentials without checking terms. |
| FIRMS | [MAP_KEY and quota](https://firms.modaps.eosdis.nasa.gov/api/map_key); query public fire products with configured service key only where allowed. Zero detections is valid. |
| NOAA | Public NCEI Access Data Service subset; separate local [NOAA CDO v2](https://www.ncei.noaa.gov/cdo-web/webservices/v2) adapter reads GHCN Daily using an authorized token (fixture-tested, real key not tested). |
| ASF | Public search; [protected files require Earthdata login](https://docs.asf.alaska.edu/asf_search/downloading/). Some collections have additional agreements. |
| ISRO Bhoonidhi | Account and bearer token for search/download; [open versus restricted products](https://bhoonidhi.nrsc.gov.in/bhoonidhi/htmls/TnC.html), including online availability. |
| JAXA G-Portal | Public [CSW collection discovery](https://eolp.jaxa.jp/webapi/references/csw.html) is integrated and tested. Granule service and downloads remain unverified. [EULA](https://www.gportal.jaxa.jp/gpr/index/eula?lang=en) includes conditions for attribution and commercial use. |
| EUMETSAT | Public [Browse](https://api.eumetsat.int/data/browse/1.0.0/swagger.json) collection/exact-product metadata and [OpenSearch](https://user.eumetsat.int/resources/user-guides/frequently-asked-questions-for-data-store) product discovery are integrated; [OAuth/EUMDAC download transition](https://user.eumetsat.int/news-events/events/tra.events.2776) and per-service limits. |
| MAST | Released Pan-STARRS1 stack science cutouts are anonymous with scoped STScI/PS1 attribution and a small native sample. Proprietary mission data remain gated. STScI’s DSS terms restrict commercial reuse; DSS tools provide references only. |
| SIMBAD | TAP/name resolution. [CDS incident notice](https://cds.unistra.fr/) reported degraded origin. The probe explicitly names the official mirror; do not silently substitute it. |
| VizieR | Named CfA mirror for the Gaia DR3 main catalogue. Same [Gaia rights and attribution](https://www.cosmos.esa.int/web/esdc/terms-and-conditions) as the ESA source. Local noncommercial research/education only; hosted link-out. Do not extrapolate to other VizieR catalogues. |
| NED | TAP, not legacy query path. Test extragalactic identifier, position and reference. |
| IRSA | Public infrared catalogue and original 2MASS All-Sky Atlas science FITS; optional 5×5 native sample. Credit the published survey per the IRSA All-Sky policy. No FITS rehosting; other datasets and redistribution conditions are separate. |
| Gaia | Public anonymous DR3 TAP, with exact source ID. The [ESA terms](https://www.cosmos.esa.int/web/esdc/terms-and-conditions) require Gaia mission credit and prior authorization for commercial use. Universe provides bounded rows only for expressly local noncommercial research/education, and link-out in hosted staging. |
| ESASky | TAP discovery; schema check isn't a successful imagery result. |
| NASA Open APIs | APOD moved to [NASA Science](https://science.nasa.gov/wp-json/wp/v2/apod-basic/). Latest record did not prove historical date filtering; historical-date trial returned a nonmatching date. [Named NASA Image Library original](docs/nasa-lunar-image-verification.md) is publicly verified; image rights and credit vary by item. Retired Earth/Mars Rover routes retained as retired; use separately cited Earthdata/PDS capabilities. |
| data.nasa.gov | [Public CKAN search and exact records](docs/nasa-ckan-rights-verification.md); keep catalogue rights separate from individual asset access. |
| NASA PDS | PDS4 registry metadata plus mission-specific node downloads. A bounded InSight RAD route verifies the original label version and fixed-width record from the official Geosciences Node, and links the archive. Other products and reuse permissions need collection review. Use [NASA's PDS4 citation guidance](https://pds.nasa.gov/datastandards/citing/). |
| USGS Astrogeology | The public planetary STAC returned a Mars HiRISE record; a separate vector route denied access. Verify raw planetary assets separately. |
| Moon Trek | Public WMTS layers, rendered imagery; test real tile, not just capabilities. |
| NASA Exoplanet Archive | Confirmed and candidate tables are different. Pin table and preserve citations and uncertainties. |
| Horizons | [JPL fair-use rules](https://ssd-api.jpl.nasa.gov/doc/) require serial requests. [Historical Mars fixture](docs/jpl-horizons-verification.md) verified for geocentric apparent coordinates only. |
| HEASARC | Chandra and XMM VO cone rows and the [ROSAT Bright Source catalogue](docs/heasarc-rosat-bsc-verification.md) verified. Mission raw files and rights remain separate. |
| SDSS | SkyServer/SAS; pin DR release and test catalogue/spectra separately. |
| ESO | [Released HARPS Phase 3 spectrum](docs/eso-harps-verification.md) and public ESO catalogue verified; embargoed products remain separate. |
| ALMA | Public observation metadata only on TAP. Separately published DSHARP AS 209 native profile and bounded continuum FITS pixels [from the official release](https://almascience.eso.org/almadata/lp/DSHARP/); include the [ALMA project acknowledgement](https://almascience.eso.org/alma-data/publication-acknowledgement). No proprietary or raw visibility relay. |
| NASA LAMBDA | Public WMAP DR5 nine-year ILC FITS subset, returning native Galactic HEALPix temperatures and attribution. Other WMAP references are header-only; no general full-map download. |
| ESA Planck | Direct PLA remains link-out. The separate IRSA mirror path read original PR3 LFI/HFI instrument model FITS; not Planck sky maps or direct PLA automation. |
| NOAA SWPC | Separate observed and forecast series, preserve issue and valid timestamps. |
| NASA DONKI | [NASA CCMC historical flare catalogue](docs/donki-flare-verification.md) is anonymous and checked against NASA’s exact version page. Follow CCMC research and publication guidance; other event types are not covered by this check. |
| SDO | Public AIA 335 Å [Helioviewer browse JP2](https://api.helioviewer.org/docs/v2/api/api_groups/jpeg2000.html) and exact stored header. Follow [NASA SDO browse-use conditions](https://sdo.gsfc.nasa.gov/data/rules.php) and credit NASA/SDO. No calibrated JSOC FITS export. |
| SPDF | CDAWeb HAPI/REST; verify dataset variables, units, and bounded science samples. |
| GWOSC | Public event and strain endpoints; honor pacing and attribution. Event metadata doesn't verify strain or waveform analysis. |
| IceCube | Historical 2008–18 reconstructed track rows via HEASARC and [two exact release metadata records](docs/icecube-release-metadata.md). Do not combine overlapping releases; no raw detector files or alerts. |
| Breakthrough Listen | Released FRB 121102 Table 2 CSV verified under CC BY 4.0 with attribution. General search and large filterbank products remain link-out and have separate rights. |
| NASA OSDR | Public mission/study metadata only in this prototype; restricted datasets excluded. |
| NASA NTRS | [Public civilian search and exact NASA-SP-214 citation](docs/ntrs-lunar-verification.md). Use NASA’s citation page for the listed original; no PDF bytes or signed links returned. Rights vary by report. |
| arXiv | [API terms](https://info.arxiv.org/help/api/tou.html): one connection and at least three seconds between calls; do not inherit full-text rights from public metadata. |
| NASA ADS | [Terms](https://ui.adsabs.harvard.edu/help/terms/) restrict redistribution and systematic copying. Link out by default; obtain written permission before serving API-derived records to third parties. |
| CelesTrak | [Usage policy](https://celestrak.org/usage-policy.php) prefers CSV and limits GP refresh to two-hour intervals. Preserve epoch and cache. |
| Space-Track | [Registered access](https://www.space-track.org/documentation) with general and class-specific rate limits; only redistribute data allowed by terms, with attribution. |
| Launch Library | Versioned API, production quota and dev staleness; launch schedules remain provisional. |

## Coverage obligations beyond provider names

- Earth: Sentinel and Landsat; VIIRS/DMSP nightlights; thermal, atmospheric and ocean products; snow and ice; elevation/gravity and water storage; disaster products; climate observations vs reanalysis; rights-cleared commercial samples only.
- Astronomy: stellar astrometry/photometry/variability; galaxy and CMB; each wavelength family; confirmed and candidate exoplanets; GW catalogues and strain; neutrinos, cosmic rays, radio/SETI and transient alerts. Additive candidates for explicitly required gaps: [Pierre Auger Open Data](https://opendata.auger.org/data.php) for cosmic rays, and [NASA GCN](https://gcn.nasa.gov/docs/circulars) for transient circulars/alerts. Pierre Auger Phase-I public shower tables now verified with attribution and share-alike; NASA GCN and other product families need independent verification. Neither replaces any named source.
- Space: solar observations and space-weather forecasting; planets and moons, rover/mission data, asteroids/comets; open space science catalogue access; public satellite and debris data, launch and mission history, public telemetry; technical reports, literature and dataset linkage.

DataCite is an additive literature source, not a replacement for any of the 46 required providers. Its [public DOI API](https://support.datacite.org/docs/rest-api) exposes Findable metadata; [deposited relation types](https://support.datacite.org/docs/connecting-to-works) define the direction and meaning of the links. `find_paper_datasets` returns only exact DOI matches and relevant, explicitly deposited dataset-to-paper relationships. It does not fetch files, infer usage, or imply file reuse permission.
