# Jira Tempo MCP — Qwen Code channel

Native qwen-extension form of the jira-tempo-mcp hub plugin:
`qwen-extension.json` + `skills/` + the launcher under `mcp/`. Qwen Code
loads this shape natively — the manifest declares the stdio MCP server and
the skills directory; `commands`/`agents` keys are omitted because this
package ships neither (no dead declarations).

## Requirements

- **Qwen Code** with Node.js **>= 22** and tool grammar v0.29+.
- Self-hosted Jira Server / Data Center with Tempo Timesheets (Jira Cloud is
  not supported).
- Python >= 3.11. The launcher self-installs the `jira-tempo-mcp` server on
  first MCP start into `~/.local/share/jira-tempo-mcp/.venv` (first start
  ~10–30 s); it first resolves an existing binary in order `JTM_BIN` → pipx
  venv → official venv → `PATH`.
- A Jira Personal Access Token; a Tempo API token is optional.

## Install

From a clone of the hub (local-path install of the extension directory):

```bash
qwen extensions install ./plugins/jira-tempo-mcp/qwen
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
`jira-tempo` running `mcp/run.sh` through a self-locating `bash -c` chain
(`${PLUGIN_ROOT}`, then `~/.qwen/extensions/jira-tempo-mcp` and
`~/.qwen/extensions/installed/jira-tempo-mcp`); `discoveryTimeoutMs:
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
`"NAME": "$NAME"` (e.g. `"JIRA_PAT": "$JIRA_PAT"`). Literal credentials in
the manifest are forbidden (the validator fails them). Export
`JIRA_BASE_URL`, `JIRA_USER`, `JIRA_PAT` (required) and optional
`TEMPO_API_TOKEN`, `JIRA_TIMEZONE`, `LOG_LEVEL` in the process environment,
or put them into the launcher's personal env-file
`~/.config/jira-tempo-mcp/mcp.env` (KEY=VALUE lines, survives plugin updates).

## Skills

`jira-tempo-setup`, `jira-tempo-reports` — byte-identical copies of the
zcode-channel sibling. Extension skills load namespaced — e.g.
`jira-tempo-mcp:jira-tempo-setup`.

## Updating

```bash
qwen extensions update jira-tempo-mcp     # or: qwen extensions update --all
```

For a local-path install the update re-reads the directory; the manifest
`version` field is cosmetic for non-npm sources (a git install always treats
HEAD as the latest version).
