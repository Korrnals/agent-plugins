# Sculta 3D Modeling — Pi channel

Pi-package form of the sculta hub plugin (skills + MCP reference). This is an
**agent-less** package: it declares `pi.skills` only — no `pi.subagents.agents`,
no extensions. Pi discovers `skills/<name>/SKILL.md` through the `pi` manifest
key.

## Install

Primary (works today, from a clone of the hub):

```bash
pi install ./plugins/sculta/pi
```

An npm form (`pi install npm:…`) is intentionally **not published**: sculta is
a third-party utility and its single npm home is the upstream package
`sculta-3d` — we do not republish third-party tools under our own scope.
This package carries only hub-authored wrapper content (manifest, skill,
README).

Local packages are loaded from the resolved path without copying and are
identified by the resolved absolute path.

## MCP server

A Pi package **cannot declare MCP servers** (there is no `pi.mcp` key — MCP
configuration lives only in `~/.pi/agent/mcp.json` (user) or `.pi/mcp.json`
(project, after project trust)). The `mcp.json` in this directory is a
**reference artifact** in Pi-native form: merge its `mcpServers` block into
your `mcp.json` by hand. For `sculta` the entry is fully portable as-is
(`npx` launch, no paths, no credentials).

## Skills

`sculta-setup` (runtime check, first connection, health check). Pi loads
package skills 1:1 from the Agent Skills spec; the `allowed-tools` frontmatter
field is parsed but ignored by Pi.

## Updating

`pi update --extensions` reconciles package installations. Note: packages that
provide only skills (no extensions) do **not** appear in Pi's "Extension
Updates" changelog UI — bump the version and run the update command
explicitly.
