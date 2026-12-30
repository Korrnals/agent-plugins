# Jira Tempo MCP — Hermes channel

Portable Agent Plugins v1.0.0 form of the jira-tempo-mcp hub plugin:
`plugin.json` + `skills/` + root `mcp.json` (stdio) + the launcher under
`mcp/`. The portable adapter covers exactly these components — this instance
intentionally ships **no `agents/` and no `commands/`** (no Hermes channel
equivalent).

## Install

Direct git distribution from the hub (subdirectory install — Hermes downloads
only that folder):

```bash
hermes plugins install vesmaro/agent-plugins/plugins/jira-tempo-mcp/hermes
hermes plugins enable jira-tempo-mcp
```

`install` prompts `Enable 'name' now? [y/N]` (defaults to no); use `--enable`
or `--no-enable` for scripted installs. Local fallback: copy this directory
into `~/.hermes/plugins/jira-tempo-mcp/` and run `hermes plugins enable jira-tempo-mcp` (self-cloned
dirs can be tracked with `hermes plugins adopt jira-tempo-mcp`). Validate a local tree
headlessly with `hermes plugins validate <path>` or
`hermes plugins doctor <path> --ci`.

## Requirements

- Self-hosted Jira Server / Data Center with Tempo Timesheets (Jira Cloud is
  not supported).
- Python >= 3.11. The launcher self-installs the `jira-tempo-mcp` server on
  first MCP start into `~/.local/share/jira-tempo-mcp/.venv` (first start
  ~10–30 s); it first resolves an existing binary in order `JTM_BIN` → pipx
  venv → official venv → `PATH`.
- A Jira Personal Access Token; a Tempo API token is optional.

## MCP server

The root `mcp.json` loads when the package is **enabled**: stdio server
`jira-tempo` running `mcp/run.sh` through a self-locating `bash -c` chain
(`${PLUGIN_ROOT}`, then `~/.hermes/plugins/jira-tempo-mcp` and
`~/.hermes/agent-plugins/jira-tempo-mcp`; `timeoutMs: 30000`).

Caveat: relative command resolution inside a portable package is **not
documented by Hermes**; if the server fails to start, the verified fallback
is a native entry in `~/.hermes/config.yaml`:

```yaml
mcp_servers:
  jira-tempo:
    command: "bash"
    args: ["<installed-plugin-path>/mcp/run.sh"]
```

## Secrets

Portable MCP `env` values are visible package data — **do not place
credentials in `mcp.json`** (Hermes documents this explicitly). Export
`JIRA_BASE_URL`, `JIRA_USER`, `JIRA_PAT` (required) and optional
`TEMPO_API_TOKEN`, `JIRA_TIMEZONE`, `LOG_LEVEL` in the process environment,
or put them into the launcher's personal env-file
`~/.config/jira-tempo-mcp/mcp.env` (KEY=VALUE lines, survives plugin updates).

## Skills

`jira-tempo-setup`, `jira-tempo-reports` — byte-identical copies of the
zcode-channel sibling.
