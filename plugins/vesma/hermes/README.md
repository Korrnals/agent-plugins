# Vesma Agent Memory — Hermes channel

Portable Agent Plugins v1.0.0 form of the vesma hub plugin: `plugin.json` +
`skills/` + root `mcp.json` (stdio) + the connector script under `mcp/`. The
portable adapter covers exactly these components — this instance intentionally
ships **no `agents/` and no `commands/`**: md-agents and declarative slash
commands have no Hermes channel equivalent (the adapter does not load them),
so the honest instance omits both.

## Install

Direct git distribution from the hub (subdirectory install — Hermes downloads
only that folder):

```bash
hermes plugins install Korrnals/agent-plugins/plugins/vesma/hermes
hermes plugins enable vesma
```

`install` prompts `Enable 'name' now? [y/N]` (defaults to no); use `--enable`
or `--no-enable` for scripted installs. Local fallback: copy this directory
into `~/.hermes/plugins/vesma/` and run `hermes plugins enable vesma`
(self-cloned dirs can be tracked with `hermes plugins adopt vesma`). Validate
a local tree headlessly with `hermes plugins validate <path>` or
`hermes plugins doctor <path> --ci`.

## MCP server

The root `mcp.json` loads when the package is **enabled**: stdio server
`vesma` running `mcp/vesma-connector.sh`. Caveat: relative command resolution
inside a portable package (against the package root vs the gateway cwd) is
**not documented by Hermes**; if the server fails to start, the verified
fallback is a native entry in `~/.hermes/config.yaml`:

```yaml
mcp_servers:
  vesma:
    command: "bash"
    args: ["<installed-plugin-path>/mcp/vesma-connector.sh"]
```

(The connector refuses non-loopback `VESMA_URL` — it ships the harness token
to its target, so loopback http(s) only.)

## Secrets

Portable MCP `env` values are visible package data — **do not place
credentials in `mcp.json`** (Hermes documents this explicitly). To pass a user
variable through to the stdio server, declare `"NAME": "${NAME}"`; when the
variable is unset, the entry is treated as absent. `VESMA_TOKEN` is optional:
without it the connector falls back to the vesma CLI's own token store.
