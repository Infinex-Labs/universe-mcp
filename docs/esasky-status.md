# ESASky access and separate alternatives

The [official ESASky portal](https://sky.esa.int/) and [TAP interface](https://sky.esa.int/esasky-tap/tap) provide archive discovery. In this test environment, the TAP availability and minimal schema requests returned HTTP 503. The ESA [EDDIE visualization service](https://sky.esa.int/esasky/hipsCutout/help.html) also returned HTTP 503 for a bounded 64-pixel image request. The separate [ESASky Legacy TAP](https://dc.g-vo.org/rr/q/lp/custom/esavo/esaskylegacy/tap) returned HTTP 500. These are observations from this environment, not evidence that an account is required or that ESASky is unavailable to everyone. No ESASky observation record or file was verified.

`get_archive_access(source="esasky")` reports verification pending and links to the official portal. It also suggests explicitly separate archives for people looking for optical or near-infrared imagery:

- **MAST / Pan-STARRS1:** a public optical r-band science cutout. Example: `get_calibrated_sky_image(ra_deg=10.68470833, dec_deg=41.26875, band="ps1_r")` for Andromeda.
- **IRSA / 2MASS:** public near-infrared Atlas imagery. Use a `2mass_*` band with the pointing of interest.

These alternatives do not replace a named ESASky dataset, calibration, or wavelength band. The preflight does not fetch from a different archive automatically. The release checker still reports ESASky as pending.
