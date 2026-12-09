# SIMBAD identified objects and coordinate provenance

Use `get_object_details(name="M31")` or
`search_astronomical_objects(name="M31")`. Compact Messier IDs and their
spaced equivalents resolve to the same fixed-width native identifiers.
Other names remain exact strings. These are objects outside the Solar
System; use the planetary data tools for a planet or moon.

Coordinates in the result are SIMBAD's ICRS values, with the original
coordinate reference bibcode when present. The database's object type
is a catalogue code, not an independent scientific classification.
Aliases are limited to 24 and can be incomplete. The service URL
records which endpoint supplied the returned rows. If Strasbourg's
query fails, Universe uses its official IDIA mirror and says so;
the mirror snapshot can lag the main service.

The opt-in `python tests/live_simbad_objects.py` check resolves the Crab
Nebula (M1) and Andromeda (M31) over local MCP stdio. It compares both
native object IDs, positions and coordinate bibliography with a
separate real query against the CDS CfA mirror. This verifies the
named, bounded reference data, not raw observations or provider-wide
availability.

The [SIMBAD service](https://simbad.idia.ac.za/simbad/) states that
SIMBAD uses the [Open Database Licence 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
Credit CDS Strasbourg and [Wenger et al. (2000)](https://doi.org/10.1051/aas:2000332);
cite the original measurement reference as well. Underlying papers and
observations have their own rights. This project does not bundle or
rehost the database.
