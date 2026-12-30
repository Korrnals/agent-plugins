# GCW IT-Team — Qwen Code channel

Native qwen-extension form of the gcw hub plugin: `qwen-extension.json` +
`skills/`. Qwen Code loads this shape natively — the manifest declares the
skills directory; `commands`/`agents` keys are omitted because this package
ships neither (no dead declarations). GCW subagent definitions and slash
commands are not part of this channel package.

## Install

From a clone of the hub (local-path install of the extension directory):

```bash
qwen extensions install ./plugins/gcw/qwen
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

## Skills

The full 129-skill GCW workflow library ships byte-identical to the
zcode-channel sibling. Extension skills load namespaced — reachable as
`gcw:<skill-name>`.

## Updating

```bash
qwen extensions update gcw     # or: qwen extensions update --all
```

For a local-path install the update re-reads the directory; the manifest
`version` field is cosmetic for non-npm sources (a git install always treats
HEAD as the latest version).
