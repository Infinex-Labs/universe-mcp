# ESASky access and separate alternatives

The [official ESASky portal](https://sky.esa.int/) and [TAP interface](https://sky.esa.int/esasky-tap/tap) provide archive discovery. In this test environment, the TAP availability and minimal schema requests returned HTTP 503. The ESA [EDDIE visualization service](https://sky.esa.int/esasky/hipsCutout/help.html) also returned HTTP 503 for a bounded 64-pixel image request. The separate [ESASky Legacy TAP](https://dc.g-vo.org/rr/q/lp/custom/esavo/esaskylegacy/tap) returned HTTP 500. These are observations from this environment, not evidence that an account is required or that ESASky is unavailable to everyone. No ESASky observation record or file was verified in those earlier checks.

`get_archive_access(source="esasky")` reports verification pending and links to the official portal. It also suggests explicitly separate archives for people looking for optical or near-infrared imagery:

- **MAST / Pan-STARRS1:** a public optical r-band science cutout. Example: `get_calibrated_sky_image(ra_deg=10.68470833, dec_deg=41.26875, band="ps1_r")` for Andromeda.
- **IRSA / 2MASS:** public near-infrared Atlas imagery. Use a `2mass_*` band with the pointing of interest.

These alternatives do not replace a named ESASky dataset, calibration, or wavelength band. The preflight does not fetch from a different archive automatically. This preflight is separate from the bounded CHEOPS verification below.

## Verified CHEOPS sample

The original failure described above remains scoped to the earlier checks.
On December 9, 2026, the official ESASky TAP returned CHEOPS observation
`1546059` (`HD_209458`). The associated public ESA archive FITS was 135,360
bytes, with SHA-256
`4c3b6f1c34fddbfc5b4aa7a68cf37424005d75500ad7e5f7e8b22880a4e4dbae`.
Its CHEOPS light-curve extension matched the observation ID and target
and contained 830 rows. The linked HST assets tested separately still
returned HTTP 503 in the test environment.

Run `get_esasky_cheops_sample()` to perform the exact metadata lookup
and validate that pinned FITS through the local MCP. It returns provenance,
identity, and validation results, not photometry or file bytes. No arbitrary
TAP query or archive fetch is provided. This does not verify general ESASky
searches, HST downloads, or coverage of other missions. Run the opt-in
`python tests/live_esasky_cheops.py` for a direct stdio verification.

Credit ESA ESASky and CHEOPS. Consult the official
[CHEOPS publication and acknowledgement guidelines](https://www.cosmos.esa.int/web/cheops-guest-observers-programme/publication-guidelines)
before scientific publication. The test does not infer a redistribution
license or bundle the data product.
