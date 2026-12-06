"""A bounded read-only seekable COG reader. GDAL never receives an HTTP URL."""
import io
from math import floor,ceil
from collections import OrderedDict
from contextlib import contextmanager
from core import public_byte_range, UpstreamError
from science_worker import ScienceError

class HTTPRangeCOG(io.RawIOBase):
    CHUNK=262144
    def __init__(self,url,byte_budget=6_291_456):
        super().__init__()
        self.url=url
        self.pos=0
        self.total=None
        self.bytes_fetched=0
        self.budget=byte_budget
        self.cache=OrderedDict()
        self.read_error=None
        self._chunk(0)
    def readable(self):return True
    def seekable(self):return True
    def writable(self):return False
    def tell(self):return self.pos
    def seek(self,offset,whence=io.SEEK_SET):
        target=offset+(0 if whence==io.SEEK_SET else self.pos if whence==io.SEEK_CUR else self.total if whence==io.SEEK_END else -2_100_000_000)
        if not 0<=target<=self.total+524288:raise OSError("Invalid COG seek")
        self.pos=target
        return target
    def _chunk(self,start):
        if start in self.cache:
            self.cache.move_to_end(start)
            return self.cache[start]
        length=self.CHUNK if self.total is None else min(self.CHUNK,self.total-start)
        if length<=0:return b""
        if self.bytes_fetched+length>self.budget:
            raise ScienceError("COG byte budget exceeded; request a smaller area")
        try:
            data,total=public_byte_range(self.url,start,length)
        except UpstreamError as err:
            if err.status!="range_unavailable" or err.http_status not in (None,500,502,503,504):
                self.read_error=err
                raise
            try:
                data,total=public_byte_range(self.url,start,length,timeout=4)
            except UpstreamError as second:
                self.read_error=second
                raise
        if self.total is None:self.total=total
        if self.total!=total:raise ScienceError("COG changed during read")
        if len(data)!=length and start+len(data)!=total:raise ScienceError("Unexpected COG range")
        self.bytes_fetched+=len(data)
        self.cache[start]=data
        if len(self.cache)>16:self.cache.popitem(last=False)
        return data
    def read(self,size=-1):
        if size<0:
            size=self.total-self.pos
        if size>2_000_000:raise ScienceError("Unbounded COG read is disallowed")
        want=max(0,min(size,self.total-self.pos))
        parts=[]
        while want:
            base=self.pos//self.CHUNK*self.CHUNK
            chunk=self._chunk(base)
            index=self.pos-base
            n=min(want,len(chunk)-index)
            if n<=0:raise ScienceError("Invalid COG range response")
            parts.append(chunk[index:index+n]);self.pos+=n;want-=n
        return b"".join(parts)
    def readinto(self,b):
        data=self.read(len(b));b[:len(data)]=data;return len(data)

@contextmanager
def open_bounded_cog(url,byte_budget=6_291_456):
    """Open approved anonymous TIFF bytes using the bounded range transport."""
    import rasterio
    from rasterio.io import FilePath
    with HTTPRangeCOG(url,byte_budget) as reader:
        head=reader.read(4);reader.seek(0)
        if head not in {b"II*\x00",b"MM\x00*",b"II+\x00",b"MM\x00+"}:
            raise ScienceError("Expected a TIFF imagery source")
        class BoundedFileSystem:
            def open(self,path,mode):
                if path!="asset.tif" or mode not in ("r","rb"):
                    raise FileNotFoundError("No sidecar or writable asset")
                return Handle()
        fs=BoundedFileSystem()
        class Handle(io.RawIOBase):
            def __init__(self):
                self.pos=0
                self.fs=fs
                self.path="asset.tif"
                self.mode="rb"
            def readable(self):return True
            def seekable(self):return True
            def tell(self):return self.pos
            def seek(self,offset,whence=io.SEEK_SET):
                reader.seek(self.pos)
                self.pos=reader.seek(offset,whence)
                return self.pos
            def read(self,size=-1):
                # Rasterio's native callback expects bytes, not a Python error.
                # Preserve the first provider error for the outer layer instead.
                if reader.read_error is not None:
                    return b""
                try:
                    reader.seek(self.pos)
                    data=reader.read(size)
                    self.pos=reader.tell()
                    return data
                except UpstreamError as error:
                    reader.read_error=error
                    return b""
            def readinto(self,b):
                data=self.read(len(b));b[:len(data)]=data;return len(data)
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",GDAL_PAM_ENABLED="NO",GDAL_NUM_THREADS="1"):
            with Handle() as h, FilePath(h,filename="asset.tif") as path:
                try:
                    ds=path.open(driver="GTiff")
                except rasterio.errors.RasterioError:
                    if reader.read_error:
                        raise reader.read_error from None
                    raise ScienceError("Unable to open the public GeoTIFF") from None
                with ds:
                    if ds.driver!="GTiff" or not ds.crs:
                        raise ScienceError("TIFF is not a georeferenced raster")
                    yield ds,reader


def read_window(url,bounds,max_side):
    import numpy as np
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.warp import transform_bounds
    from rasterio.windows import Window, from_bounds, intersection, transform
    from affine import Affine
    with open_bounded_cog(url) as (ds,reader):
        projected=transform_bounds("EPSG:4326",ds.crs,*bounds,densify_pts=9)
        floating=from_bounds(*projected,transform=ds.transform)
        left=floor(floating.col_off+1e-7);top=floor(floating.row_off+1e-7)
        right=ceil(floating.col_off+floating.width-1e-7);bottom=ceil(floating.row_off+floating.height-1e-7)
        win=intersection(Window(left,top,right-left,bottom-top),Window(0,0,ds.width,ds.height))
        scale=min(1,max_side/max(win.width,win.height))
        w,h=max(1,int(win.width*scale)),max(1,int(win.height*scale))
        try:
            a=ds.read(1,window=win,out_shape=(h,w),resampling=Resampling.nearest,masked=True).astype(float).filled(np.nan)
        except rasterio.errors.RasterioError:
            if reader.read_error:raise reader.read_error from None
            raise ScienceError("Unable to decode the requested COG window") from None
        if reader.read_error:
            raise reader.read_error from None
        t=transform(win,ds.transform)*Affine.scale(win.width/w,win.height/h)
        meta={"crs":str(ds.crs),"shape":[h,w],"bounds_input_wgs84":list(bounds),"transform":list(t)[:6],
              "units":ds.units[0],"native_pixel_size":list(ds.res),"resampling":"nearest",
              "bytes_fetched":reader.bytes_fetched,"valid_pixel_count":int(np.isfinite(a).sum())}
        return a,t,ds.crs,meta
