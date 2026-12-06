#!/usr/bin/env bash
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
python_path="${UNIVERSE_MCP_PYTHON:-}"
if [[ -z "$python_path" && -n "${UNIVERSE_PLUGIN_DATA:-}" && -x "$UNIVERSE_PLUGIN_DATA/.venv/bin/python" ]]; then
    python_path="$UNIVERSE_PLUGIN_DATA/.venv/bin/python"
fi
if [[ -z "$python_path" ]]; then
    python_path="$root/.venv/bin/python"
fi
if [[ "$python_path" != /* || ! -x "$python_path" ]]; then
    printf '%s\n' 'Universe MCP needs an installed Python 3.12 virtual environment. See the repo README; set UNIVERSE_MCP_PYTHON to its absolute Python path if needed.' >&2
    exit 1
fi
exec "$python_path" "$root/server.py" --transport stdio
