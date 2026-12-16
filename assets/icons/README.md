# Canon icons (assets/icons/)

Canonical plugin icons accepted by the owner on 2026-12-08 (icon wave
`icons-wave-20261208`). Marketplace manifests reference these files via
`https://raw.githubusercontent.com/Korrnals/agent-plugins/main/assets/icons/<name>.svg`.

Canon map — target file in this directory ← source file in the wave directory:

| Target (hub) | Canon source (icons-wave-20261208) |
|---|---|
| vesma.svg | vesma-r4.svg |
| vesma-mono.svg | vesma-r4-mono.svg |
| bathys.svg | bathys-r4.svg |
| bathys-mono.svg | bathys-r4-mono.svg |
| jira-tempo-mcp.svg | jira-tempo-mcp-r3.svg |
| jira-tempo-mcp-mono.svg | jira-tempo-mcp-r3-mono.svg |
| google-workspace.svg | gws-r5.svg |
| google-workspace-mono.svg | gws-r5-mono.svg |
| gcw.svg | gcw-r3.svg |
| gcw-mono.svg | gcw-mono.svg |
| agent-plugins.svg | agent-plugins-r3.svg |
| agent-plugins-mono.svg | agent-plugins-r2-mono.svg |
| a2a-orchestrator.svg | a2a-r1 (authored in-hub 2026-12-11, pending owner verdict) |
| a2a-orchestrator-mono.svg | a2a-r1-mono (same round) |
| sculta.svg | sculta-r1 (authored in-hub 2026-12-15, accepted by owner 15.12.2026; upstream ships no logo asset) |
| sculta-mono.svg | sculta-r1-mono (same round, accepted by owner 15.12.2026) |

Notes:

- `agent-plugins-mono.svg` uses the r2 mono source: no `agent-plugins-r3-mono.svg`
  exists in the 2026-12-08 wave directory.
- `-mono` variants are single-colour (monochrome) versions for contexts that
  need to inherit the surrounding text colour.

Heroes — hub banner in `assets/heroes/` (embedded at the top of the root
README; per-plugin `heroImage` entries live in `marketplace.json`):

| Target (hub) | Source |
|---|---|
| ../heroes/agent-plugins-hero.svg | authored in-hub 2026-12-16 (original artwork; hub-icon DNA palette, wordmark + counts tagline) |
