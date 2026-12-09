# Local verification

The local preview passed actual MCP calls in Claude Code and Codex on macOS.
These checks used a local stdio server and no provider credentials or hosted MCP endpoint.

## Clean install and stdio

The first published snapshot installed from `requirements.txt` in a fresh
Python 3.12 environment and passed 153 unit tests plus the SDK stdio smoke.
On the macOS worker fix, 202 unit tests and `tests/smoke_mcp.py` passed
locally, and Linux and macOS CI passed. These protocol and CI checks are
separate from the model-session calls below.

## Claude Code

Claude Code 2.1.339 connected to the local stdio server on macOS (Intel)
and invoked `calculate_redshift_distance` with redshifts 0 and 0.1. The actual
tool returned 0 and 475.87181347297934 Mpc. This verified the science-worker
patch from [PR #35](https://github.com/Infinex-Labs/universe-mcp/pull/35)
before it merged. The optional plugin launcher has separate SDK coverage;
this native call used plain stdio registration.

## Codex

Codex CLI 0.172.0 connected to the local stdio server on macOS (Intel) in an
interactive session on commit `a66a446f6a62a881cb02aeca77de4e929abec5eb`.
The actual tool call to `calculate_redshift_distance` returned 0 and
475.87181347297934 Mpc for redshifts 0 and 0.1. The isolated app-server smoke
(`python tests/smoke_codex_local.py`) also passed separately and is not a
substitute for the interactive test.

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
