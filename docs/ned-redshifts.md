# NASA/IPAC NED: cited heliocentric redshift measurements

Use `get_ned_redshift_measurements(target="MESSIER 031", limit=60)` for
bounded original catalogue rows from NED's current
[RedshiftsOfObject API](https://ned.ipac.caltech.edu/Docs::API/#page=6).
The tool accepts other extragalactic targets, including synonyms that the
provider resolves. The TAP preferred-name and cone search remain separate.
A preferred-name TAP query need not match an object the new API resolves.

Each result reports the native signed, dimensionless heliocentric redshift
and its uncertainty, apparent `cz` and its uncertainty in km/s, the
technique and method codes, quality flag, bandpass, original reference
bibcode and the provider's fiducial flag. Blank values remain unknown.
The limit can omit the fiducial row; the result says when it is truncated.
Do not infer a cosmological distance from a local galaxy's heliocentric
redshift, or treat `cz` as a separately measured peculiar velocity.

The opt-in check `python tests/live_ned_redshifts.py` compares 5-row and
60-row MCP calls against an actual anonymous NED table. The M31 sample
contains the UZC fiducial value with negative redshift and a nonzero
uncertainty. The resulting apparent velocity and uncertainty agree at
published whole-km/s precision with the exact matching
[HEASARC Updated Zwicky Catalog entry](https://heasarc.gsfc.nasa.gov/W3Browse/galaxy-catalog/uzc.html)
at the M31 nucleus. This is native catalogue data, not a claim that a
spectrum was retrieved or the underlying measurement recomputed.

Credit the [NASA/IPAC Extragalactic Database](https://ned.ipac.caltech.edu/Documents/Overview/Acknowledgments),
funded by NASA and operated by Caltech, and cite the original measurement
reference. Its [service guidance](https://ned.ipac.caltech.edu/Documents/Guides/Interface/ObjectLookup)
describes acknowledgement and fair use of automated queries. NED's
table carries a Caltech copyright notice. The client uses small local
queries and does not bundle or rehost NED or UZC tables. Do not infer
redistribution rights or availability of all NED products.
