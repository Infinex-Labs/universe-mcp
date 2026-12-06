"""Verify real Codex MCP registration and tool calls without model auth."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]


async def run(binary, env, cwd, version):
    async with asyncio.timeout(40):
        proc=await asyncio.create_subprocess_exec(binary,"app-server","--listen","stdio://",
                   cwd=cwd,env=env,stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,
                   stderr=asyncio.subprocess.DEVNULL,limit=2_000_000)
        try:
            async def send(d):
                proc.stdin.write(json.dumps(d).encode()+b"\n")
                await proc.stdin.drain()

            async def call(i,method,params):
                await send({"id":i,"method":method,"params":params})
                while line:=await proc.stdout.readline():
                    m=json.loads(line)
                    if m.get("id")==i:
                        if "error" in m:
                            raise RuntimeError(f"{method}: {m['error']}")
                        return m["result"]
                raise RuntimeError(f"Codex closed its connection during {method}")

            await call(1,"initialize",{"clientInfo":{"name":"universe-local-smoke","version":"1"},
                                      "capabilities":{"experimentalApi":True}})
            await send({"method":"initialized"})
            inventory=await call(2,"mcpServerStatus/list",{"serverName":"universe","detail":"toolsAndAuthOnly"})
            item,=[v for v in inventory["data"] if v["name"]=="universe"]
            assert {"discover_datasets","get_source_access","get_alma_dsharp_continuum"}<=set(item["tools"])
            print(json.dumps({"status":"verified","client":version,"transport":"stdio","tool_count":len(item["tools"]),
                              "scope":"real isolated Codex CLI registration and app-server tool inventory; tool invocation separate"}),flush=True)
            thread=(await call(3,"thread/start",{"ephemeral":True,"cwd":str(cwd)}))["thread"]["id"]
            reply=await call(4,"mcpServer/tool/call",{"threadId":thread,"server":"universe","tool":"discover_datasets",
                                                      "arguments":{"limit":2}})
            assert not reply.get("isError",False)
            out=reply.get("structuredContent")
            if out is None:
                out=json.loads(reply["content"][0]["text"])
            assert out["status"]=="success" and len(out["results"])==2
            return len(item["tools"])
        finally:
            if proc.returncode is None:
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(),3)
                except TimeoutError:
                    proc.kill()
                    await proc.wait()


def main():
    binary=shutil.which("codex")
    if not binary:
        raise SystemExit("Codex CLI unavailable; test not run.")
    with tempfile.TemporaryDirectory(prefix="universe-codex-home-") as d:
        base=Path(d)
        env={"HOME":str(base),"CODEX_HOME":str(base/"codex"),"PATH":os.environ["PATH"],
             "UNIVERSE_DATA_DIR":str(base/"data"),"XDG_CONFIG_HOME":str(base/"config"),
             "XDG_CACHE_HOME":str(base/"cache"),"XDG_RUNTIME_DIR":str(base/"runtime"),"NO_COLOR":"1"}
        Path(env["CODEX_HOME"]).mkdir()
        Path(env["XDG_RUNTIME_DIR"]).mkdir(mode=0o700)
        version=subprocess.check_output([binary,"--version"],env=env,text=True,timeout=15).strip()
        subprocess.run([binary,"mcp","add","universe","--",sys.executable,str(ROOT/"server.py"),"--transport","stdio"],
                       env=env,check=True,timeout=15,stdout=subprocess.DEVNULL)
        data=json.loads(subprocess.check_output([binary,"mcp","get","universe","--json"],env=env,text=True,timeout=15))
        transport=data["transport"]
        assert transport["type"]=="stdio" and str(ROOT/"server.py") in transport["args"]
        count=asyncio.run(run(binary,env,base,version))
    print(json.dumps({"status":"verified","client":version,"transport":"stdio","tool_count":count,
                      "real_tool_call":"discover_datasets","scope":"isolated Codex CLI registration and app-server call; no model authentication"}))


if __name__=="__main__":
    main()
