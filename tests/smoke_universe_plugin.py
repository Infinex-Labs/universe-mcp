"""Verify the Claude plugin manifest, actual local launcher and two research paths.

Uses the Python MCP client and does not claim a Claude model-level eval.
"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


async def run(live):
    plug = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    assert plug["name"] == "universe-mcp"
    skill = ROOT / "skills" / "universe-research" / "SKILL.md"
    content = skill.read_text(encoding="utf-8")
    assert "name: universe-research\n" in content
    # The examples may name targets; the shared procedure must not choose them.
    procedure = content.split("## Examples of adapting the same skill", 1)[0].lower()
    assert all(t not in procedure for t in ("andromeda", "mars", "ps1_r"))
    assert "get_source_access" in procedure and "discover_datasets" in procedure
    cfg = plug["mcpServers"]["universe"]
    assert not (ROOT / ".mcp.json").exists(), "Plugin settings must not appear as a duplicate project server"
    assert cfg["type"] == "stdio" and cfg["command"] == "bash"
    argv = [arg.replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT)) for arg in cfg["args"]]
    inherit = {"PATH", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "ALL_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR"}
    env = {k:v for k,v in os.environ.items() if k.upper() in inherit}
    with tempfile.TemporaryDirectory(prefix="universe-skill-") as tmp:
        env.update(UNIVERSE_MCP_PYTHON=sys.executable, UNIVERSE_DATA_DIR=tmp, UNIVERSE_PLUGIN_DATA=tmp)
        # Misconfiguration must not print to the protocol stream.
        bad = subprocess.run([cfg["command"], *argv], timeout=5,
                             env={**env, "UNIVERSE_MCP_PYTHON": "relative/python"},
                             capture_output=True)
        assert bad.returncode == 1 and not bad.stdout and b"absolute Python path" in bad.stderr
        args = StdioServerParameters(command=cfg["command"],args=argv,env=env,cwd=tmp)
        async with stdio_client(args) as (reader, writer), ClientSession(reader, writer) as client:
            await client.initialize()
            tools={t.name for t in (await client.list_tools()).tools}
            assert {"discover_datasets","get_source_access","get_hirise_ard_sample","get_calibrated_sky_image"}<=tools
            async def call(name, payload):
                reply=await asyncio.wait_for(client.call_tool(name,payload),timeout=70)
                assert not reply.isError, name
                data=reply.structuredContent
                assert data.get("status") == "success", (name,data.get("status"),data.get("warnings"))
                return data["results"]
            inventory=await call("discover_datasets",{"limit":2})
            assert len(inventory)==2
            print(json.dumps({"check":"plugin_launcher_stdio","tool_count":len(tools),
                              "skill_sha256":hashlib.sha256(content.encode()).hexdigest()}),flush=True)
            if live:
                async def mars():
                    item,=await call("get_hirise_ard_sample",{"item_id":"ESP_094199_1825_RED","side":2})
                    assert item["license"]=="CC0-1.0" and item["asset_url"].startswith("https://")
                    assert len(item["native_values_dn"])==2
                    print(json.dumps({"check":"mars_native_optical_sample","source":item["asset_url"],
                                      "item":item["item_id"],"scope":"camera DN, not elevation"}),flush=True)
                async def andromeda():
                    target,=await call("search_astronomical_objects",{"name":"M31","limit":1})
                    ra,dec=target["ra_deg"],target["dec_deg"]
                    assert 10.6<ra<10.8 and 41.2<dec<41.4
                    rows=[]
                    for band in ("ps1_r","2mass_j"):
                        result,=await call("get_calibrated_sky_image",{"ra_deg":ra,"dec_deg":dec,"band":band})
                        assert result["source_url"].startswith("https://")
                        rows.append({"band":band,"source":result["source_url"]})
                    print(json.dumps({"check":"andromeda_calibrated_optical_nir","products":rows,
                                      "scope":"common nuclear pointing, not an entire galaxy mosaic"}),flush=True)
                # Keep the request load bounded and avoid relying on parallel archive availability.
                await mars()
                await andromeda()


if __name__=="__main__":
    asyncio.run(run("--live" in sys.argv))
