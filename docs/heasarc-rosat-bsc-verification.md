# HEASARC ROSAT bright-source catalogue

Use `get_rosat_bright_source(source_id="1RXS J004241.8+411535", verify_native=True)` to verify this named 1RXS row. Without `verify_native`, the tool reads only the anonymous HEASARC TAP catalogue. Verification also reads the bounded original HEASARC compressed TDAT export and requires the same 1RXS designation and SASS source number, columns, coordinates, count rate, uncertainty and exposure. No archive file is stored or served by this tool.

The live local MCP check matched SASS source `0031`, catalogue J2000 RA 10.67417°, Dec +41.25972°, 0.9602 ± 0.04497 counts/s and 496 s exposure. The [official archive TDAT](https://heasarc.gsfc.nasa.gov/FTP/heasarc/dbase/tdat_files/heasarc_rassbsc.tdat.gz) matched a separate full HTTPS read, SHA-256 `4e13ede1d84668b64fd254818a08ed782d28ecb0bf38c1945cbc291bd28b8300`. Re-run using `python tests/live_rosat_bsc.py`.

This is a historical catalogue measurement, not energy flux, an event list, or a spectrum. Cite Voges et al. (1999), the [RASS Bright Source Catalog](https://heasarc.gsfc.nasa.gov/W3Browse/rosat/rassbsc.html), and [acknowledge NASA/GSFC HEASARC](https://heasarc.gsfc.nasa.gov/docs/heasarc/acknow.html). This check makes no claim about other HEASARC collections or redistribution rights; it does not check the underlying event files.
