# Bathys Deep Research

**A local deep-research search service for your agent**, powered by [Bathys](https://github.com/Korrnals/bathys) (PyPI package `bathys`) - metasearch, extraction, distillation and caching in one local pipeline. No cloud quotas, no LLM inside: synthesis stays with your agent.

## What you get

- **MCP server `bathys`** (stdio): `deep_research` (search + read top sources + query-tailored distillate in one call), `web_search` (links only), `read_url` / `read_urls` (batch reading under a budget), `library_docs` (docs-resolver for libraries/APIs/CLIs), `source_check` (claim vs sources).
- **`bathys-researcher` subagent** - delegates "what / how / why / compare" research with URL-cited, two-source-verified answers.
- **Skills `bathys-deep-dive` and `bathys-source-audit`** - deep single-question research and claim/URL audit procedures.

## Requirements

- Python ≥ 3.10 and the `bathys` package installed on this machine. The plugin does **not** vendor the server: its launcher (`mcp/run.sh`) resolves the binary in order `BATHYS_BIN` env var → official venv (`~/.local/share/bathys/venv/bin/bathys`) → `PATH`.
- SearXNG does not need a manual setup - the backend starts automatically on the first search (external instance → docker/podman → native mode).

## Setup (2 minutes)

> **Шаг после установки плагина** (сборки VS Code, где инсталлятор сносит
> точечный `.mcp.json`, а discovery читает только его):
> `python3 ~/.copilot/installed-plugins/agent-plugins/bathys/mcp/vscode-mcp-bridge.py sync`
> → перезагрузить окно. Снятие: та же команда с `remove` вместо `sync`.

1. Install Bathys with the official installer (or `pip install bathys`):

   ```bash
   curl -fsSL https://raw.githubusercontent.com/Korrnals/bathys/main/install.sh | bash
   ```

   If Bathys is already installed, the plugin works as is; the `bathys-setup` skill (installed with this plugin) walks through installation and `bathys-doctor` diagnostics in VS Code.

2. **Environment variable** (only if the binary is neither in the venv nor on `PATH`):
   `BATHYS_BIN` - full path to the `bathys` executable, visible to the VS Code process (e.g. exported in the shell profile that launches VS Code).

3. **Restart the VS Code window.** The server starts on first use; the search backend warms up on the first query.

> Already wired Bathys into VS Code via `bathys setup` / `bathys install --with-agent`? You will get a duplicate `bathys` server and a duplicate agent by name. The plugin's registration takes priority; remove the manual entry (`bathys uninstall vscode`) to avoid double tool sets.

## Security

- Everything runs locally: search requests, page extraction and the cache stay on this machine.
- Robots/ethics layer is on by default: `robots-refused` sources are respected, not bypassed.
- No credentials involved - the server takes no secrets and stores none.

## Updating

Re-run the one-liner installer (it is a safe in-place update), then restart the VS Code window. Plugin releases (this wrapper) are versioned independently of the Bathys product; check the installed versions with `bathys-doctor`.
