# A2A Orchestrator — Hermes channel

Portable Agent Plugins v1.0.0 form of the a2a-orchestrator hub plugin:
`plugin.json` + root `mcp.json` (stdio) + the launcher under `mcp/`. The
portable adapter covers exactly these components — this instance
intentionally ships **no `agents/` and no `commands/`** (no Hermes channel
equivalent); the plugin carries no skills.

## Install

Direct git distribution from the hub (subdirectory install — Hermes downloads
only that folder):

```bash
hermes plugins install vesmaro/agent-plugins/plugins/a2a-orchestrator/hermes
hermes plugins enable a2a-orchestrator
```

`install` prompts `Enable 'name' now? [y/N]` (defaults to no); use `--enable`
or `--no-enable` for scripted installs. Local fallback: copy this directory
into `~/.hermes/plugins/a2a-orchestrator/` and run `hermes plugins enable a2a-orchestrator` (self-cloned
dirs can be tracked with `hermes plugins adopt a2a-orchestrator`). Validate a local tree
headlessly with `hermes plugins validate <path>` or
`hermes plugins doctor <path> --ci`.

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

The root `mcp.json` loads when the package is **enabled**: stdio server
`a2a-orchestrator` running `mcp/run.sh` through a self-locating `bash -c`
chain (`${PLUGIN_ROOT}`, then `~/.hermes/plugins/a2a-orchestrator` and
`~/.hermes/agent-plugins/a2a-orchestrator`; `timeoutMs: 30000`).

Caveat: relative command resolution inside a portable package is **not
documented by Hermes**; if the server fails to start, the verified fallback
is a native entry in `~/.hermes/config.yaml`:

```yaml
mcp_servers:
  a2a-orchestrator:
    command: "bash"
    args: ["<installed-plugin-path>/mcp/run.sh"]
```

## Secrets

Portable MCP `env` values are visible package data — **do not place
credentials in `mcp.json`** (Hermes documents this explicitly). The server
needs no mandatory credentials; optional `A2A_*` settings are read from the
process environment.
