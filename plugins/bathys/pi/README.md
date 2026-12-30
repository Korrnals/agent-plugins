# Bathys Deep Research — Pi channel

Pi-package form of the bathys hub plugin (skills + MCP reference). This is an
**agent-less** package: it declares `pi.skills` only — no
`pi.subagents.agents`, no extensions. The `bathys-researcher` subagent is not
part of this channel package.

## Install

Primary (works today, from a clone of the hub):

```bash
pi install ./plugins/bathys/pi
```

An npm form (`pi install npm:…`) is not published: wrapper packages of the
hub are distributed from the repository. Local packages are loaded from the
resolved path without copying and are identified by the resolved absolute
path.

## Requirements

Python >= 3.10 and the `bathys` package installed on this machine (official
one-liner installer — see the `bathys-setup` skill). The launcher resolves
the binary in order `BATHYS_BIN` env var → official venv
(`~/.local/share/bathys/venv/bin/bathys`) → `PATH`.

## MCP server

A Pi package **cannot declare MCP servers** (there is no `pi.mcp` key — MCP
configuration lives only in `~/.pi/agent/mcp.json` (user) or `.pi/mcp.json`
(project, after project trust)). The `mcp.json` in this directory is a
**reference artifact** in Pi-native form: merge its `mcpServers` block into
your `mcp.json` by hand.

The entry (`bathys`) is self-locating (`bash -c` candidate chain:
`${PLUGIN_ROOT}`, then `~/.pi/agent/plugins/bathys` and
`~/.pi/plugins/bathys`), so the block is safe to merge as-is regardless of
the current working directory.

## Skills

`bathys-deep-dive`, `bathys-setup`, `bathys-source-audit`. Pi loads package skills 1:1 from the Agent Skills spec; `allowed-tools`
frontmatter is parsed but ignored by Pi.

## Updating

`pi update --extensions` reconciles package installations. Note: packages that
provide only skills (no extensions) do **not** appear in Pi's "Extension
Updates" changelog UI — bump the version and run the update command
explicitly.
