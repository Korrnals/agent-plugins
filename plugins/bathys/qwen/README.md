# Bathys Deep Research — Qwen Code channel

Native qwen-extension form of the bathys hub plugin: `qwen-extension.json` +
`skills/` + the launcher under `mcp/`. Qwen Code loads this shape natively —
the manifest declares the stdio MCP server and the skills directory;
`commands`/`agents` keys are omitted because this package ships neither (no
dead declarations).

## Requirements

- **Qwen Code** with Node.js **>= 22** (the CLI's `engines` requirement), and
  tool grammar v0.29+ (names of the 0.28 generation are rejected at runtime).
- Python >= 3.10 and the `bathys` package installed on this machine (official
  one-liner installer — see the `bathys-setup` skill). The launcher resolves
  the binary in order `BATHYS_BIN` env var → official venv
  (`~/.local/share/bathys/venv/bin/bathys`) → `PATH`.

## Install

From a clone of the hub (local-path install of the extension directory):

```bash
qwen extensions install ./plugins/bathys/qwen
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

`mcpServers` in `qwen-extension.json` loads at startup: stdio server `bathys`
running `mcp/run.sh` through a self-locating `bash -c` chain
(`${PLUGIN_ROOT}`, then `~/.qwen/extensions/bathys` and
`~/.qwen/extensions/installed/bathys`); `discoveryTimeoutMs: 120000`.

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
`"NAME": "$NAME"` (e.g. `"BATHYS_BIN": "$BATHYS_BIN"`). Literal
credentials in the manifest are forbidden (the validator fails them).
`bathys` needs no credentials.

## Skills

`bathys-deep-dive`, `bathys-setup`, `bathys-source-audit` — byte-identical
copies of the zcode-channel sibling. Extension skills load namespaced —
e.g. `bathys:bathys-setup`.

## Updating

```bash
qwen extensions update bathys     # or: qwen extensions update --all
```

For a local-path install the update re-reads the directory; the manifest
`version` field is cosmetic for non-npm sources (a git install always treats
HEAD as the latest version).
