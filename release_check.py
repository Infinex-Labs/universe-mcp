"""Build acceptance gate; a prototype or failed provider fixture cannot pass silently."""
import json
import sys
from pathlib import Path
from verify import read_registry

ROOT=Path(__file__).resolve().parent
SCENARIOS=frozenset({"earth_history","andromeda_multiwave","nearby_exoplanets","mars_or_moon","solar_weather",
                      "gw_strain","calibrated_spectrum","literature_linkage","failure_handling","local_clean_install","local_claude_code","local_codex"})

def assess(providers,scenarios):
    failures=[]
    targets={r["id"] for r in read_registry()}
    for source in sorted(targets):
        row=providers.get(source,{})
        if row.get("status")=="tested":
            for field in ("query_evidence","representative_asset_evidence","rights_evidence","tested_at"):
                if not row.get(field):failures.append(f"{source}: missing {field}")
        elif row.get("status") in ("rights_restricted","account_restricted","retired","provider_portal_only"):
            for field in ("restriction_evidence","supported_fallback","reviewed_at"):
                if not row.get(field):failures.append(f"{source}: missing {field}")
        else:
            failures.append(f"{source}: release evidence pending")
    for key in sorted(SCENARIOS):
        r=scenarios.get(key,{})
        if r.get("status")!="verified" or not r.get("evidence"):
            failures.append(f"{key}: acceptance not verified")
        if key in {"local_claude_code","local_codex"} and r.get("status")=="verified":
            if r.get("transport")!="stdio" or not r.get("client_version") or not r.get("tool_call"):
                failures.append(f"{key}: requires actual local stdio client version and successful named tool call")
    return failures

def main():
    p=ROOT/"release_evidence.json"
    data=json.loads(p.read_text()) if p.exists() else {}
    missing=assess(data.get("providers",{}),data.get("scenarios",{}))
    print(json.dumps({"release_ready":not missing,"unresolved":missing},indent=2))
    return 1 if missing else 0

if __name__=="__main__":sys.exit(main())
