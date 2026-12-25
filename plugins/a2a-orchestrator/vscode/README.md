# a2a-orchestrator (VS Code Copilot plugin)

**A2A agent-to-agent orchestration MCP server for your VS Code Copilot agents**, powered by [a2a-orchestrator](https://github.com/Korrnals/a2a-orchestrator) (Python package `a2a-orchestrator`) - route tasks between agents with structured handoff messages instead of full transcript forwarding, with loop, budget and signature controls.

## What you get

- **MCP server `a2a-orchestrator`** (stdio), 11 tools: `send_a2a`, `create_saga`, `load_context`, `get_chain_status`, `get_saga_status`, `get_metrics`, `search_messages`, external agent registration (challenge-response, Ed25519), `list_tenants` and more.
- **6 routing checks (R1-R6)**: whitelist, loop prevention, depth cap, budget cap, Ed25519 signature verification, destructive-action consent.
- **Saga pattern** for multi-chain dialogs, **signed messages** (canonical JSON), **multi-tenant** isolation, **WebSocket streaming** (port 8788), **REST API** wrapper (port 8789, FastAPI), message **search** (Mnemos with JSONL fallback).

## Requirements

- Python >= 3.11 and the `a2a-orchestrator` package installed on this machine. The plugin does **not** vendor the server: its launcher (`mcp/run.sh`) resolves a python interpreter with the package importable, in order `A2A_PYTHON` env var -> official venv (`~/.a2a-orchestrator/venv/bin/python3`) -> `python3` on `PATH`.
- No mandatory credentials. Optional configuration passes through the server environment from VS Code: `A2A_CARDS_DIR` (agent cards directory), `MNEMOS_BASE_URL` (memory backend), and the rest of the `A2A_*` settings documented in the product `docs/en/configuration.md`.

## Setup (2 minutes)

> **Шаг после установки плагина** (сборки VS Code, где инсталлятор сносит
> точечный `.mcp.json`, а discovery читает только его):
> `python3 ~/.copilot/installed-plugins/agent-plugins/a2a-orchestrator/mcp/vscode-mcp-bridge.py sync`
> → перезагрузить окно. Снятие: та же команда с `remove` вместо `sync`.

1. Install a2a-orchestrator with the official installer (creates the venv `~/.a2a-orchestrator/venv`, installs the package from GitHub):

   ```bash
   curl -fsSL https://raw.githubusercontent.com/Korrnals/a2a-orchestrator/main/scripts/install.sh | bash
   ```

   If the package is already installed (official venv or any `python3` on `PATH`), the plugin works as is.

2. **Environment variable** (only if the package lives in a non-standard environment):
   `A2A_PYTHON` - full path to a python interpreter with `a2a_orchestrator` importable, visible to the VS Code process (e.g. exported in the shell profile that launches VS Code).

3. **Restart VS Code.** The server starts on first use.

## How the launcher works

`mcp.json` starts the server as `command: ${PLUGIN_ROOT}/mcp/run.sh`. The launcher never vendors or downloads anything at MCP start: it checks each cascade candidate with `python -c "import a2a_orchestrator"` and `exec`s the first one that passes as `python -m a2a_orchestrator` - that module is the stdio MCP server. If nothing resolves, it exits with a clear message pointing at the installer.

**Note:** the `a2a-cli` launcher that the installer puts into `~/.local/bin` is the command-line CLI (`python -m a2a_orchestrator.cli`), **not** the MCP server - the plugin does not use it.

### Compatibility note (${PLUGIN_ROOT})

VS Code's [agent plugin reference](https://code.visualstudio.com/docs/agents/reference/agent-plugin-reference) documents the expansion this plugin relies on: "VS Code expands the token at runtime and also sets it as an environment variable in the hook or server process", and for MCP configuration - "VS Code expands this token in the following fields: command: the executable path", plus `args`, `cwd`, `env`, `envFile`. The launcher therefore does not depend on the working directory.

## Security

A2A routing is defensive by design: R1 whitelist, R2 loop prevention, R3 depth cap, R4 budget cap, R5 signature verification, R6 destructive-action consent. The threat model and routing rules live in the product repository (`docs/en/security.md`, `docs/en/routing-rules.md`).

## License

MIT - same as the product (see [LICENSE](LICENSE)).
