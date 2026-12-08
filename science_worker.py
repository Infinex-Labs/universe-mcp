"""Isolated, strictly enumerated science functions. No arbitrary code or I/O paths."""
import io
import multiprocessing as mp
import os
import subprocess
import sys
import time
from math import isfinite
from datetime import date, datetime, timezone

_MEMORY_BUDGET_BYTES=3_000_000_000
_DARWIN_RSS_POLL_SECONDS=.1

class ScienceError(ValueError): pass

def _array(x, ndim=1, limit=100_000, minimum=1):
    import numpy as np
    a=np.asarray(x,dtype=float)
    if a.ndim!=ndim or not minimum<=a.size<=limit or not np.isfinite(a).all():
        raise ScienceError("Incompatible, oversized or non-finite input array")
    return a

def _same(*arrays):
    if len({a.shape for a in arrays})!=1: raise ScienceError("Input shapes must match")

def _list(a):
    import numpy as np
    return np.where(np.isfinite(a),a,None).tolist()

def _plot(x,y,xlabel,ylabel,error=None,sky=False):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    f=Figure(figsize=(7,4),dpi=120);FigureCanvasAgg(f)
    ax=f.add_subplot(111,projection="aitoff" if sky else None)
    if sky: ax.scatter(x,y,s=4); ax.grid(True)
    elif error is None: ax.plot(x,y,linewidth=1)
    else: ax.errorbar(x,y,yerr=error,fmt=".",markersize=2,elinewidth=.5)
    ax.set(xlabel=xlabel,ylabel=ylabel)
    if not sky: ax.grid(alpha=.25)
    out=io.BytesIO();f.savefig(out,format="png",bbox_inches="tight")
    return out.getvalue()

def _image(a):
    import numpy as np
    from PIL import Image
    finite=np.isfinite(a)
    if not finite.any(): raise ScienceError("No valid image pixels")
    lo,hi=np.percentile(a[finite],[2,98]); span=hi-lo or 1
    gray=np.round(np.clip((np.where(finite,a,lo)-lo)/span,0,1)*255).astype("uint8")
    rgba=np.stack([gray,gray,gray,(finite*255).astype("uint8")],axis=-1)
    out=io.BytesIO();Image.fromarray(rgba).save(out,format="PNG");return out.getvalue()

def _raster(raw,band=1):
    import numpy as np
    import rasterio
    from rasterio.io import MemoryFile
    if len(raw)>8_000_000: raise ScienceError("Select a bounded cutout, not a whole archive file")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",GDAL_NUM_THREADS="1"):
        with MemoryFile(raw) as mem, mem.open(driver="GTiff",sharing=False) as ds:
            if ds.driver!="GTiff" or ds.width*ds.height>1_000_000 or not 1<=band<=ds.count:
                raise ScienceError("Unsupported raster or pixel limit; select a smaller GeoTIFF cutout")
            if not ds.crs: raise ScienceError("Missing or unsupported CRS")
            a=ds.read(band,masked=True).astype(float).filled(np.nan)
            return a,ds.transform,ds.crs,{"crs":str(ds.crs),"transform":list(ds.transform)[:6],
                  "width":ds.width,"height":ds.height,"nodata":None if ds.nodata is None else str(ds.nodata),
                  "bounds":list(ds.bounds),"band":band,"units":ds.units[band-1]}

def _tiff(a,transform,crs,metadata=None):
    import rasterio
    import numpy as np
    from rasterio.io import MemoryFile
    with MemoryFile() as mem:
        with mem.open(driver="GTiff",width=a.shape[1],height=a.shape[0],count=1,dtype="float32",
                      crs=crs,transform=transform,nodata=np.nan,compress="deflate") as out:
            out.write(a.astype("float32"),1)
            if metadata:
                out.update_tags(**metadata)
        return mem.read()

def _get_spectrum(raw,hdu,wavelength_range=None):
    import numpy as np
    from astropy.io import fits
    with fits.open(io.BytesIO(raw),memmap=False,lazy_load_hdus=True,ignore_missing_end=False) as hdus:
        if not 0<=hdu<min(32,len(hdus)): raise ScienceError("Unknown spectral HDU")
        h=hdus[hdu]
        if not isinstance(h,fits.BinTableHDU) or h.header.get("NAXIS2",0)>150000 or h.header.get("NAXIS1",0)>32000:
            raise ScienceError("Use a bounded calibrated binary-table spectrum")
        names={n.lower():n for n in h.columns.names}
        x=names.get("wavelength") or names.get("wave")
        y=names.get("flux") or names.get("flux_density")
        e=names.get("flux_error") or names.get("flux_err") or names.get("error")
        if not x or not y: raise ScienceError("Spectrum lacks recognizable wavelength and flux columns")
        if not h.columns[x].unit or not h.columns[y].unit: raise ScienceError("Spectrum omits the measured units")
        a=h.data
        x_values=np.asarray(a[x]).reshape(-1)
        y_values=np.asarray(a[y]).reshape(-1)
        mask=np.isfinite(x_values)&np.isfinite(y_values)
        if wavelength_range:
            mask &= (x_values>=wavelength_range[0])&(x_values<=wavelength_range[1])
        if "dq" in names:
            mask &= np.asarray(a[names["dq"]]).reshape(-1)==0
        errors=None
        if e:
            ev=np.asarray(a[e]).reshape(-1);mask &= np.isfinite(ev)&(ev>=0);errors=ev[mask].tolist()
        return x_values[mask].tolist(),y_values[mask].tolist(),errors,h.columns[x].unit,h.columns[y].unit

def science(op,p):
    import numpy as np
    import astropy
    import astropy.units as u
    from astropy.coordinates import SkyCoord
    from astropy.time import Time
    details={"numpy":np.__version__,"astropy":astropy.__version__}
    out={}
    artifact=None
    if op=="convert_scientific_units":
        source,target=u.Unit(p["from_unit"]),u.Unit(p["to_unit"])
        equivalency=u.spectral() if p["equivalency"]=="spectral" else []
        q=_array(p["values"])*source
        out={"values":_list(q.to_value(target,equivalencies=equivalency)),"unit":target.to_string()}
    elif op=="convert_coordinates":
        a,b=_array(p["longitude_deg"]),_array(p["latitude_deg"]);_same(a,b)
        if (np.abs(b)>90).any(): raise ScienceError("Latitude/declination must be within ±90°")
        c=SkyCoord(a*u.deg,b*u.deg,frame=p["from_frame"]).transform_to(p["to_frame"])
        out={"longitude_deg":c.spherical.lon.deg.tolist(),"latitude_deg":c.spherical.lat.deg.tolist(),"frame":p["to_frame"],
             "warnings":["Static direction transform; proper motion and non-inertial Earth frames are not inferred."]}
    elif op=="calculate_redshift_distance":
        from astropy.cosmology import FlatLambdaCDM
        z=_array(p["redshift"])
        if (z<0).any() or (z>20).any() or not 35<=p["h0"]<=110 or not 0.05<=p["omega_m"]<=.7: raise ScienceError("Outside supported cosmology bounds")
        c=FlatLambdaCDM(H0=p["h0"],Om0=p["omega_m"],Tcmb0=2.7255)
        out={"redshift":z.tolist(),"luminosity_distance_mpc":c.luminosity_distance(z).value.tolist(),
             "comoving_distance_mpc":c.comoving_distance(z).value.tolist(),"angular_diameter_distance_mpc":c.angular_diameter_distance(z).value.tolist(),
             "model":"FlatLambdaCDM","h0_km_s_mpc":p["h0"],"omega_m":p["omega_m"],"tcmb_k":2.7255}
    elif op=="crossmatch_catalogues":
        a,b,c,d=(_array(p[k],limit=10000) for k in ("ra_a","dec_a","ra_b","dec_b"));_same(a,b);_same(c,d)
        if not .001<=p["radius_arcsec"]<=3600: raise ScienceError("Invalid crossmatch radius")
        aa,bb=SkyCoord(a*u.deg,b*u.deg,frame="icrs"),SkyCoord(c*u.deg,d*u.deg,frame="icrs")
        # Bound worst-case pairs before allocation.
        if a.size*c.size>3_000_000: raise ScienceError("Narrow the crossmatch region or catalogues")
        pairs=aa.search_around_sky(bb,p["radius_arcsec"]*u.arcsec)
        ib,ia,sep,_=pairs;counts=np.bincount(ia,minlength=len(a))
        out={"matches":[{"a":int(x),"b":int(y),"arcsec":float(s),"ambiguous":bool(counts[x]>1)}
                        for x,y,s in list(zip(ia,ib,sep.arcsec))[:3000]],"truncated":len(ia)>3000,"frame":"ICRS"}
    elif op in ("plot_scientific_data","generate_light_curve","analyze_spectrum","detect_periodicity"):
        if op=="analyze_spectrum" and p.get("raw") is not None:
            p["x"],p["y"],p["error"],p["x_unit"],p["y_unit"]=_get_spectrum(p["raw"],p["hdu"],p.get("wavelength_range"))
        x,y=_array(p["x"],limit=20000,minimum=3),_array(p["y"],limit=20000,minimum=3);_same(x,y)
        error=_array(p["error"],limit=20000,minimum=3) if p.get("error") is not None else None
        if error is not None:
            _same(x,error)
            if (error<0).any(): raise ScienceError("Negative uncertainty")
        order=np.argsort(x)
        x,y=x[order],y[order]
        if error is not None:error=error[order]
        if op=="detect_periodicity":
            from astropy.timeseries import LombScargle
            if (np.diff(x)<=0).any() or not 0<p["min_period"]<p["max_period"]<=x[-1]-x[0]:
                raise ScienceError("Time values must be unique and period bounds must fit the baseline")
            freq=np.linspace(1/p["max_period"],1/p["min_period"],3000)
            power=LombScargle(x-x[0],y,error if error is None or (error>0).all() else None).power(freq)
            from scipy.signal import find_peaks
            peaks,_=find_peaks(power)
            ranking=sorted((int(i) for i in peaks if np.isfinite(power[i])),key=lambda i:power[i],reverse=True)
            out={"candidates":[{"period":float(1/freq[i]),"power":float(power[i])} for i in ranking[:5]],
                 "period_unit":p["x_unit"],"warnings":["Candidate periods only; sampling aliases and significance have not been established."]}
            artifact=(_plot(1/freq,power,"Period ("+p["x_unit"]+")","Lomb–Scargle power"),"image/png","png")
        else:
            out={"count":len(x),"x_unit":p["x_unit"],"y_unit":p["y_unit"],"x_range":[float(x[0]),float(x[-1])]}
            if op=="analyze_spectrum":
                from scipy.signal import find_peaks,medfilt
                window=min(101,max(3,(len(y)//12)*2+1))
                if window>len(y):window=len(y) if len(y)%2 else len(y)-1
                baseline=medfilt(y,window)
                residual=y-baseline
                dev=1.4826*np.median(np.abs(residual-np.median(residual)))
                scale=max(float(dev),float(np.max(np.abs(y)))*1e-9,1e-15)
                candidates=[]
                for sign,name in ((1,"emission"),(-1,"absorption")):
                    peaks,props=find_peaks(sign*residual,prominence=3*scale)
                    for n,i in enumerate(peaks):
                        candidates.append({"x":float(x[i]),"flux":float(y[i]),"kind":name,
                          "prominence":float(props["prominences"][n]),"flux_uncertainty":float(error[i]) if error is not None else None})
                out.update(candidates=sorted(candidates,key=lambda q:q["prominence"],reverse=True)[:20],
                           continuum="median-filter estimate",spectrum_kind=p.get("spectrum_kind","selected spectrum"),warnings=["Candidate features, not identifications. Wavelength resolution and calibration are not inferred."])
            if op=="generate_light_curve":out["time_scale"]=p["time_scale"]
            artifact=(_plot(x,y,p["xlabel"]+" ("+p["x_unit"]+")",p["ylabel"]+" ("+p["y_unit"]+")",error),"image/png","png")
    elif op=="generate_sky_map":
        ra,dec=_array(p["ra_deg"],limit=12000),_array(p["dec_deg"],limit=12000);_same(ra,dec)
        if (np.abs(dec)>90).any():raise ScienceError("Invalid declination")
        artifact=(_plot(np.radians(-((ra+180)%360-180)),np.radians(dec),"ICRS right ascension","ICRS declination",sky=True),"image/png","png")
        out={"count":len(ra),"projection":"Aitoff, astronomical RA orientation","frame":"ICRS"}
    elif op=="calculate_spectral_index":
        a,b=_array(p["positive"],2),_array(p["negative"],2);_same(a,b)
        if p.get("mask") is not None:
            mask=_array(p["mask"],2);_same(a,mask)
        else: mask=np.ones(a.shape,dtype=bool)
        denom=a+b
        values=np.divide(a-b,denom,out=np.full_like(a,np.nan),where=(np.abs(denom)>1e-12)&(mask!=0))
        out={"index":p["index"],"shape":list(a.shape),"valid_pixel_count":int(np.isfinite(values).sum()),
             "values":_list(values) if values.size<=20000 else None,
             "warnings":["Inputs must be co-registered, comparably calibrated bands. Use a supplied cloud/quality mask."]}
        if np.isfinite(values).any():artifact=(_image(values),"image/png","png")
    elif op=="crop_public_cog":
        from cog_access import read_window
        from core import UpstreamError
        try:
            a,t,crs,out=read_window(p["upstream_asset"],p["bounds"],p["max_side"])
        except UpstreamError as e:raise ScienceError(e.status) from None
        out["warnings"]=["Bounded band cutout. Nodata is retained; cloud masking and calibration compatibility are separate."]
        artifact=(_tiff(a,t,crs,p.get("tiff_tags")),"image/tiff","tif")
    elif op=="render_fits":
        from astropy.io import fits
        from astropy.wcs import WCS
        with fits.open(io.BytesIO(p["raw"]),memmap=False,lazy_load_hdus=True) as hdus:
            if not 0<=p["hdu"]<min(32,len(hdus)):raise ScienceError("Unknown image HDU")
            h=hdus[p["hdu"]];header=h.header
            if not isinstance(h,(fits.PrimaryHDU,fits.ImageHDU)) or header.get("NAXIS") not in (2,3):
                raise ScienceError("Use an uncompressed 2D image or selected plane of a small cube")
            nx,ny,nz=(header.get(f"NAXIS{i}",1) for i in range(1,4))
            if not 1<=nx*ny*nz<=2_000_000 or not 0<=p["plane"]<nz:
                raise ScienceError("FITS pixel limit or plane selection invalid")
            a=np.asarray(h.data if header["NAXIS"]==2 else h.data[p["plane"]],dtype=float)
            wcs=WCS(header).celestial
            out={"shape":list(a.shape),"unit":header.get("BUNIT"),"wcs":dict(wcs.to_header()),"stretch":"2–98 percentile"}
        artifact=(_image(a),"image/png","png")
    elif op in ("render_geotiff","calculate_zonal_statistics","reproject_and_crop","build_image_mosaic","compare_images"):
        a,ta,ca,meta=_raster(p["raw"],p["band"]);out=dict(meta)
        if op=="render_geotiff":artifact=(_image(a),"image/png","png")
        elif op=="calculate_zonal_statistics":
            from rasterio.features import geometry_mask
            mask=geometry_mask([p["geometry"]],transform=ta,out_shape=a.shape,invert=True)
            count=int(mask.sum());valid=a[mask&np.isfinite(a)]
            out.update(aoi_pixels=count,valid_pixel_count=len(valid),valid_fraction=len(valid)/count if count else None,
                       mean=float(valid.mean()) if len(valid) else None,
                       minimum=float(valid.min()) if len(valid) else None,maximum=float(valid.max()) if len(valid) else None)
        elif op in ("compare_images","build_image_mosaic"):
            b,tb,cb,other=_raster(p["raw_b"],p["band"])
            if a.shape!=b.shape or ta!=tb or ca!=cb or meta["units"]!=other["units"]:
                raise ScienceError("Grid or units differ. Reproject first and verify radiometry before comparison.")
            if op=="compare_images":
                x=a-b; valid=x[np.isfinite(x)]
                out.update(mean_difference=float(valid.mean()) if len(valid) else None,valid_pixel_count=len(valid),
                           operation="first minus second",warnings=["Values compared numerically, not a causal change explanation."])
            else:
                x=np.where(np.isfinite(a),a,b);out.update(overlap_policy="first valid input",valid_pixel_count=int(np.isfinite(x).sum()))
            artifact=(_tiff(x,ta,ca),"image/tiff","tif")
        else:
            from rasterio.transform import from_bounds
            from rasterio.warp import reproject,Resampling
            from rasterio.crs import CRS
            w,s,e,n=p["bounds"]
            if not all(map(isfinite,(w,s,e,n))) or w>=e or s>=n or not 16<=p["width"]*p["height"]<=1_000_000:
                raise ScienceError("Invalid target bounds or pixel count")
            cb=CRS.from_epsg(p["dst_epsg"]);tb=from_bounds(w,s,e,n,p["width"],p["height"])
            x=np.full((p["height"],p["width"]),np.nan)
            reproject(a,x,src_transform=ta,src_crs=ca,dst_transform=tb,dst_crs=cb,src_nodata=np.nan,dst_nodata=np.nan,
                      resampling={"nearest":Resampling.nearest,"bilinear":Resampling.bilinear}[p["resampling"]],num_threads=1)
            out.update(crs=str(cb),bounds=p["bounds"],transform=list(tb)[:6],width=p["width"],height=p["height"],resampling=p["resampling"])
            artifact=(_tiff(x,tb,cb),"image/tiff","tif")
    elif op=="analyze_gravitational_wave":
        from scipy.signal import butter,sosfiltfilt
        native_quality = None
        if p.get("raw") is not None:
            import h5py
            if not p["raw"].startswith(b"\x89HDF\r\n\x1a\n"):raise ScienceError("Unexpected strain file")
            with h5py.File(io.BytesIO(p["raw"]),"r") as f:
                def checked(name):
                    if not isinstance(f.get(name,getlink=True),h5py.HardLink):
                        raise ScienceError("Unexpected or external HDF5 input")
                    ds=f[name]
                    if isinstance(ds,h5py.Dataset) and (ds.is_virtual or ds.external):
                        raise ScienceError("External HDF5 storage is not allowed")
                    return ds
                for name in ("strain","meta","quality","quality/simple","quality/injections"):
                    if not isinstance(checked(name),h5py.Group):
                        raise ScienceError("Invalid release groups")
                ds=checked("strain/Strain")
                gps=int(checked("meta/GPSstart")[()])
                duration=int(checked("meta/Duration")[()])
                native_detector=checked("meta/Detector")[()].decode("ascii")
                if (gps!=1126259446 or duration!=32 or native_detector!=p["detector"] or
                        ds.shape!=(32*4096,) or ds.attrs["Xstart"]!=gps or ds.attrs["Xspacing"]!=1/4096):
                    raise ScienceError("Strain detector or sample grid differs from the pinned GW150914 release")
                fs=4096
                start=int(round((p["event_gps"]-p["seconds"]/2-gps)*fs))
                stop=start+int(p["seconds"]*fs)
                if not 0<=start<stop<=len(ds):raise ScienceError("Source file does not cover requested segment")
                p["strain"]=np.asarray(ds[start:stop])
                p["gps_start"]=gps+start/fs
                p["sample_hz"]=fs
                first,last = start//fs,(stop-1)//fs+1
                def quality(path,stem,labels):
                    mask, names=checked(f"{path}/{stem}mask"),checked(f"{path}/{stem}Shortnames")
                    if (mask.shape!=(duration,) or names.shape!=(len(labels),) or mask.dtype.kind not in "ui" or
                            tuple(name.decode("ascii") for name in names[:])!=labels or
                            mask.attrs["Bits"]!=len(labels) or mask.attrs["Xstart"]!=gps or mask.attrs["Xspacing"]!=1):
                        raise ScienceError("Unexpected native GWOSC quality mask schema or timing")
                    values=[int(v) for v in mask[first:last]]
                    if any(v<0 or v>=1<<len(labels) for v in values):
                        raise ScienceError("Unexpected native GWOSC quality bits")
                    return {"bit_labels_lsb_first":list(labels),"native_masks":values}
                native_quality={"start_gps":gps+first,"interval_seconds":1,
                    "data_quality":quality("quality/simple","DQ",("DATA","CBC_CAT1","CBC_CAT2","CBC_CAT3","BURST_CAT1","BURST_CAT2","BURST_CAT3")),
                    "injection_flags":quality("quality/injections","Inj",("NO_CBC_HW_INJ","NO_BURST_HW_INJ","NO_DETCHAR_HW_INJ","NO_CW_HW_INJ","NO_STOCH_HW_INJ"))}
                if any(not m&1 for m in native_quality["data_quality"]["native_masks"]):
                    raise ScienceError("The selected interval includes seconds not marked DATA by GWOSC")
        data=_array(p["strain"],limit=100000,minimum=100);fs=p["sample_hz"]
        if not 16<=fs<=4096 or not 0<p["low_hz"]<p["high_hz"]<fs/2:raise ScienceError("Invalid sampling frequency or pass band")
        refined=sosfiltfilt(butter(4,[p["low_hz"],p["high_hz"]],btype="bandpass",fs=fs,output="sos"),data)
        axis=np.arange(len(data))/fs
        out={"sample_hz":fs,"sample_count":len(data),"gps_start":p["gps_start"],"detector":p["detector"],
             "filter":{"shape":"4th-order Butterworth SOS, forward/backward","pass_hz":[p["low_hz"],p["high_hz"]]},
             "warnings":["Filtered detector strain, not a matched template or detection claim. Filter edges may be affected."]}
        if native_quality:
            out["native_quality"]=native_quality
            out["warnings"].append("Quality and injection masks are original one-second flags. They are not a detection or ranking of data quality, and the filter does not use individual veto categories.")
        artifact=(_plot(axis,refined,"Seconds from segment start","Strain"),"image/png","png")
    elif op in ("calculate_orbit","predict_passes"):
        from sgp4.api import Satrec
        from astropy.coordinates import TEME,ITRS,CartesianRepresentation,EarthLocation,AltAz
        from astropy.utils import iers
        iers.conf.auto_download=False
        l1,l2=p["tle"]
        if len(l1)!=69 or len(l2)!=69 or not l1.startswith("1 ") or not l2.startswith("2 ") or l1[2:7]!=l2[2:7]:
            raise ScienceError("Malformed two-line elements")
        if any(sum(int(x) if x.isdigit() else int(x=="-") for x in ln[:-1])%10!=int(ln[-1]) for ln in (l1,l2)):
            raise ScienceError("TLE checksum mismatch")
        sat=Satrec.twoline2rv(l1,l2)
        ts=Time(p["times"],scale="utc")
        epoch=Time(sat.jdsatepoch,sat.jdsatepochF,format="jd",scale="utc")
        if np.max(np.abs((ts-epoch).to_value("day")))>14:raise ScienceError("TLE too far from requested epoch")
        errors,positions,velocities=sat.sgp4_array(np.asarray(ts.jd1),np.asarray(ts.jd2))
        if (errors!=0).any():raise ScienceError("SGP4 returned an invalid propagation")
        out={"model":"SGP4","state":"predicted","times_utc":ts.isot.tolist(),"tle_epoch_utc":epoch.isot,
             "warnings":["Predictions, not live measurements. Frame and TLE age limit accuracy."]}
        if op=="calculate_orbit":
            out.update(frame="TEME",positions_km=positions.tolist(),velocities_km_s=velocities.tolist())
        else:
            teme=TEME(CartesianRepresentation(positions.T*u.km),obstime=ts)
            loc=EarthLocation.from_geodetic(p["lon"]*u.deg,p["lat"]*u.deg,p["height_m"]*u.m)
            ecef=teme.transform_to(ITRS(obstime=ts))
            topocentric=ITRS(ecef.cartesian.without_differentials()-loc.get_itrs(ts).cartesian,obstime=ts,location=loc)
            altaz=topocentric.transform_to(AltAz(obstime=ts,location=loc,pressure=0*u.hPa))
            elevations=altaz.alt.deg
            # Samples and approximate intervals, not exact pass boundaries.
            out.update(elevation_deg=elevations.tolist(),azimuth_deg=altaz.az.deg.tolist(),
                samples_above_threshold=[bool(e>=p["min_elevation"]) for e in elevations],threshold_deg=p["min_elevation"])
    elif op=="convert_time_scale":
        t=Time(p["values"],format="isot",scale=p["from_scale"])
        out={"values":getattr(t,p["to_scale"]).isot.tolist(),"format":"ISO","scale":p["to_scale"]}
    else: raise ScienceError("Unknown analysis")
    return {"results":out,"versions":details,"artifact":artifact}

def _invoke(pipe,op,params):
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU,(20,22))
        resource.setrlimit(resource.RLIMIT_CORE,(0,0))
        # Darwin rejects RLIMIT_AS. Keep CPU and core limits and use a resident-memory
        # watchdog there; Linux retains its kernel-enforced virtual-memory limit.
        if sys.platform!="darwin":
            resource.setrlimit(resource.RLIMIT_AS,(_MEMORY_BUDGET_BYTES,_MEMORY_BUDGET_BYTES))
        os.environ["OPENBLAS_NUM_THREADS"]="1"
        os.environ["OMP_NUM_THREADS"]="1"
        os.environ["MKL_NUM_THREADS"]="1"
        value=science(op,params)
        if sys.platform=="darwin" and resource.getrusage(resource.RUSAGE_SELF).ru_maxrss>_MEMORY_BUDGET_BYTES:
            raise ScienceError("Analysis exceeded its memory budget.")
        message=("ok",value)
    except ScienceError as e: message=("invalid",str(e))
    except MemoryError: message=("invalid","Analysis exceeded its memory budget.")
    except ImportError: message=("unavailable","Install the declared science dependencies in the worker environment.")
    except Exception:
        message=("invalid","Analysis input, units, data format or scientific prerequisites were invalid.")
    try:
        pipe.send(message)
    except BrokenPipeError:
        # The parent has already timed out or cancelled; never send a second reply.
        pass
    finally:
        pipe.close()

def _darwin_rss_bytes(pid):
    # macOS ps reports RSS in KiB. The absolute path avoids caller PATH overrides.
    row=subprocess.run(["/bin/ps","-o","rss=","-p",str(pid)],
                       capture_output=True,text=True,timeout=.5)
    if row.returncode==1 and not row.stdout.strip() and not row.stderr.strip():
        return None  # The process can exit between poll and ps.
    try:
        row.check_returncode()
        return int(row.stdout.strip())*1024
    except (ValueError,subprocess.SubprocessError) as exc:
        raise ScienceError("Could not check analysis worker memory use.") from exc

def _await_worker(receiver,proc,timeout):
    if sys.platform!="darwin":
        return receiver.poll(timeout)
    deadline=time.monotonic()+timeout
    while (remaining:=deadline-time.monotonic())>0:
        if receiver.poll(min(remaining,_DARWIN_RSS_POLL_SECONDS)):
            return True  # Worker also checks its peak RSS before sending.
        if time.monotonic()>=deadline:
            return False
        try:
            rss=_darwin_rss_bytes(proc.pid)
        except (OSError,subprocess.TimeoutExpired) as exc:
            raise ScienceError("Could not check analysis worker memory use.") from exc
        if rss is None and proc.is_alive():
            raise ScienceError("Could not check analysis worker memory use.")
        if rss is not None and rss>_MEMORY_BUDGET_BYTES:
            proc.kill()
            raise ScienceError("Analysis exceeded its memory budget.")
    return False

def execute(op,params,timeout=25):
    ctx=mp.get_context("spawn")
    receiver,sender=ctx.Pipe(False)
    proc=ctx.Process(target=_invoke,args=(sender,op,params),daemon=True)
    proc.start();sender.close()
    try:
        if not _await_worker(receiver,proc,timeout): raise ScienceError("Analysis timed out; use a smaller subset")
        try: status,value=receiver.recv()
        except EOFError:raise ScienceError("Worker stopped before returning a result") from None
        if status!="ok":raise ScienceError(value)
        return value
    finally:
        receiver.close();proc.join(1)
        if proc.is_alive():proc.kill();proc.join(1)
