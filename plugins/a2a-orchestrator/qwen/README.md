# A2A Orchestrator — Qwen Code channel

Native qwen-extension form of the a2a-orchestrator hub plugin:
`qwen-extension.json` + the launcher under `mcp/`. Qwen Code loads this
shape natively — the manifest declares the stdio MCP server; `skills` is
omitted because the plugin ships no skills (no dead declarations), and
`commands`/`agents` keys are omitted as well.

## Requirements

- **Qwen Code** with Node.js **>= 22** and tool grammar v0.29+.
- Python >= 3.11 and the `a2a-orchestrator` package installed on this machine
  (official installer creates `~/.a2a-orchestrator/venv`; one-liner in the
  plugin README). The launcher resolves an interpreter with
  `a2a_orchestrator` importable in order `A2A_PYTHON` →
  `~/.a2a-orchestrator/venv/bin/python3` → `python3` on `PATH`. `a2a-cli` is
  the command-line CLI, not the MCP server.
- No mandatory credentials; optional `A2A_*` settings are read from the
  process environment (`A2A_PYTHON`, `A2A_CARDS_DIR`, `MNEMOS_BASE_URL`, ...).

## Install

From a clone of the hub (local-path install of the extension directory):

```bash
qwen extensions install ./plugins/a2a-orchestrator/qwen
```

Requires Node.js **>= 22** for Qwen Code itself, and tool grammar v0.29+
(names of the 0.28 generation are rejected at runtime). The marketplace
selector (`qwen extensions install <marketplace-github-url>:<plugin>`) — the
per-plugin install path from one monorepo — **requires a hub-side
`marketplace.json`**, a follow-up once the upstream marketplace schema is
verified (the docs postulate Claude Code Marketplace compatibility but do
not spell out the exact fields). A plain
`qwen extensions install vesmaro/agent-plugins` would NOT work — a git
install always takes the repository root, and the hub root carries no
`qwen-extension.json`.

## MCP server

`mcpServers` in `qwen-extension.json` loads at startup: stdio server
`a2a-orchestrator` running `mcp/run.sh` through a self-locating `bash -c`
chain (`${PLUGIN_ROOT}`, then `~/.qwen/extensions/a2a-orchestrator` and
`~/.qwen/extensions/installed/a2a-orchestrator`); `discoveryTimeoutMs:
120000`.

Caveat: relative `command` resolution inside an installed extension is **not
documented by Qwen Code**; if the server fails to start, the documented
fallback is the `${extensionPath}` token, which expands to the absolute
install path:

```json
"command": "${extensionPath}/mcp/run.sh"
```

## Secrets

To pass a user variable through to the stdio server, declare a whole-value
passthrough in the server's `env` block — the Qwen-documented form is
`"NAME": "$NAME"` (e.g. `"A2A_PYTHON": "$A2A_PYTHON"`). Literal credentials
in the manifest are forbidden (the validator fails them). The server needs
no mandatory credentials.

## Updating

```bash
qwen extensions update a2a-orchestrator     # or: qwen extensions update --all
```

For a local-path install the update re-reads the directory; the manifest
`version` field is cosmetic for non-npm sources (a git install always treats
HEAD as the latest version).
