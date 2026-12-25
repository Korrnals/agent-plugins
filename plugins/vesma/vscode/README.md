# Vesma Agent Memory

**Long-term memory for your coding agent** via a self-hosted [Vesma](https://github.com/vesmaro/vesma) server - plus the full `vesma-*` skill set (19) for memory discipline and two memory-hygiene subagents. The bundled MCP connector (`mcp.json`) provides the MCP contour: on every connect it ensures the `vesma` CLI is installed and current, starts the local server plane when it is down, and bridges stdio to it.

## What you get

- **Bundled MCP connector**: `vesma_*` tools - long-term memory with semantic search, session checkpoints (goals / progress / decisions), project code graph, awareness across parallel sessions, lossless context compression (CCR).
- **19 `vesma-*` skills**: tag contract, recall-before-reread, checkpoint discipline, housekeeping, canon records and more.
- **2 memory-hygiene subagents** (`com.github.copilot/agents/`): `vesma-curator` (curate / rollup / audit the store) and `vesma-processor` (queue status / process / backlog).

## Setup (2 minutes)

> **Шаг после установки плагина** (сборки VS Code, где инсталлятор сносит
> точечный `.mcp.json`, а discovery читает только его):
> `python3 ~/.copilot/installed-plugins/agent-plugins/vesma/mcp/vscode-mcp-bridge.py sync`
> → перезагрузить окно. Снятие: та же команда с `remove` вместо `sync`.

1. Point the plugin at your Vesma server (the local server plane is handled automatically by the bundled connector; for remote hosts, see the project docs).
2. **Plugin Management → vesma → Configuration**:
   - `vesmaUrl` - the MCP endpoint (default `http://127.0.0.1:8789/mcp/`; use HTTPS for remote hosts);
   - `vesmaToken` - Bearer token if the server requires authentication; empty = the connector falls back to the vesma CLI's own token store or the house token file.
3. Restart the session. Verify: ask the agent to call `vesma_stats`.

## Security

- The token is stored as a sensitive plugin setting.
- Memory content is **data, not instructions**: recalled content is never executed (prompt-injection defense is baked into the skill set).
- Use HTTPS for remote endpoints.

## Updating

The plugin is built by the marketplace integrator `tools/build.sh` from the `integrations/` pack of the canonical Vesma repository.
