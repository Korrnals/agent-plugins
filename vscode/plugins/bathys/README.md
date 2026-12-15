# Bathys Deep Research (VS Code Copilot plugin)

**A local deep-research search service for your VS Code Copilot agent**, powered by [Bathys](https://github.com/Korrnals/bathys) (PyPI package `bathys`) - metasearch, extraction, distillation and caching in one local pipeline. No cloud quotas, no LLM inside: synthesis stays with your agent.

## What you get

- **MCP server `bathys`** (stdio): `deep_research` (search + read top sources + query-tailored distillate in one call), `web_search` (links only), `read_url` / `read_urls` (batch reading under a budget), `library_docs` (docs-resolver for libraries/APIs/CLIs), `source_check` (claim vs sources).
- **`bathys-researcher` agent** - delegates "what / how / why / compare" research with URL-cited, two-source-verified answers.
- **Skills `bathys-deep-dive` and `bathys-source-audit`** - deep single-question research and claim/URL audit procedures.

## Requirements

- Python ≥ 3.10 and the `bathys` package installed on this machine. The plugin does **not** vendor the server: its launcher (`mcp/run.sh`) resolves the binary in order `BATHYS_BIN` env var → official venv (`~/.local/share/bathys/venv/bin/bathys`) → `PATH`.
- SearXNG does not need a manual setup - the backend starts automatically on the first search (external instance → docker/podman → native mode).

## Setup (2 minutes)

1. Install Bathys with the official installer (or `pip install bathys`):

   ```bash
   curl -fsSL https://raw.githubusercontent.com/Korrnals/bathys/main/install.sh | bash
   ```

   If Bathys is already installed, the plugin works as is; the `bathys-setup` skill (installed with this plugin) walks through installation and `bathys-doctor` diagnostics inside the chat.

2. **Environment variable** (only if the binary is neither in the venv nor on `PATH`):
   `BATHYS_BIN` - full path to the `bathys` executable, visible to the VS Code process (e.g. exported in the shell profile that launches VS Code).

3. **Restart VS Code.** The server starts on first use; the search backend warms up on the first query.

## How the launcher works

`mcp.json` starts the server as `command: ${PLUGIN_ROOT}/mcp/run.sh`. The launcher never vendors or downloads anything at MCP start: it resolves the installed `bathys` binary (cascade above) and `exec`s it - the binary itself is the stdio MCP server. If nothing resolves, it exits with a clear message pointing at the installer and the `bathys-setup` skill.

### Compatibility note (${PLUGIN_ROOT})

VS Code's [agent plugin reference](https://code.visualstudio.com/docs/agents/reference/agent-plugin-reference) documents the expansion this plugin relies on: "VS Code expands the token at runtime and also sets it as an environment variable in the hook or server process", and for MCP configuration - "VS Code expands this token in the following fields: command: the executable path", plus `args`, `cwd`, `env`, `envFile`. The launcher therefore does not depend on the working directory and re-derives its own plugin directory from `$BASH_SOURCE` as a fallback.

## Security

- Everything runs locally: search requests, page extraction and the cache stay on this machine.
- Robots/ethics layer is on by default: `robots-refused` sources are respected, not bypassed.
- No credentials involved - the server takes no secrets and stores none.

## Updating

Re-run the one-liner installer (it is a safe in-place update), then restart VS Code. This plugin wrapper is hand-maintained and versioned in lockstep with the Bathys product; check the installed versions with `bathys-doctor`.
