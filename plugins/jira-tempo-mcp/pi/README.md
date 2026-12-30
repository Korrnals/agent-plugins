# Jira Tempo MCP — Pi channel

Pi-package form of the jira-tempo-mcp hub plugin (skills + MCP reference).
This is an **agent-less** package: it declares `pi.skills` only — no
`pi.subagents.agents`, no extensions. The `JTM: Jira Tempo Reports`
specialist agent is not part of this channel package.

## Install

Primary (works today, from a clone of the hub):

```bash
pi install ./plugins/jira-tempo-mcp/pi
```

An npm form (`pi install npm:…`) is not published: wrapper packages of the
hub are distributed from the repository. Local packages are loaded from the
resolved path without copying and are identified by the resolved absolute
path.

## Requirements

- Self-hosted Jira Server / Data Center with Tempo Timesheets (Jira Cloud is
  not supported).
- Python >= 3.11. The launcher self-installs the `jira-tempo-mcp` server on
  first MCP start into `~/.local/share/jira-tempo-mcp/.venv` (first start
  ~10–30 s); it first resolves an existing binary in order `JTM_BIN` → pipx
  venv → official venv → `PATH`.
- Credentials: export `JIRA_BASE_URL`, `JIRA_USER`, `JIRA_PAT` (required) and
  optional `TEMPO_API_TOKEN`, `JIRA_TIMEZONE`, `LOG_LEVEL` in the process
  environment, or put them into the launcher's personal env-file
  `~/.config/jira-tempo-mcp/mcp.env` (KEY=VALUE lines, survives plugin
  updates). No credentials belong in `mcp.json`.

## MCP server

A Pi package **cannot declare MCP servers** (there is no `pi.mcp` key — MCP
configuration lives only in `~/.pi/agent/mcp.json` (user) or `.pi/mcp.json`
(project, after project trust)). The `mcp.json` in this directory is a
**reference artifact** in Pi-native form: merge its `mcpServers` block into
your `mcp.json` by hand.

The entry (`jira-tempo`) is self-locating (`bash -c` candidate chain:
`${PLUGIN_ROOT}`, then `~/.pi/agent/plugins/jira-tempo-mcp` and
`~/.pi/plugins/jira-tempo-mcp`), so the block is safe to merge as-is
regardless of the current working directory.

## Skills

`jira-tempo-setup`, `jira-tempo-reports`. Pi loads package skills 1:1 from the Agent Skills spec; `allowed-tools`
frontmatter is parsed but ignored by Pi.

## Updating

`pi update --extensions` reconciles package installations. Note: packages that
provide only skills (no extensions) do **not** appear in Pi's "Extension
Updates" changelog UI — bump the version and run the update command
explicitly.
