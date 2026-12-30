# Bathys Deep Research — Hermes channel

Portable Agent Plugins v1.0.0 form of the bathys hub plugin: `plugin.json` +
`skills/` + root `mcp.json` (stdio) + the launcher under `mcp/`. The portable
adapter covers exactly these components — this instance intentionally ships
**no `agents/` and no `commands/`** (no Hermes channel equivalent).

## Install

Direct git distribution from the hub (subdirectory install — Hermes downloads
only that folder):

```bash
hermes plugins install vesmaro/agent-plugins/plugins/bathys/hermes
hermes plugins enable bathys
```

`install` prompts `Enable 'name' now? [y/N]` (defaults to no); use `--enable`
or `--no-enable` for scripted installs. Local fallback: copy this directory
into `~/.hermes/plugins/bathys/` and run `hermes plugins enable bathys` (self-cloned
dirs can be tracked with `hermes plugins adopt bathys`). Validate a local tree
headlessly with `hermes plugins validate <path>` or
`hermes plugins doctor <path> --ci`.

## Requirements

Python >= 3.10 and the `bathys` package installed on this machine (official
one-liner installer — see the `bathys-setup` skill). The launcher resolves
the binary in order `BATHYS_BIN` env var → official venv
(`~/.local/share/bathys/venv/bin/bathys`) → `PATH`.

## MCP server

The root `mcp.json` loads when the package is **enabled**: stdio server
`bathys` running `mcp/run.sh` through a self-locating `bash -c` chain
(`${PLUGIN_ROOT}`, then `~/.hermes/plugins/bathys` and
`~/.hermes/agent-plugins/bathys`; `timeoutMs: 30000`).

Caveat: relative command resolution inside a portable package is **not
documented by Hermes**; if the server fails to start, the verified fallback
is a native entry in `~/.hermes/config.yaml`:

```yaml
mcp_servers:
  bathys:
    command: "bash"
    args: ["<installed-plugin-path>/mcp/run.sh"]
```

## Secrets

Portable MCP `env` values are visible package data — **do not place
credentials in `mcp.json`** (Hermes documents this explicitly). To pass a
user variable through to the stdio server, declare `"NAME": "${NAME}"`;
when the variable is unset, the entry is treated as absent. `bathys` needs
no credentials; the optional `BATHYS_BIN` override is read from the process
environment.

## Skills

`bathys-deep-dive`, `bathys-setup`, `bathys-source-audit` — byte-identical
copies of the zcode-channel sibling.
