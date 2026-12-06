# Local verification

These results cover a local subprocess only. No cloud endpoint, model login,
account credentials, or proprietary downloads were used in these checks.

## Clean install and stdio

In a fresh Python 3.12 virtual environment, the first published snapshot
installed from `requirements.txt`, passed its 153 unit tests, and passed
`tests/smoke_mcp.py` through the MCP SDK. The test exercises discovery, input
validation and an actual local scientific computation. The optional launcher
also started the server and exposed 83 tools. This is an MCP protocol check,
not a substitute for a tool call in a particular AI client.

## Claude Code

Claude Code 2.1.337 validated the optional plugin manifest and recognized the
research skill and one stdio server registration. The isolated test checkout
was not trusted in the actual CLI, so the native health check and a tool call
in a normal Claude session remain unverified. Separately, the MCP SDK verified
the same launcher and fetched samples from both planetary and sky archives.
To verify a normal Claude Code session, follow [the plugin guide](../PLUGIN.md).

## Codex

Codex CLI 0.172.0-alpha.2 registered the server in a fresh isolated Codex home
and listed all 83 tools through its app server. Creating the ephemeral thread
needed to invoke a tool was blocked by that test environment's sandbox. Real
Codex tool invocation is still unverified. The reproducible smoke is
`python tests/smoke_codex_local.py` on an installed Codex CLI.
