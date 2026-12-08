import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from astropy.io import fits
from astropy.wcs import WCS
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from science_worker import science, ScienceError
from analysis_tools import _asset, _product, _stamp, _read_token
from core import allowed

def fixture_raster():
    with MemoryFile() as f:
        with f.open(driver="GTiff",width=4,height=4,count=1,dtype="float32",
                   nodata=-9999,crs="EPSG:4326",transform=from_origin(10,20,0.1,0.1)) as raster:
            raster.write(np.arange(16,dtype="float32").reshape(4,4),1)
        return f.read()

class ScienceTests(unittest.TestCase):
    def test_units(self):
        x=science("convert_scientific_units",dict(values=[1,3],from_unit="km",to_unit="m",equivalency="none"))
        self.assertEqual(x["results"]["values"],[1000,3000])
    def test_crossmatch(self):
        y=science("crossmatch_catalogues",dict(ra_a=[1,2],dec_a=[0,0],ra_b=[2,2.0001],dec_b=[0,0],radius_arcsec=1))["results"]
        self.assertEqual([(r["a"],r["b"],r["ambiguous"]) for r in y["matches"]],[(1,0,True),(1,1,True)])
    def test_spectral_index_zero_denominator(self):
        p=dict(positive=[[.8,0]],negative=[[.2,0]],index="NDVI",mask=[[1,1]])
        result=science("calculate_spectral_index",p)["results"]
        self.assertEqual(result["valid_pixel_count"],1)
        self.assertAlmostEqual(result["values"][0][0],.6)
        self.assertIsNone(result["values"][0][1])
    def test_calibrated_spectrum_reads_units(self):
        wave=fits.Column(name="WAVELENGTH",format="D",unit="um",array=np.linspace(1,2,12))
        flux=fits.Column(name="FLUX",format="D",unit="Jy",array=np.array([1]*5+[3]+[1]*6))
        b=io.BytesIO();fits.HDUList([fits.PrimaryHDU(),fits.BinTableHDU.from_columns([wave,flux])]).writeto(b)
        s=science("analyze_spectrum",dict(raw=b.getvalue(),hdu=1,xlabel="Wavelength",ylabel="Flux"))
        self.assertEqual(s["results"]["x_unit"],"um")
        self.assertEqual(s["results"]["candidates"][0]["kind"],"emission")
        self.assertTrue(s["artifact"][0].startswith(b"\x89PNG"))
    def test_geotiff_and_aoi(self):
        data=fixture_raster()
        rendered=science("render_geotiff",dict(raw=data,band=1))["results"]
        self.assertEqual(rendered["crs"],"EPSG:4326")
        geometry={"type":"Polygon","coordinates":[[(10,20),(10.4,20),(10.4,19.6),(10,19.6),(10,20)]]}
        stats=science("calculate_zonal_statistics",dict(raw=data,band=1,geometry=geometry))["results"]
        self.assertEqual(stats["valid_pixel_count"],16)
        self.assertAlmostEqual(stats["mean"],7.5)
    @patch("cog_access.public_byte_range")
    def test_bounded_cog_window(self,get):
        from cog_access import read_window
        fixture=fixture_raster()
        get.side_effect=lambda url,start,size:(fixture[start:start+size],len(fixture))
        x,transform,crs,meta=read_window("https://example.invalid/file.tif",[10.1,19.7,10.3,19.9],128)
        self.assertEqual(x.shape,(2,2))
        self.assertEqual(meta["valid_pixel_count"],4)
        self.assertEqual(get.call_count,1)
        self.assertEqual(str(crs),"EPSG:4326")
    @patch("cog_access.public_byte_range")
    def test_cog_tile_failure_keeps_provider_error(self, get):
        import numpy as np
        from rasterio.io import MemoryFile
        from rasterio.transform import from_origin
        from cog_access import HTTPRangeCOG, read_window
        from core import UpstreamError

        with MemoryFile() as mem:
            with mem.open(driver="GTiff", height=512, width=512, count=1, dtype="uint16",
                          crs="EPSG:4326", transform=from_origin(10, 20, .001, .001),
                          tiled=True, blockxsize=128, blockysize=128) as ds:
                ds.write(np.ones((512, 512), dtype="uint16"), 1)
            pixels = mem.read()

        def fetch(url, start, size, **kwargs):
            if start:
                raise UpstreamError("range_unavailable", 503)
            return pixels[:size], len(pixels)

        get.side_effect = fetch
        with patch.object(HTTPRangeCOG, "CHUNK", 65536):
            with self.assertRaises(UpstreamError) as raised:
                read_window("https://example.invalid/fixture.tif", [10.4, 19.52, 10.42, 19.54], 64)
        self.assertEqual(raised.exception.status, "range_unavailable")
        self.assertEqual(raised.exception.http_status, 503)
        self.assertEqual(get.call_count, 3)

    def test_pass_and_gaps(self):
        with self.assertRaises(ScienceError):
            science("calculate_redshift_distance",dict(redshift=[-1],h0=67,omega_m=.3))
        self.assertFalse(allowed("https://127.0.0.1/"))
        self.assertFalse(allowed("https://mast.stsci.edu@127.0.0.1/"))
        self.assertFalse(_asset("https://mast.stsci.edu/api/v0/invoke"))
        self.assertFalse(_asset("https://gwosc.org/s/events/GW150914/x?secret=foo"))
    def test_manifest_and_bytes(self):
        with tempfile.TemporaryDirectory() as tmp,patch("analysis_tools.DATA_DIR",Path(tmp)):
            info=_stamp([],"test",{"input":"fixture"},{"versions":{},"artifact":(b"abc","text/plain","txt")})
            self.assertEqual(_read_token(info["analysis_id"],"artifact"),b"abc")
            self.assertEqual(json.loads(_read_token(info["analysis_id"],"json"))["operation"],"test")
            with self.assertRaises(ValueError):_read_token("../not-an-id","artifact")

    @patch("analysis_tools.execute")
    @patch("analysis_tools.lookup")
    def test_c1_crop_requires_known_acquisition_year_without_defaulting_to_today(self,lookup,execute):
        from analysis_tools import _spec
        lookup.return_value={"source":"earth_search","dataset_id":"sentinel-2-c1-l2a","product_id":"test",
                             "observed_at":"bad timestamp","assets":{"red":{
            "url":"https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/test.tif"}}}
        d=_spec("crop_public_cog", {"bounds":[0,0,.01,.01],"max_side":32},[("x","red")])
        self.assertEqual(d["status"],"analysis_not_completed")
        self.assertIn("verify its acquisition year and attribution",d["warnings"][0])
        execute.assert_not_called()

    @patch("cog_access.read_window")
    def test_crop_worker_preserves_attribution_in_geotiff_metadata_without_changing_values(self,read):
        from rasterio.crs import CRS
        a=np.array([[42,255],[np.nan,3]],dtype=float)
        read.return_value=(a,from_origin(10,20,.1,.1),CRS.from_epsg(4326),{})
        meta={"UNIVERSE_SOURCE_ATTRIBUTION":"Contains modified Copernicus Sentinel data 2024",
              "UNIVERSE_DATA_POLICY":"https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice"}
        result=science("crop_public_cog",{"upstream_asset":"fixture","bounds":[0,0,.1,.1],"max_side":32,
                                         "tiff_tags":meta})
        with MemoryFile(result["artifact"][0]) as mem,mem.open() as ds:
            np.testing.assert_array_equal(ds.read(1),a)
            self.assertEqual({k:ds.tags()[k] for k in meta},meta)

    @patch("science_worker.science",return_value={"results":{}})
    @patch("resource.setrlimit")
    def test_worker_never_retries_reply_after_parent_closes(self, cap, calculation):
        from unittest.mock import Mock
        from science_worker import _invoke
        connection=Mock()
        connection.send.side_effect=BrokenPipeError
        with patch.dict("os.environ"):
            _invoke(connection,"sample",{})
        connection.send.assert_called_once_with(("ok",{"results":{}}))
        connection.close.assert_called_once()


class ScienceWorkerMemoryTests(unittest.TestCase):
    @patch("science_worker.sys.platform","darwin")
    @patch("science_worker._darwin_rss_bytes",return_value=3_000_000_001)
    def test_macos_watchdog_stops_worker_over_budget(self, rss):
        from unittest.mock import Mock
        from science_worker import _await_worker
        process=Mock(pid=42)
        receiver=Mock()
        receiver.poll.return_value=False
        with self.assertRaisesRegex(ScienceError,"memory budget"):
            _await_worker(receiver,process,1)
        rss.assert_called_once_with(42)
        process.kill.assert_called_once_with()

    @patch("science_worker.sys.platform","darwin")
    @patch("resource.getrusage")
    @patch("resource.setrlimit")
    @patch("science_worker.science",return_value={"results":{}})
    def test_macos_worker_rejects_completed_over_budget_result(self, science, cap, usage):
        import resource
        from unittest.mock import Mock, call
        from science_worker import _invoke
        usage.return_value.ru_maxrss=3_000_000_001
        connection=Mock()
        with patch.dict("os.environ"):
            _invoke(connection,"test",{})
        self.assertEqual(cap.call_args_list,[call(resource.RLIMIT_CPU,(20,22)),call(resource.RLIMIT_CORE,(0,0))])
        connection.send.assert_called_once_with(("invalid","Analysis exceeded its memory budget."))
