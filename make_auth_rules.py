"""Generation source for the checked-in JSON registry."""
import json
from verify import read_registry

def entry(mode,label,url,note):
    return [mode,label,url,note]

matrix={}
def add(source,route,*,search=None,download=None,process=None):
    row=matrix.setdefault(source,{"default":route,"routes":{}})
    row["routes"][route]={k:v for k,v in (("search",search),("download",download),("process",process)) if v}

def public(url, note="No individual key for the listed public route. Data and reuse terms still apply."):
    return entry("none",None,url,note)
def gated(mode,label,url,note):
    return entry(mode,label,url,note)

gibs="https://nasa-gibs.github.io/gibs-api-docs/access-basics/"
add("nasa_gibs","modis_truecolor_wmts",search=public(gibs,"Public Terra/Aqua MODIS rendered imagery layer metadata and daily coverage."),
    download=public(gibs,"Anonymous official 512px rendered JPEG links. Check the named layer credits; raw science data have different routes."))
e84="https://registry.opendata.aws/sentinel-2-l2a-cogs/"
e84c1="https://earth-search.aws.element84.com/v1/collections/sentinel-2-c1-l2a"
add("earth_search","public_subset",search=public(e84,"Public catalogue; asset access and rights vary by collection."))
add("earth_search","sentinel2_c1_public_cog",search=public(e84c1,"Named public Collection 1 Level-2A STAC."),
    download=public(e84,"Bounded public Sentinel-2 COG ranges; cropped artefacts preserve source credit and legal notice. Other collections not covered."))
earth="https://urs.earthdata.nasa.gov/documentation/for_users/user_token"
add("earthdata_cmr","cmr_public",search=public("https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html"),
    download=gated("not_verified",None,earth,"Inspect the exact granule and DAAC. Some assets are anonymous and others require Earthdata Login."))
modis_cmr="https://cmr.earthdata.nasa.gov/search/concepts/C1748066515-LPCLOUD.html"
lpdaac="https://git.earthdata.nasa.gov/projects/LPDUR/repos/lpdaac_cloud_data_access/browse"
add("earthdata_cmr","lpcloud_mod13q1_v061",search=public(modis_cmr,"Exact LP DAAC Terra MODIS v061 public CMR granule metadata."),
    download=gated("account","NASA Earthdata Login account",lpdaac,"Original LP DAAC HDF requires Earthdata Login; Universe links to the provider without signing, proxying or following asset redirects."))
add("earthdata_cmr","earthdata_protected",search=gated("token","Earthdata Login bearer token",earth,"Only for Earthdata-authorized metadata."),
    download=gated("token","Earthdata Login bearer token",earth,"Connect Earthdata for this protected collection; provider approval can also apply."))
add("asf","sentinel_search",search=public("https://docs.asf.alaska.edu/api/basics/"),
    download=gated("account","NASA Earthdata Login", "https://docs.asf.alaska.edu/asf_search/downloading/","Connect an Earthdata account for protected ASF files; some missions have additional agreements."))
add("copernicus","stac",search=public("https://documentation.dataspace.copernicus.eu/APIs/STAC.html","Public metadata; Sentinel-2 L2A coverage includes exact sensing time, tile and protected SAFE package identity."),
    download=gated("oauth","Copernicus Data Space bearer token","https://documentation.dataspace.copernicus.eu/notebook-samples/sentinelhub/getting_started/migration_from_scihub_guide.html","Original Sentinel-2 L2A SAFE package OData requires a Copernicus account and access token. Universe does not retrieve the package."))
add("copernicus","sentinel_hub",process=gated("oauth","Copernicus OAuth client ID and secret","https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Overview/Authentication.html","Connect an application configured for Sentinel Hub Processing."))
usgs=gated("token","ERS account and M2M application token","https://www.usgs.gov/media/files/m2m-application-token-documentation","Create an M2M Application Token in an eligible USGS ERS account; use login-token, not the user's password.")
add("usgs_earthexplorer","m2m",search=usgs,download=usgs)
add("usgs_earthexplorer","landsatlook_stac",search=public("https://landsatlook.usgs.gov/stac-server","Public Landsat Collection 2 metadata. Separate from the credentialed M2M and cloud data access paths."))
firms=gated("api_key","FIRMS MAP_KEY","https://firms.modaps.eosdis.nasa.gov/api/map_key/","NASA FIRMS needs a MAP_KEY for this area query. Create one with NASA, add it to your local Universe MCP configuration, then retry.")
add("nasa_firms","area_api",search=firms,download=firms)
add("noaa_ncei","access_data_service",search=public("https://www.ncei.noaa.gov/access/search/documentation/data-service/","Anonymous U.S. GHCN-Daily subset. Non-U.S. stations link out under NCEI data-use guidance."))
add("noaa_ncei","cdo_v2",search=gated("token","NOAA CDO Web Services token","https://www.ncei.noaa.gov/cdo-web/token","CDO needs a token. The separately named NCEI Access Data Service route has a public subset."))
isro=gated("account","Bhoonidhi account / API bearer token","https://bhoonidhi.nrsc.gov.in/bhoonidhi-api/index.html","Use eligible Bhoonidhi credentials through the provider's API authorization flow. Some datasets still need purchase or approval.")
add("isro_bhoonidhi","stac_api",search=isro,download=isro)
add("jaxa_gportal","gportal",search=public("https://eolp.jaxa.jp/webapi/references/csw.html","The selected public metadata/CSW route does not ask for a G-Portal account."),
    download=gated("portal","Registered G-Portal account","https://www.gportal.jaxa.jp/user/regist?lang=en","Sign in directly to JAXA to obtain permitted products. No key-collection or password relay is implemented."))
add("eumetsat","datastore_v2",search=public("https://api.eumetsat.int/data/browse/"),
    download=gated("oauth","EUMETSAT User Portal OAuth","https://user.eumetsat.int/news-events/events/tra.events.2776","Use EUMDAC 4.0 or documented OAuth2 for Data Access v2."))
add("eumetsat","datastore_legacy",download=gated("token","EO Portal consumer key and secret (legacy)","https://user.eumetsat.int/resources/user-guides/frequently-asked-questions-for-data-store","Legacy access only where supported; prefer v2 OAuth."))
add("planetary_computer","stac",search=public("https://planetarycomputer.microsoft.com/docs/quickstarts/reading-stac/"),
    download=gated("signed_asset","Expiring SAS URL","https://planetarycomputer.microsoft.com/docs/concepts/sas/","Sign through the Data Access API or SDK when required; this is normally server-side and not a pasted user key. Some releases may have additional requirements."))
mast="https://jwst-docs.stsci.edu/accessing-jwst-data/mast-api-access"
ps1="https://outerspace.stsci.edu/spaces/PANSTARRS/pages/298812251/PS1%2BImage%2BCutout%2BService"
irsa_atlas="https://irsa.ipac.caltech.edu/docs/program_interface/sia_2mass_allsky.html"
add("irsa","public_subset",search=public("https://irsa.ipac.caltech.edu/docs/program_interface/","No individual credential documented for this named public catalogue path. This does not verify the download or every dataset."))
add("irsa","2mass_all_sky_atlas",search=public(irsa_atlas),download=public(irsa_atlas,"Original public All-Sky Atlas FITS; Universe verifies it and links to IRSA, without rehosting."))
add("mast","public",search=public(mast),download=public(mast))
add("mast","panstarrs_stack_cutout",search=public(ps1),download=public(ps1,"Anonymous bounded PS1 optical stack science cutouts; other missions and redistribution are separate."))
add("mast","exclusive_access",download=gated("entitlement","MyST account and Auth.MAST token",mast,"Only an eligible user can access EAP products. The public Universe MCP does not unlock embargoed data."))
eso="https://archive.hq.eso.org/cms/eso-data/programmatic-access/authentication-and-authorisation.html"
add("eso","public",search=public(eso),download=public(eso))
harps_public="https://www.eso.org/sci/observing/phase3/release_description.html"
add("eso","harps_phase3_hd10700",search=public(harps_public,"Exact released HARPS HD10700 ObsCore metadata."),
    download=public(harps_public,"Bounded native Phase 3 FITS read for the exact published observation. Follow ESO attribution."))
add("eso","proprietary",search=gated("entitlement","ESO account and OAuth/OIDC token",eso,"User must already have metadata permission; public Universe MCP only handles released products."),
    download=gated("entitlement","ESO account and OAuth/OIDC token",eso,"User must already have file permission; public Universe MCP only handles released products."))
alma="https://almascience.eso.org/alma-data/alma-data-b-1"
add("alma","public",search=public(alma),download=public(alma))
dsharp="https://almascience.eso.org/almadata/lp/DSHARP/"
add("alma","dsharp_as209_continuum",search=public(dsharp,"Named public DSHARP AS 209 processing release, original author radial profile and fixed calibrated sample."),
    download=public(dsharp,"Original FITS and radial profile are available at ALMA; no full-file relay. Use ALMA project acknowledgement and cite DSHARP; other datasets and republication are separate."))
add("alma","proprietary",download=gated("entitlement","Authorized ALMA account",alma,"Only eligible investigators or delegates; proprietary data is outside the public product."))
gaia="https://www.cosmos.esa.int/web/gaia-users/archive/programmatic-access"
gaia_terms="https://www.cosmos.esa.int/web/esdc/terms-and-conditions"
add("gaia","public_tap",search=public(gaia,"No credential for DR3 TAP. Bounded rows for local noncommercial research or education only; hosted returns an archive link."),
    download=gated("rights","ESA authorization for commercial use",gaia_terms,"CC BY-NC 3.0 IGO; commercial use requires prior authorization. No bulk feed is enabled."))
add("vizier","public_subset",search=public("https://cdsarc.cds.unistra.fr/viz-bin/cat/I/355","No credential for the named Gaia DR3 CfA mirror. Local noncommercial rows only; hosted returns a CDS link."),
    download=gated("rights","ESA authorization for commercial use",gaia_terms,"The named VizieR Gaia catalogue does not change ESA Gaia data terms; no bulk feed is enabled."))
add("gaia","private_workspace",process=gated("account","ESA Gaia Archive account",gaia,"Account needed for personal workspace features; ordinary public queries don't require it."))
add("nasa_open_apis","apod_latest",search=public("https://science.nasa.gov/wp-json/wp/v2/apod-basic/","The replacement APOD latest feed was anonymous; image reuse rights and historical date semantics are separate."))
nasa_images="https://api.nasa.gov/"
add("nasa_open_apis","image_library_as11",search=public(nasa_images,"Anonymous exact NASA Image and Video Library record AS11-40-5903."),
    download=public(nasa_images,"Public original NASA JPEG checked via a bounded fetch. Credit NASA and follow the media guidelines."))
add("nasa_open_apis","api_nasa_gov",search=gated("api_key","NASA api.nasa.gov key","https://api.nasa.gov/assets/html/authentication.html","For API routes that still require it. Some accept a quota-limited DEMO_KEY. Do not apply a global NASA credential rule."))
add("nasa_donki","ccmc_public",search=public("https://ccmc.gsfc.nasa.gov/tools/DONKI/","Anonymous historical CCMC event catalogue. Public FLR checked against an exact provider version page. Follow CCMC publication and collaboration guidance; not an operational feed."))
add("nasa_ads","public_service",search=gated("rights","ADS API bearer token and permission for redistribution","https://ui.adsabs.harvard.edu/help/terms/","Display official links only. A user-supplied bearer token does not authorize serving API-derived records to third parties."))
add("nasa_ads","authorized_private",search=gated("token","ADS API bearer token","https://ui.adsabs.harvard.edu/help/api/","Private eligible API use only. The prototype does not connect to ADS or serve results."))
st=gated("account","Space-Track registered account","https://www.space-track.org/documentation","Use eligible account authorization under Space-Track terms. Do not collect the password in chat or expose restricted tiers.")
add("space_track","registered_api",search=st,download=st)
add("launch_library","public_api",search=public("https://thespacedevs.com/llapi","Anonymous standard access is rate-limited."))
add("launch_library","higher_quota",search=gated("optional_key","The Space Devs API key","https://github.com/TheSpaceDevs/Tutorials/blob/main/faqs/faq_TSD.md","Only consider a key when the standard public quota is insufficient."))
hv="https://api.helioviewer.org/docs/v2/api/api_groups/jpeg2000.html"
add("sdo","helioviewer_preview",search=public(hv,"Public time-bounded SDO AIA 335 browse catalogue with exact stored image header."),
    download=public(hv,"Named original Helioviewer browse JP2, not calibrated FITS. Credit NASA/SDO and follow the SDO browse-use conditions."))
add("sdo","jsoc_science_export",download=gated("portal","JSOC export registration where required","https://sdo.gsfc.nasa.gov/data/dataaccess.php","Use the official archive route and confirm the exact export registration or email flow; Helioviewer previews do not prove calibrated FITS export."))
add("esa_planck","legacy_archive",search=gated("portal",None,"https://pla.esac.esa.int/pla/","Direct ESA archive link-out. The IRSA Planck PR3 RIMO mirror has its own route."),
    download=gated("portal",None,"https://pla.esac.esa.int/pla/","Use the official product basket/download workflow until a supported machine route is verified."))
planck_rimo="https://irsa.ipac.caltech.edu/data/Planck/release_3/ancillary-data/"
add("esa_planck","irsa_pr3_rimo",search=public(planck_rimo),
    download=public(planck_rimo,"Anonymous, pinned LFI and HFI instrument-model FITS from the NASA/IPAC mirror. Not direct PLA access or map download."))
bl_open="https://seti.berkeley.edu/frb-machine/technical.html"
add("breakthrough_listen","released_sample",download=public("https://breakthroughinitiatives.org/opendatasearch","No login for the sampled/released subset only; any other product needs individual review."))
add("breakthrough_listen","frb121102_table2",search=public(bl_open),
    download=public(bl_open,"Anonymous original released Table 2 CSV, CC BY 4.0 with attribution. Other data families are separate."))
ice_release="https://icecube.wisc.edu/science/data-releases/"
ice_heasarc="https://heasarc.gsfc.nasa.gov/W3Browse/all/icecubepsc.html"
add("icecube","public_subset",search=public(ice_release,"Public release metadata. File and reuse rules depend on the exact release."))
add("icecube","heasarc_icecubepsc",search=public(ice_heasarc,"Public 2008–2018 track candidate catalogue through HEASARC; not original detector file access."))
spdf_ace = "https://spase-metadata.org/NASA/NumericalData/ACE/MAG/L2/PT16S"
add("spdf","public_subset",search=public("https://cdaweb.gsfc.nasa.gov/WebServices/","General CDAWeb catalogue reference; the verified sample is the explicit ACE MAG route."))
add("spdf","ace_mag_16s",search=public(spdf_ace,"Anonymous bounded ACE MAG HAPI data. Review ACE Level 2 data use guidance."),
    download=public("https://spdf.gsfc.nasa.gov/pub/data/ace/mag/level_2_cdaweb/mfi_h0/","Original ACE science CDF downloads at SPDF; Universe MCP does not rehost the files."))
add("noaa_swpc","public_subset",search=public("https://www.swpc.noaa.gov/products-and-data"))
kp="https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json"
add("noaa_swpc","kp_3hour",search=public(kp,"Anonymous NOAA 3-hour Kp rows, with observations, estimates and forecasts distinct."),
    download=public(kp,"Original operational NOAA JSON product. No NOAA endorsement or operational alert guarantees."))
add("gwosc","public_subset",search=public("https://gwosc.org/api/"))
gw="https://gwosc.org/events/GW150914/"
add("gwosc","gw150914_strain",search=public(gw,"Official event metadata is distinct from the detector files."),
    download=public(gw,"Anonymous GW150914 32-second H1/L1 V2 4096 Hz HDF5 originals; CC BY 4.0 and GWOSC acknowledgements."))
add("nasa_pds","public_subset",search=public("https://pds.nasa.gov/datasearch/pds4-search/"))
rad="https://pds-geosciences.wustl.edu/missions/insight/hp3rad.htm"
add("nasa_pds","insight_rad_raw",search=public(rad,"Exact versioned public InSight RAD record."),
    download=public(rad,"Original archive label and a bounded native RAD row. Instrument counts are not calibrated temperatures."))
add("nasa_exoplanet_archive","public_subset",search=public("https://exoplanetarchive.ipac.caltech.edu/docs/TAP/usingTAP.html","Anonymous bounded TAP PSCompPars and TOI table queries; respect archive and original publication attribution."))
add("sdss","public_subset",search=public("https://www.sdss.org/dr20/data_access/"))
sdss17="https://www.sdss4.org/dr17/spectro/spectro_access/"
add("sdss","dr17_legacy_lite",search=public(sdss17,"No account for exact SpecObjAll released row lookup."),
    download=public(sdss17,"No authentication for original public DR17 legacy run2d=26 coadded lite FITS. The archive is the source of record."))
moon="https://trek.nasa.gov/tiles/apidoc/trekAPI.html"
add("moon_trek","public_subset",search=public(moon))
add("moon_trek","lro_wac_wmts",search=public(moon,"Anonymous published global lunar tile matrix."),
    download=public(moon,"Original rendered LRO WAC moon tile; not calibrated science pixels."))
mars="https://www.usgs.gov/centers/astrogeology-science-center/science/analysis-ready-data"
add("usgs_astrogeology","public_subset",search=public(mars))
add("usgs_astrogeology","hirise_ard_red",search=public(mars,"Exact published CC0 Mars HiRISE ARD STAC row."),
    download=public(mars,"Bounded native sample from published public COG; credit USGS Astrogeology and HiRISE."))
lambda_ilc="https://lambda.gsfc.nasa.gov/product/wmap/dr5/ilc_map_get.html"
add("nasa_lambda","released_sample",download=public("https://lambda.gsfc.nasa.gov/product/aws/",
    "Other known archive references are separate; header checks do not validate a science file."))
add("nasa_lambda","wmap_dr5_ilc",search=public(lambda_ilc,"Known exact nine-year ILC product with native pixel query."),
    download=public(lambda_ilc,"Public native FITS map at LAMBDA; MCP reads bounded spans without rehosting. Acknowledge LAMBDA and WMAP."))
heasarc_vo="https://heasarc.gsfc.nasa.gov/docs/vo/"
add("heasarc","public_subset",search=public(heasarc_vo,"Public historical catalogue cone searches; original files are separate."))
rass="https://heasarc.gsfc.nasa.gov/W3Browse/rosat/rassbsc.html"
add("heasarc","rassbsc",search=public(rass,"Anonymous exact ROSAT bright source record through HEASARC TAP."),
    download=public(rass,"Original compressed TDAT fetched for an optional native row check. Cite the catalogue and HEASARC."))
for rec in read_registry():
    i=rec["id"]
    if i not in matrix:
        if rec["probe_type"]=="fits":
            add(i,"released_sample",download=public(rec["docs"],"No login for the sampled/released subset only; any other product needs individual review."))
        else:
            add(i,"public_subset",search=public(rec["docs"],"No individual credential documented for this named public catalogue path. This does not verify the download or every dataset."))
        # This default documents only the narrow public catalogue, not an asset route.
assert len(matrix)==len(read_registry())==46
with open("auth_rules.json","w",encoding="utf-8") as f: json.dump(matrix,f,indent=2,ensure_ascii=False);f.write("\n")
