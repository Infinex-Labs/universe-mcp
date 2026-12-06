import csv
from datetime import datetime,timedelta,timezone
import io
import unittest
from unittest.mock import patch

import auger_catalogue as a


def fixtures():
    sd, fd = io.StringIO(), io.StringIO()
    surface, hybrid = csv.writer(sd),csv.writer(fd)
    surface.writerow(a.SD); hybrid.writerow(a.FD)
    for i in range(109):
        t=datetime(2010,1,1,tzinfo=timezone.utc)+timedelta(days=i)
        eid="PAO"+t.strftime("%y%m%d")
        ts=int(t.timestamp())
        surface.writerow([eid,ts,60+i,7,55,110,200,-10,"","",23])
        if i<10:
            for site in (1,2) if i<6 else (1,):
                hybrid.writerow([eid,ts,site,70,7,750,10,55,.2,120,.3])
    return sd.getvalue().encode(),fd.getvalue().encode()


class TestAuger(unittest.TestCase):
    def test_hybrid_joins_without_double_counting(self):
        sd,fd=fixtures()
        rows=a._tables(sd,fd)
        self.assertEqual(len(rows),109)
        self.assertEqual(len([r for r in rows.values() if r["fluorescence_reconstructions"]]),10)
        self.assertEqual(len(rows["PAO100101"]["fluorescence_reconstructions"]),2)
        self.assertIsNone(rows["PAO100101"]["risetime_ns"])
        self.assertIsNone(a._tables(sd,None)["PAO100101"]["fluorescence_reconstructions"])

    def test_refuses_bad_tables(self):
        sd,fd=fixtures()
        for args in [(sd[:-30],fd), (sd.replace(b',utctime,',b',utc_missing,'),fd),
                     (sd,fd.replace(b",2,70,7,750",b",1,70,7,750",1)),
                     (sd,fd.replace(b"PAO100101",b"PAO100199",1))]:
            with self.subTest(),self.assertRaises(ValueError):
                a._tables(*args)

    def test_surface_only_and_version_cursor(self):
        sd,fd=fixtures()
        with patch.object(a,"http_bytes",return_value=sd) as call,patch.object(a,"remember",return_value="fake"):
            first=a.get_auger_phase1_showers(include_hybrid=False,limit=1)
            self.assertEqual(call.call_count,1)
            second=a.get_auger_phase1_showers(include_hybrid=False,limit=1,after_event_id=first["next_after_event_id"],
                                            catalogue_sha256=first["catalogue_sha256"])
            self.assertNotEqual(first["results"][0]["event_id"],second["results"][0]["event_id"])
            self.assertEqual(a.get_auger_phase1_showers(include_hybrid=False,catalogue_sha256="0"*64)["status"],"catalogue_changed")

    def test_filter_surface_only_and_provenance(self):
        sd,fd=fixtures()
        with patch.object(a,"http_bytes",side_effect=[sd,fd]),patch.object(a,"remember",return_value="fake"):
            r=a.get_auger_phase1_showers(min_surface_energy_eev=168)
        self.assertEqual(r["matched_events"],1)
        self.assertEqual(r["results"][0]["surface_reconstruction"]["energy_eev"],168)
        self.assertEqual(r["results"][0]["license"],"CC-BY-SA-4.0")
        with patch.object(a,"http_bytes") as call:
            self.assertEqual(a.get_auger_phase1_showers(after_event_id="PAO100101")["status"],"catalogue_version_required")
            self.assertEqual(a.get_auger_phase1_showers(min_surface_energy_eev=float("nan"))["status"],"invalid_request")
            call.assert_not_called()
