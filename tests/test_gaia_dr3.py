from unittest import TestCase
from unittest.mock import patch

import archive_tools
import gaia_dr3 as g
import research_tools as r
from request_scope import verified_partition

ID="137338902210136064"
USE="noncommercial_research"
CSV=(','.join(g.ESA_COLS)+'\n'+ID+',45.039784989,35.288982588,2016,-0.952696,0.10207631,17.505278,\n').encode()

def votable(table=g.VIZIER_TABLE):
    fields=''.join(f'<FIELD name="{k}"/>' for k in g.CDS_COLS)
    cells=''.join(f'<TD>{v}</TD>' for v in (ID,'45.039784989','+35.288982588','-0.9527','0.1021','17.505278','0.965'))
    return f'<VOTABLE><RESOURCE><TABLE name="{table}">{fields}<DATA><TABLEDATA><TR>{cells}</TR></TABLEDATA></DATA></TABLE></RESOURCE></VOTABLE>'.encode()


class GaiaTests(TestCase):
    @patch("archive_tools.http_bytes")
    @patch("research_tools.http_bytes")
    def test_explicit_local_use_and_staging_link_only(self,esa,cds):
        self.assertEqual(r.get_gaia_dr3_source(ID)["status"],"rights_restricted")
        self.assertEqual(archive_tools.search_vizier(45.,35.)["status"],"rights_restricted")
        self.assertEqual(r.query_scientific_catalogue("gaia_dr3",45.,35.)["status"],"rights_restricted")
        with verified_partition("a"*64):
            for reply in (r.get_gaia_dr3_source(ID,USE),archive_tools.search_vizier(45.,35.,gaia_use=USE),
                          r.query_scientific_catalogue("gaia_dr3",45.,35.,gaia_use=USE)):
                self.assertEqual(reply["status"],"rights_restricted")
                self.assertEqual(reply["results"],[])
                self.assertEqual(reply["rights_reference"],g.TERMS)
        esa.assert_not_called()
        cds.assert_not_called()

    @patch("research_tools.remember",return_value="gaia:"+"a"*24)
    @patch("research_tools.http_bytes")
    def test_exact_bounded_source_and_science(self,net,remember):
        net.return_value=CSV
        result=r.get_gaia_dr3_source(ID,USE)
        self.assertEqual(result["status"],"success")
        row,=result["results"]
        self.assertEqual(row["source_id"],ID)
        self.assertIsNone(row["ruwe"])
        self.assertEqual(row["parallax_mas"],-0.952696)
        self.assertEqual(row["epoch_time_scale"],"TCB")
        self.assertEqual(row["rights_reference"],g.TERMS)
        self.assertTrue(net.call_args.kwargs["params"]["QUERY"].endswith("WHERE source_id="+ID))
        self.assertEqual(net.call_args.args,(g.TAP,))
        self.assertEqual(net.call_args.kwargs["cap"],48000)
        self.assertEqual(r.get_gaia_dr3_source("123",USE)["status"],"unexpected_response")
        for unsafe in ("1 OR 1=1","0","9223372036854775808","001"):
            with self.assertRaises(ValueError):r.get_gaia_dr3_source(unsafe,USE)
        self.assertEqual(net.call_count,2)

    @patch("archive_tools.remember",return_value="vizier:"+"a"*24)
    @patch("archive_tools.http_bytes")
    def test_vizier_mirror_checks_native_scope_and_cone(self,net,remember):
        net.return_value=votable()
        result=archive_tools.search_vizier(45.0398,35.28898,10,1,USE)
        row,=result["results"]
        self.assertEqual(row["catalogue_mirror"],"VizieR CfA")
        self.assertEqual(row["source_id"],ID)
        self.assertEqual(row["epoch_julian_year"],2016.)
        self.assertEqual(row["ruwe"],.965)
        self.assertEqual(net.call_args.kwargs["params"]["-out"],",".join(g.CDS_COLS))
        self.assertEqual(archive_tools.search_vizier(180.,35.28898,10,1,USE)["status"],"unexpected_response")
        net.return_value=votable("I/345/gaia2")
        self.assertEqual(archive_tools.search_vizier(45.0398,35.28898,10,1,USE)["status"],"unexpected_response")

    def test_bad_calibration_duplicate_invalid_position_and_curated_csv(self):
        for bad in (CSV+CSV.splitlines(keepends=True)[1],CSV.replace(b'2016',b'2025'),
                    CSV.replace(b'-0.952696',b'NaN'),CSV.replace(b'45.039784989',b'360'),
                    CSV.replace(b'17.505278,',b'17.505278,, extra'),b'id,x,y\n1,0,0\n'):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                g.parse_esa(bad,2)
        self.assertEqual(g.parse_esa((','.join(g.ESA_COLS)+'\n').encode(),1),[])
        self.assertEqual(g.parse_vizier(b'<VOTABLE><RESOURCE><INFO name="Warning" value="No object found"/></RESOURCE></VOTABLE>',1,1,1,.005),[])

    @patch("research_tools.lookup")
    def test_original_handles_without_checked_rights_and_hosted_handles_do_not_return_rows(self,lookup):
        lookup.return_value={"source":"gaia","native":{"source_id":ID}}
        self.assertEqual(r.get_data_product("pre-upgrade")["status"],"rights_restricted")
        lookup.return_value={**lookup.return_value,"rights_reference":g.TERMS}
        self.assertEqual(r.get_data_product("checked-local")["status"],"success")
        with verified_partition("a"*64):
            self.assertEqual(r.get_data_product("checked-local")["status"],"rights_restricted")
