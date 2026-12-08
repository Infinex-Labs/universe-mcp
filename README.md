# Universe MCP

Universe MCP is a local-first project under development for an open-source release. This snapshot is runnable locally, but is not a stable release. Keep all 46 required provider entries visible. Differences among a published directory, an integrated route, a live sample, a complete scientific workflow, and permission to redistribute are tracked separately.

## Quickstart (macOS or Linux)

You need Python 3.12 and either Claude Code or Codex. Live archive queries
also need outbound HTTPS.

For the current preview, clone `dev`. The default `main` branch contains
the initial snapshot, not this preview.

```sh
git clone --branch dev https://github.com/Infinex-Labs/universe-mcp.git
cd universe-mcp
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

### Add Universe MCP to your client

From this checkout, after installing the virtual environment:

```sh
# Claude Code (user scope; run once)
claude mcp add --transport stdio --scope user universe -- "$PWD/.venv/bin/python" "$PWD/server.py" --transport stdio
claude mcp list

# Codex (run once)
codex mcp add universe -- "$PWD/.venv/bin/python" "$PWD/server.py" --transport stdio
codex mcp list
```

For Claude Code, the optional [Universe Research plugin](PLUGIN.md) bundles
the MCP server and a research skill. Use the plugin or the plain Claude
Code registration above, not both. For other
MCP clients that support local stdio, set the command to the absolute
virtual-environment Python path and args to the absolute `server.py`
path followed by `--transport`, `stdio`. Make sure paths still point
to this checkout if you move it. The client starts MCP as needed; don't
start a second server or deploy anything. Live data need outbound HTTPS.

For a quick setup check, [run one offline calculation through your client](docs/local-verification.md#run-one-real-tool-in-each-client).
Then try: “Use Universe MCP to find calibrated Andromeda images in optical
and near-infrared; include the original source references.”

Credentials belong in environment or secure configuration, not in prompts or MCP call parameters. See CREDENTIALS.md and credential_matrix.csv. FIRMS and NOAA CDO have local token-backed adapters. USGS M2M has a separate local opt-in scene-metadata adapter validated with synthetic credentials only. Remaining protected routes are preflight or documentation.

## Data paths

- Earth: multiple STAC collections including official USGS LandsatLook public metadata (distinct from the local, fixture-tested M2M route), JAXA CSW collection metadata, CMR granule metadata, ASF SAR metadata, exact records and provenance, and bounded public Sentinel windows. GIBS is rendered imagery. NOAA NCEI provides public daily station samples, and the separate CDO tool supports protected GHCN Daily queries.
- Astronomy: SIMBAD/NED, MAST public observations and sample product references, DSS/selected sky previews, bounded PS1 optical stack cutouts and original 2MASS All-Sky Atlas science FITS, VizieR catalogue cones and ALMA observation queries; audited TAP templates for Gaia/2MASS/HEASARC. NASA Exoplanet Archive keeps candidate and confirmed populations separate.
- Space: Planetary STAC, NASA PDS exact products, context-URN collection search, and one bounded InSight RAD raw record profile, direct NASA DONKI, NOAA Kp observations versus forecasts, SDO previews, bounded SPDF samples, JPL scientific natural-body lookup/ephemeris, public Launch Library, NASA NTRS. Gravitational waves use GWOSC; one measured strain workflow reads a public HDF5 fixture. NASA OSDR exposes only the historical CRS-8 cargo mission identifier and dates.
- Literature: arXiv preprints, Crossref DOI records, exact DataCite paper-to-dataset DOI links, and ADS official link-only. IceCube 2008–18 candidate search supports actual reduced catalogue rows; IceTracks DR2 metadata and published Auger shower summaries do not imply raw detector analysis.
- Compute: process-bounded scientific operators, units/time/coordinates, cosmology, catalog crossmatch, spectral and light-curve analysis, candidate periods, FITS/GeoTIFF plots, raster index/comparison/reprojection, detector strain analysis, and short-lived derived artifacts. Some operations require co-registered samples or approved, small product assets; do not infer cross-sensor comparability or scientific causality.

Use get_source_status to see the latest audit snapshot versus implemented routes, get_source_access for exact authentication requirements, and get_data_product for stable, short-lived handles returned by searches. Tool descriptions intentionally disclose partial coverage. Source and content rights are not inferred from anonymous access. If you need ESASky, see [its verification status and separate alternatives](docs/esasky-status.md).

## Calibrated optical and near-infrared sky pointing

Use `get_calibrated_sky_image` with ICRS RA/Dec and one of `ps1_g`, `ps1_r`, `ps1_i`, `ps1_z`, `ps1_y`, `2mass_j`, `2mass_h`, or `2mass_ks`. A match includes a direct original source link, sampled footprint, local finite-pixel count, filter and zero point, and SHA-256 checksums. The server reads a bounded public FITS file to verify it; it does not serve the archive bytes. The live Andromeda test resolves M31 once and inspects two wavelength regimes at that nuclear pointing. The 30-arcsecond PS1 cutout is not a whole-galaxy mosaic.

- [STScI Pan-STARRS cutout documentation](https://outerspace.stsci.edu/spaces/PANSTARRS/pages/298812251/PS1%2BImage%2BCutout%2BService): FITS cutouts use linear stack pixels. Native optical and infrared sampling are different. [STScI's PS1 FAQ](https://outerspace.stsci.edu/spaces/PANSTARRS/pages/298812205/PS1%2BFAQ%2B-%2BFrequently%2Basked%2Bquestions) specifically identifies M31 as an extreme case of extended light lost to stack background subtraction. Do not infer its total optical flux or colour from these data.
- [IRSA SIA route](https://irsa.ipac.caltech.edu/docs/program_interface/sia_2mass_allsky.html) selects All-Sky Atlas images, never the lossy Quicklook images. [IPAC's 2MASS FAQ](https://www.ipac.caltech.edu/2mass/releases/allsky/faq.html) defines `m = MAGZP - 2.5 log10(S)` for a positive integrated, background-subtracted signal `S` in native DN. Adjacent pixels are correlated. 2MASS is a University of Massachusetts/IPAC-Caltech project funded by NASA and NSF.

A common sky pointing and validated photometric headers do not imply matched PSFs, a common pixel grid, equivalent flux units, a cross-survey measured colour, or a license for archive-wide redistribution.

## Planck instrument bandpasses

`get_planck_bandpass` checks the combined nominal 30, 44, 70, 100, 143, 217, 353, 545 and 857 GHz instrument channels from the [NASA/IPAC Planck PR3 ancillary release](https://irsa.ipac.caltech.edu/data/Planck/release_3/ancillary-data/). Get native response metadata or request up to 30 original samples inside an explicit GHz window. The original RIMO product and table hashes are returned; full files remain at [IRSA LFI](https://irsa.ipac.caltech.edu/data/Planck/release_3/ancillary-data/LFI_Products.html) and [IRSA HFI](https://irsa.ipac.caltech.edu/data/Planck/release_3/ancillary-data/HFI_Products.html). Cite the release and [acknowledge IRSA](https://irsa.ipac.caltech.edu/ack.html) when using the data.

The LFI stored axis is in GHz; HFI uses inverse centimetres and is converted using the exact SI speed of light. The tool preserves response, native flags and uncertainty as published, including any zero placeholders. Peak sample frequency is not an effective frequency or a sky observation. The HFI 100 GHz source FITS has two identically named extensions with byte-identical native tables; both indices are recorded. The tool refuses ambiguous duplicates with differing tables. This route does not validate ESA PLA directly and is not a CMB map downloader.

## Released fast radio burst measurements

`get_frb121102_bursts` reads the [Berkeley SETI Breakthrough Listen release](https://seti.berkeley.edu/frb-machine/technical.html) behind [Zhang et al., 2018, Table 2](https://doi.org/10.3847/1538-4357/aadf31). The bounded tool verifies all 93 native IDs and both time columns, optionally filters by peak frequency, and pages by released burst index and source SHA-256. It maps published columns and reconstructs the full barycentric MJD from the publication's day offset, not UTC. Width is the integration window used for the reported fluence, not intrinsic width. Fluence is in Jy microseconds, not Jy milliseconds. This is one observing session; it does not establish a population distribution, periodicity, or artificial origin.

The release labels its datasets [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Cite Zhang et al., credit Breakthrough Listen, Berkeley SETI Research Center and Green Bank Telescope, and disclose any transformations. The general Breakthrough Listen search and huge filterbank files remain external.

## IceCube historical track candidates

`search_icecube_track_candidates` retrieves bounded pages from the [HEASARC 2008–2018 IceCube candidate catalogue](https://heasarc.gsfc.nasa.gov/W3Browse/all/icecubepsc.html). Results include reconstructed J2000 coordinates, angular uncertainty, archived MJD, and reconstructed **muon** energy, not true neutrino energy. A geometric cone match does not identify a source; atmospheric background dominates this sample. Do not combine it with overlapping IceCube releases. [The underlying IceCube data release](https://doi.org/10.7910/DVN/VKL316) is separately documented, as is the newer IceTracks DR2 metadata. This is not an alert feed or a reader for raw detector data.

HEASARC Chandra and XMM cone queries now use the service's supported inline binary VOTable rather than CSV, which the service rejected. The listed observation rows alone do not verify mission science files.

## Pierre Auger cosmic-ray showers

`get_auger_phase1_showers` reads the public [Phase-I highest-energy cosmic-ray catalog](https://opendata.auger.org/catalog/) associated with [the catalogue publication](https://doi.org/10.3847/1538-4365/aca537). There are 109 independent surface shower rows and 16 fluorescence reconstructions from 10 of those same events. The tool joins by exact event identifier and UTC timestamp, then groups fluorescence results by telescope site. It preserves the published EeV and g/cm² units and uncertainties. Use the optional energy filter on the surface reconstruction only. This selected sample is not appropriate for estimating an unbiased cosmic-ray spectrum.

The [Auger Open Data terms](https://opendata.auger.org/) state CC BY-SA 4.0 for open data. Credit the Pierre Auger Collaboration, cite the per-catalogue publication and the portal release where used, and preserve the data's share-alike terms. This is an auxiliary source, not a replacement for one of the 46 named requirements. It does not load raw traces, other event samples or the full 2024 release.

## Provenance and open-source reuse

- [NASA-PDS PDS MCP](https://github.com/NASA-PDS/pds-mcp-server/tree/403ed240eeca6216224a9ae00a6ab7b95d2888be): MIT context-URN cleanup and PDS search pattern adapted, keeping the original MIT notice in third_party/NASA-PDS-MIT.txt. Queries are encoded and limited to typed filters.
- [NASA-IMPACT Astroquery MCP](https://github.com/NASA-IMPACT/astroquery-mcp/tree/0849e2a9499cfbaa14ef259bb175477bff0f45fb): architecture reference, actual LICENSE file is Apache-2.0 at this revision. We kept a bounded domain tool interface rather than exposing every callable; no upstream code copied.
- [NASA Earthdata MCP](https://github.com/nasa/earthdata-mcp): architecture and CMR/harmony setup reference. No code copied from this repo.
- Provider licences and redistribution terms are distinct from software licences above.

## Release status

See ACCESS.md, operation_coverage.json, and release_evidence.json for verified and incomplete provider routes and reuse limits. The release requires a project-level code license, a clean local installation, successful real stdio calls in Claude Code and Codex, and provider/science evidence. The project code is available under the [MIT License](LICENSE), copyright 2026 Infinex Labs. Third-party notices and provider data terms remain separate. No cloud deployment or Claude Web connector is required. The separate local loopback HTTP/ASGI code is experimental and not required for use. Do not expose it directly to the internet.

Run `.venv/bin/python release_check.py` to see missing evidence. It does not deploy or contact any service. See [local client verification](docs/local-verification.md) for what was actually tested.

## ACE spacecraft magnetic field

`get_space_plasma_timeseries` reads the observed 16-second ACE MAG Level 2 [AC_H0_MFI](https://doi.org/10.48322/e0dc-0h53) series in nT through NASA CDAWeb. Request up to ten minutes with explicit timezone offsets and optionally set `include_gse_vector=true` for native GSE X/Y/Z components. Times mark the start of each averaging interval. The provider's fill value becomes null. This is not real-time forecasting, measured plasma density or an Earth-surface field record. The native quality-flag column is not included.

A representative live HAPI window was independently matched to the [original SPDF daily CDF](https://spdf.gsfc.nasa.gov/pub/data/ace/mag/level_2_cdaweb/mfi_h0/2009/ac_h0_mfi_20090601_v05.cdf). No native CDFs are rehosted. Credit ACE MAG and NASA SPDF/CDAWeb and follow the [ACE Level 2 publication and acknowledgement guidance](https://izw1.caltech.edu/ACE/ASC/level2/policy_lvl2.html). The [NASA archive policy](https://spdf.gsfc.nasa.gov/data_use_policy.html) is qualified by product-specific terms.

## Verified release assets: geomagnetic Kp and LIGO strain

`get_space_weather` accesses the [original NOAA/SWPC 3-hour Kp JSON feed](https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json). It distinguishes provider-labelled observations, estimates and forecasts, gives UTC validity slots, and does not invent an issuance time or treat forecasts as observations. Revised records receive different stable handles. Credit NOAA/NWS SWPC and follow its [use guidance](https://www.weather.gov/disclaimer); do not present derived products as official warnings.

`analyze_gravitational_wave_event` uses the original [GW150914 release](https://gwosc.org/events/GW150914/) (dataset DOI 10.7935/K5MW2F23), restricted to the published 32-second H1 or L1 4096 Hz HDF5 V2 assets. Asset provenance contains both the independently pinned SHA-256 and [provider's published compatibility checksum](https://gwosc.org/GW150914data/md5.txt). The filter returns a derived plot with the segment's original one-second data-quality and injection bit masks; it does not perform a detection, substitute a modeled waveform or apply the category masks as vetoes. Original files remain at GWOSC. They are CC BY 4.0; see [citation and acknowledgements](https://gwosc.org/acknowledgement/).

For the combined live acceptance test, save separate direct downloads of the Kp endpoint as `swpc.json`, the provider's checksum list as `published-md5.txt`, and the two V2 32-second files as `H-H1.h5` and `L-L1.h5` in a temporary directory. Pass that directory to `python tests/live_release_assets.py`. The original device files are not included in this package.

## Daily station climate and Mars surface measurements

`search_noaa_climate` returns a bounded U.S. [GHCN-Daily v3](https://doi.org/10.7289/V5D21VHZ) subset: TMAX and TMIN in °C and PRCP in mm, with per-field native source, measurement and quality flags. Trace precipitation stays labelled as trace even if the API displays zero. Observation dates and HHMM labels are not UTC timestamps. Non-U.S. data link to the publisher; see [NCEI's use and distribution guidance](https://www.ncei.noaa.gov/pub/data/cdo/documentation/GHCND_documentation.pdf). The separate local CDO route does not use a real credential in the test suite or operate on staging.

`get_insight_rad_record` returns one fixed-width source row from supported [NASA InSight Mars RAD raw data](https://doi.org/10.17189/1517568), with the versioned product, labels, SHA-256 and applicable [NASA archive data policy](https://science.data.nasa.gov/about/license). Instrument counts are not calibrated temperatures. Other PDS profiles may have different rights and support.

To reproduce the independent GHCN-Daily verification, download NOAA's Central Park [native station file](https://www.ncei.noaa.gov/pub/data/ghcn/daily/all/USW00094728.dly) to a temporary path. Run `python tests/live_ghcn_daily.py PATH_TO_FILE`. Neither NOAA's full file nor InSight's full raw table is included here.

## Exoplanet data and SDSS optical spectra

`search_exoplanets` uses the NASA Exoplanet Archive PSCompPars and TOI TAP catalogue subsets. Confirmed planets are distinct from PC/APC candidates. Native signed uncertainties and limit flags are retained. Composite distance and radius can come from different references; reference links distinguish the original publication from an archive calculation where the supported fields contain those citations. See the [archive attribution guidance](https://exoplanetarchive.ipac.caltech.edu/docs/acknowledge.html) and cite original sources. Results are bounded catalogue rows, not a completeness claim or access to the referenced papers.

For an exact DR17 catalogue ID, run `search_sdss_spectra` with `release="dr17"`; matching legacy products expose plate, MJD and fiber for `get_sdss_dr17_optical_spectrum`. The latter reads bounded science pixels from the archive's original legacy run2d=26 [DR17 spectra](https://www.sdss4.org/dr17/spectro/spectro_access/). Offsets plus a fingerprint let you page one version. Native flux density, inverse variance and bit masks accompany vacuum wavelength; this is not the model or sky vector and does not apply mask categories. No FITS rehosting or inference across release views. Follow the [SDSS public-data use policy](https://www.sdss.org/collaboration/) and [acknowledgement guidance](https://sdss.org/collaboration/citing-sdss/).

Run `python tests/live_exoplanet_catalogues.py` to cross-check JSON tool results against native TAP CSV. For SDSS, download [the independent DR17 mirror copy](https://dr17.sdss.org/sas/dr17/sdss/spectro/redux/26/spectra/lite/0266/spec-0266-51602-0001.fits) to a temporary path and run `python tests/live_sdss_coadd.py PATH_TO_FITS`.

## Native lunar tiles and HiRISE Mars optical rasters

`get_moon_trek_tile` verifies a specific NASA LRO WAC lunar mosaic layer (WMTS grid and full original 256×256 JPEG) and returns lunar bounds and SHA-256 provenance. It is a rendered tile rather than calibrated radiance or elevation. See [NASA's public lunar map](https://trek.nasa.gov/moon/) and [Trek WMTS documentation](https://trek.nasa.gov/tiles/apidoc/trekAPI.html).

`get_hirise_ard_sample` reads an 8×8 or smaller native window from an anonymous [USGS HiRISE uncontrolled red ARD](https://www.usgs.gov/centers/astrogeology-science-center/science/analysis-ready-data) COG. It checks the exact CC0 source item, exposes native Mars raster coordinates, bytes read and stored DN, and describes the scale and offset without silently applying them. This camera product is not elevation or certified geolocation. It returns a sample, not the full science asset. Credit USGS Astrogeology and NASA/JPL/University of Arizona HiRISE.

`tests/live_planetary_assets.py` consumes a temporary directory with independently downloaded official fixtures `moon.xml` (WMTS capabilities) and `lunar.jpg` (LRO WAC tile 3/4/7), and then verifies a live HiRISE native COG slice.

The NASA LAMBDA sample tool `get_wmap_ilc_sample` reads 1–32 native pixels by
zero-based index in the Galactic, NESTED HEALPix grid (NSIDE 512) of the [WMAP
DR5 nine-year ILC map](https://lambda.gsfc.nasa.gov/product/wmap/dr5/ilc_map_get.html).
The values are thermodynamic mK anisotropy, not absolute temperature or
independent measurements at the native pixel spacing. The map is smoothed
to 1°; see the [WMAP supplement](https://lambda.gsfc.nasa.gov/product/wmap/dr5/pub_papers/nineyear/supplement/WMAP_supplement.pdf#page=88)
for the qualifications below about 10°. The FITS `N_OBS` values are
placeholders. The live fixture compares the header and sampled row bytes
with the documented official mirror. No full-map asset is rehosted.

`get_calibrated_sky_image` can optionally include a native 5×5 sample with
`include_native_pixels=true`. Rows are in original FITS array order, not
north-up display orientation, and invalid entries are null. The original
FITS stay on their official archive. The separately linked
[MAST data policy](https://archive.stsci.edu/publishing/data-use),
[PS1 acknowledgment](https://outerspace.stsci.edu/spaces/PANSTARRS/overview),
and [2MASS All-Sky documentation](https://irsa.ipac.caltech.edu/data/2MASS/docs/releases/allsky/)
apply to the named routes. In particular, Digitized Sky Survey preview
links are **not** a commercial-reuse fallback for PS1.

For generated PS1 cutouts the wire and whole-FITS digests identify the
specific response; FITS creation metadata can change on a new request.
The science-array digest is separate and canonicalizes the decoded native
image values without WCS, units, or calibration metadata. Compare that
metadata separately before treating cutouts as scientifically equivalent.

`get_gibs_tile(verify_bytes=true)` verifies the advertised historical day
and fully decodes a native 512-pixel Terra/Aqua MODIS GIBS JPEG. The
geographic 250m matrix is a padded CRS84 grid, not Web Mercator. For
example, level 6 uses 80 columns and 40 rows. The returned Earth bounds
clip the matrix footprint at the poles and dateline. Use the source
layer credit. This is rendered imagery, not quantitative reflectance
or a guarantee of cloud-free coverage.

The Earth Search Sentinel-2 Collection 1 Level-2A public COG crop
retains the source scene and band, the acquisition-year Copernicus
credit, and the [Sentinel data notice](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice)
in its GeoTIFF tags and manifest. The values are native samples,
not automatically calibrated or cloud-masked. The Delhi fixture
checks B04, the quality mask, and each exported artifact separately.

For `source="earthdata_cmr", collection="MOD13Q1"`, the catalogue
uses the pinned LP DAAC v061 collection and reports the composite
interval and named tiles. A 16-day composite is not a daily observation.
Browse links are provider-side quicklooks; the original HDF needs
[Earthdata Login through LP DAAC](https://git.earthdata.nasa.gov/projects/LPDUR/repos/lpdaac_cloud_data_access/browse).
This route does not sign, proxy, or fetch the protected original.

The separate `source="copernicus", collection="sentinel-2-l2a"` path
returns public Copernicus Data Space STAC metadata. It identifies the
original SAFE package by UUID, preserves the sensing timestamp and
native band declarations, and points to the official account workflow
for OData downloads. No JP2 pixels or SAFE packages are downloaded by
this tool. Use the open Earth Search path above for supported COG crops.


Gaia DR3 Main Source Catalogue rows are local noncommercial research
or education only. If that is your use, set
`gaia_use="noncommercial_research"` on `get_gaia_dr3_source`, the Gaia
TAP cone, or the named VizieR CfA cone. Hosted staging and unspecified use
return archive links only. Preserve the
[ESA archive terms](https://www.cosmos.esa.int/web/esdc/terms-and-conditions)
and ESA/Gaia/DPAC credit. Source IDs are strings scoped to DR3, not
cross-release identifiers. Coordinates refer to Julian epoch J2016.0
(TCB); parallax and its uncertainty are in milliarcseconds. No distance,
epoch propagation, or zero-point correction is inferred.

For ALMA's exact DSHARP AS 209 release, use
`get_alma_dsharp_continuum(start_bin=0, limit=10)` for the original
azimuthally averaged continuum radial profile. Signed intensities are
kept, while undefined Planck brightness temperatures are null.
`verify_native_pixels=true` reads the 3×3 central region of the separate
fiducial Stokes-I continuum FITS in native Jy/beam, using two bounded
byte ranges. Beams, angular pixel scale, physical frequency and the FK5
reference are distinct. The returned brightness temperatures are not
dust temperatures. Use ALMA acknowledgement ADS/JAO.ALMA#2016.1.00484.L
and cite the [DSHARP papers](https://almascience.eso.org/almadata/lp/DSHARP/).
The original calibrated FITS remains at ALMA; no raw data is rehosted.

## Solar Dynamics Observatory browse imagery

`get_sdo_observation` finds a time-bounded Helioviewer AIA 335 Å browse frame.
It reports the precise UTC exposure, the offset from your requested time, and
an exact source header. Use `verify_browse=true` to confirm the stored JP2
decodes and its embedded metadata agree. The browser image is not calibrated
FITS, and its pixels are not a measurement of solar flux. Apply the
[NASA SDO rules for browse-use and attribution](https://sdo.gsfc.nasa.gov/data/rules.php),
particularly the requirement for PI consent before scientific analysis or publication.

## Developer checks

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python tests/smoke_mcp.py
.venv/bin/python tests/smoke_universe_plugin.py
```

`tests/smoke_codex_local.py` checks the real Codex CLI with an isolated
temporary home. It does not sign in or call a model. The optional scripts
named `tests/live_*.py` query specific upstream data paths and may be
affected by provider outages. No provider credentials are required for
the local smoke tests.
