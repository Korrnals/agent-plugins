# Vesma Agent Memory — Qwen Code channel

Native qwen-extension form of the vesma hub plugin: `qwen-extension.json` +
`skills/` + the connector script under `mcp/`. Qwen Code loads this shape
natively — the manifest declares the stdio MCP server and the skills
directory; `commands`/`agents` keys are omitted because this plugin ships
neither (no dead declarations).

## Install

From a clone of the hub (local-path install of the extension directory):

```bash
qwen extensions install ./plugins/vesma/qwen
```

Requires Node.js **>= 22** for Qwen Code itself, and tool grammar v0.29+
(names of the 0.28 generation are rejected at runtime). The marketplace
selector (`qwen extensions install <marketplace-github-url>:<plugin>`) — the
per-plugin install path from one monorepo — **requires a hub-side
`marketplace.json`**, a follow-up once the upstream marketplace schema is
verified (the docs postulate Claude Code Marketplace compatibility but do
not spell out the exact fields). A plain
`qwen extensions install Korrnals/agent-plugins` would NOT work — a git
install always takes the repository root, and the hub root carries no
`qwen-extension.json`.

## MCP server

`mcpServers` in `qwen-extension.json` loads at startup: stdio server `vesma`
running `mcp/vesma-connector.sh` (sync-on-connect shim: ensures the vesma
CLI at parity version, ensures the injector plane answers, execs the
stdio<->HTTP bridge). `discoveryTimeoutMs: 120000` leaves room for the
first-connect bootstrap (the shim installs the CLI on a fresh machine).
The connector refuses non-loopback `VESMA_URL` — it ships the harness token
to its target, so loopback http(s) only.

Caveat: relative `command` resolution inside an installed extension (against
the install path vs the CLI cwd) is **not documented by Qwen Code**; if the
server fails to start, the documented fallback is the `${extensionPath}`
token, which expands to the absolute install path:

```json
"command": "${extensionPath}/mcp/vesma-connector.sh"
```

## Secrets

To pass a user variable through to the stdio server, declare a whole-value
passthrough in the server's `env` block — the Qwen-documented form is
`"NAME": "$NAME"` (e.g. `"VESMA_TOKEN": "$VESMA_TOKEN"`). Literal
credentials in the manifest are forbidden (the validator fails them).
`VESMA_TOKEN` is optional: without it the connector falls back to the vesma
CLI's own token store.

## Skills

The full `vesma-*` set ships byte-identical to the zcode-channel sibling
(`vesma`, `vesma-agent-recall`, `vesma-bootstrap`, `vesma-cache-align`,
`vesma-canon-write`, `vesma-checkpoint`, `vesma-code`, `vesma-compress`,
`vesma-context-lifecycle`, `vesma-core`, `vesma-exchange`, `vesma-filter`,
`vesma-housekeeping`, `vesma-ingest`, `vesma-recall`, `vesma-session-init`,
`vesma-tag-contract`, `vesma-watch`, `vesma-workflow`, `vesma-write`).
Extension skills load namespaced — e.g. `vesma:vesma-checkpoint`.

## Updating

```bash
qwen extensions update vesma     # or: qwen extensions update --all
```

For a local-path install the update re-reads the directory; the manifest
`version` field is cosmetic for non-npm sources (a git install always treats
HEAD as the latest version). The connector itself syncs the vesma CLI to the
plugin's parity version on every (re)connect — never a downgrade.
