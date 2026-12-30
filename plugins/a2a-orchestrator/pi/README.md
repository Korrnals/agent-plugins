# A2A Orchestrator — Pi channel

Pi-package form of the a2a-orchestrator hub plugin (MCP launcher + reference
manifest). This package ships **no skills and no subagents**: its `pi`
manifest object is empty (no Pi-native resources to declare). The MCP server
launcher travels under `mcp/` for the reference manifest.

## Install

Primary (works today, from a clone of the hub):

```bash
pi install ./plugins/a2a-orchestrator/pi
```

An npm form (`pi install npm:…`) is not published: wrapper packages of the
hub are distributed from the repository. Local packages are loaded from the
resolved path without copying and are identified by the resolved absolute
path.

## Requirements

- Python >= 3.11 and the `a2a-orchestrator` package installed on this machine
  (official installer creates `~/.a2a-orchestrator/venv`; one-liner in the
  plugin README). The launcher resolves an interpreter with
  `a2a_orchestrator` importable in order `A2A_PYTHON` →
  `~/.a2a-orchestrator/venv/bin/python3` → `python3` on `PATH`. `a2a-cli` is
  the command-line CLI, not the MCP server.
- No mandatory credentials; optional `A2A_*` settings are read from the
  process environment (`A2A_PYTHON`, `A2A_CARDS_DIR`, `MNEMOS_BASE_URL`, ...).

## MCP server

A Pi package **cannot declare MCP servers** (there is no `pi.mcp` key — MCP
configuration lives only in `~/.pi/agent/mcp.json` (user) or `.pi/mcp.json`
(project, after project trust)). The `mcp.json` in this directory is a
**reference artifact** in Pi-native form: merge its `mcpServers` block into
your `mcp.json` by hand.

The entry (`a2a-orchestrator`) is self-locating (`bash -c` candidate chain:
`${PLUGIN_ROOT}`, then `~/.pi/agent/plugins/a2a-orchestrator` and
`~/.pi/plugins/a2a-orchestrator`), so the block is safe to merge as-is
regardless of the current working directory.

## Updating

`pi update --extensions` reconciles package installations. Note: packages that
provide only skills (no extensions) do **not** appear in Pi's "Extension
Updates" changelog UI — bump the version and run the update command
explicitly.
