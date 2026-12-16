# Vesma Agent Memory — Pi channel

Pi-package form of the vesma hub plugin (skills + MCP reference). This is an
**agent-less** package: it declares `pi.skills` only — no `pi.subagents.agents`,
no extensions.

## Install

Primary (works today, from a clone of the hub):

```bash
pi install ./plugins/vesma/pi
```

Not on npm by design: the product itself already publishes `@vesmaro/vesma`
— a separately-scoped wrapper package would only add name confusion. If a
wrapper package on npm is ever warranted, it belongs under the product's own
scope as a separate decision.

## MCP server

A Pi package **cannot declare MCP servers** (no `pi.mcp` key exists — MCP
configuration lives only in `~/.pi/agent/mcp.json` (user) or `.pi/mcp.json`
(project, after project trust)). The `mcp.json` here is a **reference
artifact** in Pi-native form. To wire it:

1. Install the package (above), then run `pi list` to see the installed
   package directory.
2. Merge the `mcpServers` block into your `mcp.json`, resolving the script
   path against that directory (the shipped relative path
   `./mcp/vesma-connector.sh` is anchored at the package root; a user-level
   `mcp.json` resolves relative paths against its own location, so the path
   must be rewritten to the installed copy).

Environment: `VESMA_URL` and `VESMA_TOKEN` are `${VAR}` passthrough entries —
Pi takes them from your environment; unset variables behave as if the entry
were absent. The connector itself refuses non-loopback `VESMA_URL` values
(it ships the harness token to its target, so loopback http(s) only).

## Skills

The full vesma-* skill set (19 skills: recall, checkpoint, canon-write,
housekeeping, ...). Pi loads package skills 1:1 from the Agent Skills spec;
`allowed-tools` frontmatter is parsed but ignored by Pi.

## Updating

`pi update --extensions` reconciles package installations. Note: packages that
provide only skills (no extensions) do **not** appear in Pi's "Extension
Updates" changelog UI — bump the version and run the update command
explicitly.
