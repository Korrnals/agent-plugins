# GCW IT-Team — Hermes channel

Portable Agent Plugins v1.0.0 form of the gcw hub plugin: `plugin.json` +
`skills/`. The portable adapter covers exactly these components — this
instance intentionally ships **no `agents/` and no `commands/`**: md-agents
and declarative slash commands have no Hermes channel equivalent (the adapter
does not load them), so the honest instance ships the 129-skill workflow
library only.

## Install

Direct git distribution from the hub (subdirectory install — Hermes downloads
only that folder):

```bash
hermes plugins install vesmaro/agent-plugins/plugins/gcw/hermes
hermes plugins enable gcw
```

`install` prompts `Enable 'name' now? [y/N]` (defaults to no); use `--enable`
or `--no-enable` for scripted installs. Local fallback: copy this directory
into `~/.hermes/plugins/gcw/` and run `hermes plugins enable gcw` (self-cloned
dirs can be tracked with `hermes plugins adopt gcw`). Validate a local tree
headlessly with `hermes plugins validate <path>` or
`hermes plugins doctor <path> --ci`.

## MCP server

GCW ships no MCP server — the package carries no `mcp.json`.

## Skills

The full 129-skill GCW workflow library ships byte-identical to the
zcode-channel sibling; Hermes loads skills from `skills/<name>/SKILL.md`.
