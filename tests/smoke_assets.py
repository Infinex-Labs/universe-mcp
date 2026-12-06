"""Bounded anonymous public assets. These checks are not science validation."""
import json
import sys
from pathlib import Path
from urllib.request import Request, build_opener
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verify import NoRedirect

MOON="https://trek.nasa.gov/tiles/Moon/EQ/LRO_WAC_Mosaic_Global_303ppd_v02/1.0.0/default/default028mm/0/0/0.jpg"
SCENE="https://earth-search.aws.element84.com/v1/collections/sentinel-2-c1-l2a/items/S2C_T43RFM_20251025T053434_L2A"

def get(url, limit, ranged=False):
    headers={"User-Agent":"UniverseMCPVerification/0.1"}
    if ranged:
        headers["Range"]=f"bytes=0-{limit-1}"
    with build_opener(NoRedirect()).open(Request(url,headers=headers),timeout=12) as response:
        return response.status,response.read(limit)

def main():
    checks=[]
    try:
        status,body=get(MOON,48,True)
        checks.append({"fixture":"Moon Trek rendered tile","url":MOON,"http_status":status,
                       "observed_bytes":len(body),"jpeg_signature":body.startswith(b"\xff\xd8\xff")})
    except (OSError, ValueError) as exc:
        checks.append({"fixture":"Moon Trek rendered tile","result":type(exc).__name__})
    try:
        _,body=get(SCENE,180000)
        asset=json.loads(body)["assets"]["red"]["href"]
        p=urlsplit(asset)
        if p.scheme!="https" or p.username or p.password or p.port not in (None,443) or not (
            p.hostname in {"e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com",
                           "e84-earth-search-sentinel-data.s3.amazonaws.com"} or
            (p.hostname=="s3.us-west-2.amazonaws.com" and p.path.startswith("/e84-earth-search-sentinel-data/"))):
            raise ValueError("Asset reference did not match the approved public S3 bucket")
        status,body=get(asset,64,True)
        checks.append({"fixture":"Earth Search Sentinel-2 red band","scene":SCENE,"url":asset,
                       "http_status":status,"observed_bytes":len(body),
                       "tiff_signature":body[:4] in {b"II*\x00",b"MM\x00*",b"II+\x00",b"MM\x00+"}})
    except (OSError, ValueError, KeyError) as exc:
        checks.append({"fixture":"Earth Search Sentinel-2 red band","result":type(exc).__name__})
    print(json.dumps(checks,indent=2))
if __name__=="__main__":
    main()
