"""Optional live integration: one known Sentinel native product, windowed TIFF via MCP."""
import asyncio
import json
import os
import sys
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    root=Path(__file__).resolve().parents[1]
    env={k:v for k,v in os.environ.items() if k.upper() in {"HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SSL_CERT_FILE","SSL_CERT_DIR"}}
    proc=StdioServerParameters(command=sys.executable,args=[str(root/"server.py")],cwd=str(root),env=env)
    async with stdio_client(proc) as (r,w):
        async with ClientSession(r,w) as c:
            await c.initialize()
            data=await c.call_tool("get_earth_imagery",{"source":"earth_search","product_id":"S2C_T43RFM_20251025T053434_L2A"})
            out=data.structuredContent
            if not out or out["status"]!="success":print(json.dumps(out));return
            ref=out["product"]["record_id"]
            crop=await c.call_tool("crop_public_cog",{"record_id":ref,"asset_key":"red","bounds_wgs84":[77.109,28.67,77.113,28.674],"max_side":128})
            print(json.dumps(crop.structuredContent))
if __name__=="__main__":asyncio.run(main())
