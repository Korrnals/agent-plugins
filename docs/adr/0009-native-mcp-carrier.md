# ADR 0009: Native mcp-config is the VS Code MCP carrier (until the plugin-tools gap closes)

## Status

Accepted — 2026-12-28. Owner directive («не хочу ручные костыли», dedupe +
agent-visible tools). Revisit trigger below.

## Context

Two independent official-doc audits (2026-12-28) and box forensics converged:

- `marketplace.mcpServers` (the D11 vendor-native discovery lever) registers
  plugin-scope servers that the build's dedup then **auto-disables the
  same-named native entries** for («Disabled (Globally)»), while the
  plugin-scope tool path itself is broken on this build: the Tools panel
  counts `0/N` without expandable per-tool controls (undocumented; matches
  open issue microsoft/vscode#347955) and the agent receives no plugin MCP
  tools at all.
- Net effect of keeping the lever: duplicates in the panel, silently
  disabled working servers, zero tool availability — the exact class of
  manual crutch (toggle dances, name suffixes) the owner rejected.
- The documented, controllable channel for this harness is the **native
  mcp-configuration** (`~/.copilot/mcp-config.json`): per-server `tools`
  field (`["*"]` = all, named list = filter; documented semantics), and it
  is the surface the agent provably consumes on this box.

## Decision

1. **Remove `mcpServers` from both marketplace manifests** (5 blocks, 13
   server entries) — plugins ship agents/skills/instructions only; no
   plugin-scope MCP registrations exist, so the dedup collision cannot
   fire and the panel shows exactly one row per server.
2. **`tools/vscode-native-mcp`** is the self-healing mechanism: reads each
   plugin's payload `vscode/mcp.json`, resolves `${PLUGIN_ROOT}` (bare and
   `:?` tripwire forms) to an absolute `--payload-root` (the marketplace
   clone on the box), stamps `tools: ["*"]` per the owner's "all tools
   available" directive, and syncs idempotently into the native config
   (dry-run default, `--apply` writes with a 0600 backup; foreign entries
   preserved; `--plugins` limits materialization to installed ones so the
   config never grows rows for plugins the user skipped). One command after
   any plugin install/update/uninstall — no UI clicks, no bridges, no
   host-injection dependency.
3. Payload `vscode/mcp.json` files stay as the bridges' source of truth and
   for the day the vendor fixes the channel; nothing in the payload shape
   changes.

### Addendum 2026-12-28 (post-reinstall forensics) — state is part of the install

Live logs proved the servers connect `ready` yet the agent receives nothing:
enablement lives in global state (`chat/selectedTools`, ids
`mcp_<server[:15]>_<tool>`), unseen ids default DISABLED, and the UI cannot
toggle them (vendor gap). Historical renames (`mnemos2`→`vesma`,
`jira-tempo-mcp`→`jira-tempo`) left 71+ stale ids as rudiments. Therefore
the blessed flow is the one command `tools/vscode-post-install`: ensure
config + seed current ids ON + **purge ids of servers absent from config**
(live tools/list probe per server; static lists are fallback only, loud
WARN when both fail; state-db backup; `--guard` refuses apply while the app
is likely running). Fresh setups converge in one command with zero manual
state edits.

## Consequences

- Fresh installs produce no Plugin-labeled MCP rows; the `-live` suffix
  class of workarounds is structurally impossible (no name collisions).
- Tool availability is restored by the native entries; per-tool context
  trimming is available by editing the documented `tools` lists.
- The D11 lever (ADR-0006 era) is parked, not deleted: the bridge
  renderer, payload manifests and validate gates keep working.

## Revisit trigger

No payload-side grant exists in the current contract (custom-agent-file
reference: agent `tools:` is a restrictor — "Listing a tool there does not
make it available"; agent-scoped `mcp-servers` is not forwarded to the
session's MCP inventory; user tool sets are deprecated in the Copilot
harness). The durable cure is therefore upstream: watch
microsoft/vscode#355043 (plugin MCP tools default-disabled, Tools-panel
groups 0/N not expandable). When the vendor ships default-enablement or a
working per-tool UI, re-add `marketplace.mcpServers` (renderer output
unchanged) and retire `tools/vscode-mcp-enable-seed` to diagnostic use —
one commit, reversible.
re-add `marketplace.mcpServers` (renderer output unchanged) and retire
`tools/vscode-native-mcp` to diagnostic use — one commit, reversible.

## References

- ADR-0006 (plugin-MCP lifecycle, containment form) — this ADR supersedes
  its marketplace-level MCP lever for current builds; launcher doctrine
  stands.
- ADR-0007 §3 (mcp-config backup/restore) — ensure script automates it.
- Doc verdict card 939bd2ef (vesma memory); vendor dossier line ADR-0006.
