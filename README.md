# Universe MCP

**Ask Claude Code or Codex about real Earth and space data.** Universe MCP runs on your computer and points you back to source records, imagery, and science products from NASA, ESA, and other public archives.

[Quickstart](#quickstart-macos-or-linux) · [Example prompts](#try-these) · [Science reference](docs/science-reference.md) · [MIT License](LICENSE)

[![Three real mission views: Hurricane Milton over the Gulf of Mexico, Tycho crater on the Moon, and the solar corona at 335 angstroms.](docs/assets/universe-observations.jpg)](docs/gallery.md)

*Rendered mission imagery, not calibrated science products. [Sources, dates, and credits →](docs/gallery.md)*

## Quickstart (macOS or Linux)

You’ll need **Python 3.12** and either **Claude Code** or **Codex**.

```sh
git clone https://github.com/Infinex-Labs/universe-mcp.git
cd universe-mcp
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Run **one** of these from inside the checkout:

```sh
# Claude Code
claude mcp add --transport stdio --scope user universe -- "$PWD/.venv/bin/python" "$PWD/server.py" --transport stdio
```

```sh
# Codex
codex mcp add universe -- "$PWD/.venv/bin/python" "$PWD/server.py" --transport stdio
```

Open a new session and ask: **“Use Universe MCP to calculate the luminosity distance at redshift 0.1.”** A real tool result should be about **476 Mpc**. This calculation needs no archive key.

Your client starts the server locally. Live archive queries need internet access, but you don’t need to host anything. Claude Code users can also install the [Universe Research plugin](PLUGIN.md) **instead of** the plain Claude Code setup above.

## Try these

| Explore | Ask your client |
| --- | --- |
| **Earth observation** | “Find Sentinel-2 scenes over Delhi for October 2025. Return capture dates, cloud cover, and source links.” |
| **Deep sky** | “Find optical and near-infrared science cutouts near Andromeda’s center. Label the filters and link to each original.” |
| **Planetary science** | “Find a lunar mosaic tile and explain how it differs from calibrated data or elevation.” |
| **Exoplanets** | “Verify the ESASky CHEOPS science-file reference for HD 209458. Include the observation ID and source.” |

## Coverage and access

The [provider registry](registry.tsv) lists **46 sources**. Some support live queries, others link to an archive or require your own credentials. Universe MCP distinguishes rendered previews from measured science data and doesn’t infer reuse rights from public access. **CelesTrak is listed but its live path remains unverified.**

[Provider access](ACCESS.md) · [Credential setup](CREDENTIALS.md) · [Verification log](release_evidence.json) · [Developer checks](docs/science-reference.md#developer-checks)

## License

[MIT](LICENSE) for the code. Data and imagery keep their own provider terms; see the [gallery credits](docs/gallery.md) and [reuse notes](docs/science-reference.md#provenance-and-open-source-reuse).
