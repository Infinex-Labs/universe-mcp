# Universe Research for Claude Code

The optional plugin in this repository wires up the local Universe MCP and one
general research skill. It works with any supported target, not just the examples.
Nothing here deploys a server. The plain MCP setup in [README](README.md) still
works without this plugin.

## Try it from the checkout (macOS or Linux)

The plugin is currently available on `dev` for preview testing. The default
`main` branch does not include it yet. For a fresh checkout:

```sh
git clone --branch dev https://github.com/Infinex-Labs/universe-mcp.git
cd universe-mcp
```

If you already cloned the repo, use `git fetch origin` and `git switch dev`.

Use Python 3.12. From the selected checkout:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
claude --plugin-dir "$PWD"
```

On first use, Claude Code can ask you to trust the checkout. Review it before approving.
Inside Claude Code, check `/mcp` for the Universe server. For a quick connection
check, [run the offline calculation through Claude Code](docs/local-verification.md#run-one-real-tool-in-each-client).
To try the skill, ask:

- `/universe-mcp:universe-research What public Mars science imagery can I use? Cite a source and distinguish the science product from a preview.`
- `/universe-mcp:universe-research Find calibrated optical and near-infrared data for Andromeda. What can I compare reliably?`
- Earth regression example: `/universe-mcp:universe-research Compare Sentinel-2 L2A red reflectance over the Delhi area bounded by [77.109, 28.670, 77.113, 28.674] using S2C_T43RFM_20241030T054121_L2A and S2C_T43RFM_20251025T053434_L2A. Cite both products, check the local SCL mask and explain what the scene cloud percentage tells me about that crop.`

For the Earth check, look for actual calls to `get_earth_imagery` and
`crop_public_cog`, rather than a plan or a general explanation. The
[existing Earth fixture](tests/live_delhi_history.py) checks the two
same-grid crops, their local scene classification and common clear pixels.
Scene-wide cloud percentage is not the cloud fraction in the crop.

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
