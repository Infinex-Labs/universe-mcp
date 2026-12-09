"""Provider access rules. Values here are documentation, never credentials."""
import json
from pathlib import Path
from typing import Literal

LOCAL_CONFIG = {("nasa_firms", "area_api"): "UNIVERSE_FIRMS_MAP_KEY",
                ("noaa_ncei", "cdo_v2"): "UNIVERSE_NOAA_CDO_TOKEN"}

Operation = Literal["search", "download", "process"]
RULES = json.loads(Path(__file__).with_name("auth_rules.json").read_text(encoding="utf-8"))

AUX_RULES = {"pierre_auger":{"default":"phase1_summary","routes":{"phase1_summary":{
    "search":["none",None,"https://opendata.auger.org/catalog/","Anonymous published Phase-I summary rows, not the full Auger archive."],
    "download":["none",None,"https://opendata.auger.org/catalog/","Two original small CSV tables; preserve provider attribution and share-alike terms."]
}}}}


def provider_access(source: str, operation: Operation, route: str | None = None):
    """Access status for the exact documented route; unknown routes fail closed."""
    plan=RULES.get(source) or AUX_RULES.get(source)
    if not plan:
        return {"source":source,"operation":operation,"status":"unknown_source"}
    resolved=route or plan["default"]
    info=plan["routes"].get(resolved,{}).get(operation)
    if not info:
        return {"source":source,"route":resolved,"operation":operation,"status":"not_verified",
                "message":"Authentication for this route/operation is not verified. No credential is requested.",
                "routes":sorted(plan["routes"])}
    mode,label,url,detail=info
    status={
        "none":"no_user_credential_required","api_key":"credential_required","token":"credential_required",
        "account":"sign_in_required","oauth":"sign_in_required","signed_asset":"server_signing_required",
        "optional_key":"optional_credential","portal":"provider_portal_required",
        "entitlement":"entitlement_required","rights":"rights_restricted","not_verified":"not_verified"
    }[mode]
    local_var=LOCAL_CONFIG.get((source, resolved)) if operation=="search" else None
    public_adapter = (source, resolved, operation) in {("usgs_earthexplorer", "landsatlook_stac", "search"), ("jaxa_gportal","gportal","search"), ("eumetsat","datastore_v2","search"), ("breakthrough_listen","frb121102_table2","search"), ("breakthrough_listen","frb121102_table2","download"), ("icecube","heasarc_icecubepsc","search")}
    public_adapter = public_adapter or (source,resolved,operation) in {
        ("nasa_osdr","public_subset","search"),
        ("nasa_exoplanet_archive","public_subset","search"),
        ("sdss","dr17_legacy_lite","search"), ("sdss","dr17_legacy_lite","download"),
        ("moon_trek","lro_wac_wmts","search"), ("moon_trek","lro_wac_wmts","download"),
        ("usgs_astrogeology","hirise_ard_red","search"), ("usgs_astrogeology","hirise_ard_red","download"),
        ("nasa_lambda","wmap_dr5_ilc","search"), ("nasa_lambda","wmap_dr5_ilc","download"),
        ("earthdata_cmr","lpcloud_mod13q1_v061","search"),
        ("alma","dsharp_as209_continuum","search"), ("alma","dsharp_as209_continuum","download"),
        ("jpl_horizons","public_subset","search"),
        ("eso","public","search"), ("eso","harps_phase3_hd10700","search"), ("eso","harps_phase3_hd10700","download"),
        ("data_nasa_gov","public_subset","search"), ("heasarc","public_subset","search"),
        ("heasarc","rassbsc","search"), ("heasarc","rassbsc","download"),
        ("nasa_open_apis","image_library_as11","search"), ("nasa_open_apis","image_library_as11","download"),
        ("nasa_donki","ccmc_public","search"), ("nasa_ntrs","public_subset","search"),
        ("sdo","helioviewer_preview","search"), ("sdo","helioviewer_preview","download"), ("copernicus","stac","search"),
        ("earth_search","sentinel2_c1_public_cog","search"), ("earth_search","sentinel2_c1_public_cog","download"),
        ("nasa_gibs","modis_truecolor_wmts","search"), ("nasa_gibs","modis_truecolor_wmts","download"),
        ("mast","panstarrs_stack_cutout","search"), ("mast","panstarrs_stack_cutout","download"),
        ("irsa","2mass_all_sky_atlas","search"), ("irsa","2mass_all_sky_atlas","download"),
    }
    result={"source":source,"route":resolved,"operation":operation,"status":status,
            "credential_type":mode,"credential_name":label,"official_setup_url":url,"message":detail,
            "adapter_state":"implemented_local" if local_var else "implemented_public" if public_adapter or source in AUX_RULES else "policy_only"}
    if mode in {"api_key","token","account","oauth","entitlement","optional_key"}:
        result["secret_handling"]="Do not paste keys or credentials into chat or an MCP tool. Use trusted local configuration or the future secure connection page."
    if (source,resolved,operation) in {("gaia","public_tap","search"),("vizier","public_subset","search")}:
        result.update(adapter_state="implemented_local_noncommercial",
                      rights_reference="https://www.cosmos.esa.int/web/esdc/terms-and-conditions",
                      hosted_mode="link_only")
    if source == "space_track" and resolved == "registered_api":
        register = "https://www.space-track.org/auth/createAccount"
        result.update(portal_url="https://www.space-track.org/", registration_url=register,
                      terms_url=register,
                      message="Use the provider portal with your own approved account. Universe MCP does not log in, retrieve orbital records, or redistribute Space-Track data.",
                      secret_handling="Do not paste Space-Track credentials into chat, an MCP tool, or local MCP configuration.")
    if (source, resolved, operation) == ("usgs_earthexplorer", "m2m", "search"):
        result.update(adapter_state="implemented_local_fixture_only",
                      local_enable_variable="UNIVERSE_USGS_M2M_ENABLED",
                      local_config_variables=["UNIVERSE_USGS_M2M_USERNAME", "UNIVERSE_USGS_M2M_APP_TOKEN"],
                      local_setup="Opt in locally only after account approval. Set the enable flag to 1 and supply both values through a trusted secret environment.")
    if local_var:
        result.update(local_config_variable=local_var,
                      local_setup="Configure this variable in the local MCP server process's secret environment; then retry.")
    return result
