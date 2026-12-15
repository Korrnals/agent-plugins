# Sculta 3D Modeling — Hermes channel

Portable Agent Plugins v1.0.0 form of the sculta hub plugin: `plugin.json` +
`skills/` + root `mcp.json` (stdio). The portable adapter covers exactly these
components — this instance intentionally ships **no `agents/` and no
`commands/`**: md-agents and declarative slash commands have no Hermes channel
equivalent (the adapter does not load them), so the honest instance omits both.

## Install

Direct git distribution from the hub (subdirectory install — Hermes downloads
only that folder):

```bash
hermes plugins install Korrnals/agent-plugins/plugins/sculta/hermes
hermes plugins enable sculta
```

`install` prompts `Enable 'name' now? [y/N]` (defaults to no); use `--enable`
or `--no-enable` for scripted installs. Local fallback: copy this directory
into `~/.hermes/plugins/sculta/` and run `hermes plugins enable sculta`
(self-cloned dirs can be tracked with `hermes plugins adopt sculta`). Validate
a local tree headlessly with `hermes plugins validate <path>` or
`hermes plugins doctor <path> --ci`.

## MCP server

The root `mcp.json` loads when the package is **enabled**: stdio server
`sculta` (`npx -y -p sculta-3d sculta-mcp`), no paths, no credentials. Server
names keep their `mcp.json` names (`mcp__sculta__<tool>`).

## Secrets

Portable MCP `env` values are visible package data — **do not place
credentials in `mcp.json`** (Hermes documents this explicitly). To pass a user
variable through to the server, declare `"NAME": "${NAME}"`; when the variable
is unset, the entry is treated as absent. `sculta` needs no credentials.
