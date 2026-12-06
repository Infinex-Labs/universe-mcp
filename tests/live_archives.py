"""Bounded secondary public adapter checks."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date,datetime,timezone
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import archive_tools as a

calls={
 "GIBS":(a.get_gibs_tile,(date(2012,7,9),13,36,6,"terra",True)),
 "NOAA_NCEI":(a.search_noaa_climate,("USW00094728",date(2024,1,1),date(2024,1,1),2)),
 "NASA_catalogue":(a.search_nasa_datasets,("cosmic dust",1)),
 "SDO":(a.get_sdo_observation,(datetime(2014,1,1,23,59,59,tzinfo=timezone.utc),)),
 "SPDF":(a.get_space_plasma_timeseries,(datetime(2009,6,1,0,0,tzinfo=timezone.utc),datetime(2009,6,1,0,5,tzinfo=timezone.utc))),
 "VizieR":(a.search_vizier,(10.6847,41.269,120,1)),
 "EUMETSAT":(a.get_eumetsat_collection,())
}
def run(t):
 key,(f,args)=t
 try:
  res=f(*args);r=res.get("results",[])
  return {"scenario":key,"status":res["status"],"count":len(r),"warnings":res.get("warnings"),
          "first_product":r[0].get("product_id") if r else None}
 except Exception as exc:
  return {"scenario":key,"status":"error","type":type(exc).__name__}
if __name__=="__main__":
 with ThreadPoolExecutor(max_workers=4) as pool:
  for x in pool.map(run,calls.items()):print(json.dumps(x),flush=True)
