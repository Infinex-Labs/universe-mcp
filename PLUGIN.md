# Universe Research for Claude Code

The optional plugin in this repository wires up the local Universe MCP and one
general research skill. It works with any supported target, not just the examples.
Nothing here deploys a server. The plain MCP setup in [README](README.md) still
works without this plugin.

## Try it from the checkout (macOS or Linux)

Use Python 3.12. From the repository root:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
claude --plugin-dir "$PWD"
```

On first use, Claude Code can ask you to trust the checkout. Review it before approving.
Inside Claude Code, check `/mcp` for the Universe server. Then try:

- `/universe-mcp:universe-research What public Mars science imagery can I use? Cite a source and distinguish the science product from a preview.`
- `/universe-mcp:universe-research Find calibrated optical and near-infrared data for Andromeda. What can I compare reliably?`
- `/universe-mcp:universe-research Find recent public satellite observations over a city and explain what its cloud metadata can and can't tell me.`

If you already registered Universe MCP manually in Claude Code, use that
registration or the plugin's server, not both. If you keep dependencies outside
the checkout, start Claude Code with `UNIVERSE_MCP_PYTHON` set to the absolute
path of the prepared Python executable. A load does not install packages or
supply any provider login. Connecting a provider is separate.

## Check the integration

```sh
claude plugin validate .
.venv/bin/python tests/smoke_universe_plugin.py
```

The optional live science-route check is
`.venv/bin/python tests/smoke_universe_plugin.py --live`. It calls public Mars
and Andromeda data paths through the local MCP launcher, without model login.
It does not evaluate a model's generated report.

See [Claude Code's plugin documentation](https://code.claude.com/docs/en/plugins/manifest-reference).
