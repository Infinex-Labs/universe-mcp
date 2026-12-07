"""Attribution for bounded CDS SIMBAD results, not underlying works."""
import re
from urllib.parse import quote

SIMBAD_LICENCE = "https://opendatacommons.org/licenses/odbl/1-0/"
SIMBAD_TERMS = "https://simbad.idia.ac.za/simbad/"
SIMBAD_GUIDANCE = (
    "The class code is the SIMBAD database label, not an independent classification.",
    "Cite CDS SIMBAD and the original references; individual source works have separate rights.",
)


def provenance(bibcode=None):
    data = {
        "credit": "SIMBAD astronomical database, CDS Strasbourg; Wenger et al. (2000)",
        "database_citation": "https://doi.org/10.1051/aas:2000332",
        "database_licence": "ODbL-1.0",
        "database_licence_url": SIMBAD_LICENCE,
        "service_terms_url": SIMBAD_TERMS,
    }
    if isinstance(bibcode, str) and re.fullmatch(r"[0-9]{4}[A-Za-z0-9.&]{15}", bibcode):
        data["coordinate_reference"] = {
            "bibcode": bibcode,
            "source_url": "https://ui.adsabs.harvard.edu/abs/" + quote(bibcode, safe=".") + "/abstract",
        }
    return data
