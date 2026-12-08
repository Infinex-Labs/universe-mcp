# Local verification

Automated results below cover a local subprocess, not a model session. No
cloud endpoint, provider credentials, or proprietary downloads were used.
The current `dev` preview runs locally; full native client verification is pending.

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


## Run one real tool in each client

Start from the latest `dev` preview using the [quickstart](../README.md). Use
one Universe registration in Claude Code: either the [optional plugin](../PLUGIN.md)
or the plain stdio setup, not both. In Codex, use the plain local stdio setup.
Open a normal session in each client. Review and approve any expected
checkout trust prompt yourself; do not bypass it.

Paste this same request into both sessions:

> Use the Universe MCP tool `calculate_redshift_distance` with
> `{"redshift":[0,0.1]}`. Return the tool's luminosity distances in Mpc.
> If the tool isn't available, say so instead of calculating it yourself.

Verify that the client's tool trace shows an actual call to
`calculate_redshift_distance` on the Universe MCP server and a successful
response. The result is 0 Mpc at redshift 0 and approximately 475 Mpc at
redshift 0.1 (between 460 and 490 Mpc). This tool doesn't query an archive
or require any provider key. A correct-looking answer without a tool call
does not pass.

For a release check, record the exact preview commit, client version
(`claude --version` or `codex --version`), and the successful tool name and
status. Share only the relevant tool trace, not account details or the full
session. Test each client separately. If setup is blocked, note which client
and whether the block is installation, checkout trust, registration or the
tool call itself.
