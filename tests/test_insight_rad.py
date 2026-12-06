import unittest
from unittest.mock import patch
from insight_rad import BASE, LID, get_insight_rad_record

STEM = "hp3_rad_raw_00004_20181130_085325"
PID = LID+STEM+"::3.1"
ROW = b" 123.456" + b"00004" + b"  -6 " + b"\r\n"
LABEL = f"""<Product_Observational xmlns="http://pds.nasa.gov/pds4/pds/v1">
<Identification_Area><logical_identifier>{LID+STEM}</logical_identifier><version_id>3.1</version_id></Identification_Area>
<File_Area_Observational><File><file_name>{STEM}.tab</file_name></File>
<Table_Character><offset>4</offset><records>2</records><record_delimiter>Carriage-Return Line-Feed</record_delimiter>
<Record_Character><record_length>{len(ROW)}</record_length>
<Field_Character><name>Spacecraft clock time</name><field_location>1</field_location><field_length>8</field_length>
<unit>sec</unit><data_type>ASCII_Real</data_type></Field_Character>
<Field_Character><name>Sol</name><field_location>9</field_location><field_length>5</field_length>
<unit>DN</unit><data_type>ASCII_Integer</data_type></Field_Character>
<Field_Character><name>Thermopile1A_TC</name><field_location>14</field_location><field_length>5</field_length>
<unit>DN</unit><data_type>ASCII_Integer</data_type></Field_Character>
</Record_Character></Table_Character></File_Area_Observational></Product_Observational>""".encode()
RECORD = {"source":"nasa_pds","product_id":PID,"assets":[
  {"role":"metadata","href":BASE+STEM+".xml"}, {"role":"data","href":BASE+STEM+".tab"}]}


class InsightTests(unittest.TestCase):
    @patch("insight_rad.lookup", return_value=RECORD)
    @patch("insight_rad.http_bytes", return_value=LABEL)
    @patch("insight_rad.public_byte_range", return_value=(ROW,4+len(ROW)*2))
    def test_bounded_range_and_raw_fields(self, byte_range, label, lookup):
        answer=get_insight_rad_record("fixture",1)
        self.assertEqual(answer["status"],"success")
        self.assertEqual(answer["results"][0],{"name":"Spacecraft clock time","value":123.456,"unit":"sec"})
        self.assertEqual(answer["results"][2],{"name":"Thermopile1A_TC","value":-6,"unit":"DN"})
        self.assertEqual(answer["product_id"],PID)
        byte_range.assert_called_once_with(BASE+STEM+".tab",4+len(ROW),len(ROW))

    @patch("insight_rad.lookup", return_value=RECORD)
    @patch("insight_rad.http_bytes", return_value=LABEL)
    @patch("insight_rad.public_byte_range")
    def test_version_mismatch_and_out_of_range_dont_read_data(self, byte_range, label, lookup):
        self.assertEqual(get_insight_rad_record("fixture",2)["status"],"empty")
        label.return_value=LABEL.replace(b"<version_id>3.1",b"<version_id>3.0")
        self.assertEqual(get_insight_rad_record("fixture",0)["status"],"unexpected_response")
        byte_range.assert_not_called()

    @patch("insight_rad.lookup", return_value={**RECORD,"assets":[{"role":"metadata","href":"https://external.invalid/label"}]})
    @patch("insight_rad.http_bytes")
    def test_unapproved_assets_never_fetch(self, network, lookup):
        self.assertEqual(get_insight_rad_record("fixture")["status"],"unsupported_product")
        network.assert_not_called()
