# Sculta 3D Modeling — Qwen Code channel

Native qwen-extension form of the sculta hub plugin: `qwen-extension.json` +
`skills/`. Qwen Code loads this shape natively — the manifest declares the
stdio MCP server and the skills directory; `commands`/`agents` keys are
omitted because this plugin ships neither (no dead declarations).

## Requirements

- **Qwen Code** with Node.js **>= 22** (the CLI's `engines` requirement), and
  tool grammar v0.29+ (names of the 0.28 generation are rejected at runtime).
- **Node.js >= 18** with `npx` on this machine for the Sculta server itself
  (the upstream package declares `engines: node >=18`).

## Install

From a clone of the hub (local-path install of the extension directory):

```bash
qwen extensions install ./plugins/sculta/qwen
```

Marketplace selector (`qwen extensions install
<marketplace-github-url>:<plugin>`) — the per-plugin install path from one
monorepo — **requires a hub-side `marketplace.json`**, which is a follow-up
once the upstream marketplace schema is verified: the docs postulate
Claude Code Marketplace compatibility but do not spell out the exact fields.
A plain `qwen extensions install Korrnals/agent-plugins` would NOT work —
a git install always takes the repository root, and the hub root carries no
`qwen-extension.json`.

## MCP server

`mcpServers` in `qwen-extension.json` loads at startup (same precedence rule
as settings.json entries — a same-named server in settings.json wins): stdio
server `sculta` (`npx -y -p sculta-3d sculta-mcp`), no paths, no credentials.
`discoveryTimeoutMs: 120000` gives the first `npx` run (package download)
room; later launches reuse the npm cache.

## Skills

`sculta-setup` (runtime check, first connection, health check). Extension
skills load namespaced — the skill is reachable as `sculta:sculta-setup`.
The SKILL.md files are byte-identical copies of the zcode-channel sibling.

## Updating

```bash
qwen extensions update sculta    # or: qwen extensions update --all
```

For a local-path install the update re-reads the directory; the manifest
`version` field is cosmetic for non-npm sources (a git install always treats
HEAD as the latest version).
