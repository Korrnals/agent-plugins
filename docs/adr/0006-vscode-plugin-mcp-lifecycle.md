# ADR 0006: VS Code plugin-MCP lifecycle (containment-conformant launcher commands)

## Status

Accepted — 2026-12-26 (archcom session on the VS Code plugin-MCP lifecycle; verdict recommend, mandatory conditions folded into the tree before this ADR landed; chair: GCW: Tech Lead). Adjacent to ADR-0005 — supersedes its command form on the undotted VS Code surface only; every other surface and convention of ADR-0005 stands. Amendments land as new ADRs.

## Context

The VS Code fork build (verified 2026-12-26) carries two inconsistencies that break the plugin-MCP lifecycle end to end:

1. **The installer entity-walker drops files it does not recognise.** Dot-prefixed `.mcp.json` files and unknown files in plugin subdirectories do not survive install — the payload-embedded `mcp/vscode-mcp-bridge.py` did not survive. The failure is silent: the installer logs only `Best-effort plugin preparation skipped: 1` and completes "successfully".
2. **Discovery and containment disagree about which file to read.** MCP discovery reads only the dot-prefixed `.mcp.json` for Copilot/Claude formats, while the Agent-Plugins-format undotted `mcp.json` goes through the containment validator. ADR-0005's vscode form (`bash -c exec "${PLUGIN_ROOT:-$HOME/.copilot/installed-plugins/agent-plugins/<p>}/mcp/run.sh"`) carried a host-absolute fallback; the validator reads the `$HOME` segment as a path escaping the plugin source directory and rejects the whole block — runtime string:

   > `Ignoring marketplace.mcpServers for plugin "X": path "Y" escapes the plugin source directory`

   The plugin installs, the server never spawns, and nothing names the cause.

Two further constraints shaped the committee's conditions:

- **The spawn-during-install race** (the v0.1.7 self-heal context, carried forward from ADR-0005): the host may spawn the launcher while the first-run bootstrap is still mid-flight — a half-installed venv whose console script exists but whose modules do not. The launcher treats this as an expected state, not an error, and heals it in place.
- **The `pip --user --break-system-packages` fallback** wrote outside the plugin boundary and produced a broken console-script shim on PEP-668 externally-managed python3.14 — a foreign installation the launcher rightly refuses to mutate, so the failure was unhealable.

## Decision

Three decisions, all landed in the tree (commits `170db3f`, `dbf60fb`):

### 1. The pure `${PLUGIN_ROOT}` command form — five VS Code payloads

The undotted `mcp.json` of the five VS Code payloads (`jira-tempo-mcp`, `bathys`, `a2a-orchestrator`, `google-workspace`, `vesma`) and their wrapper mirrors carry the pure token form — no host-path fallback:

```json
"args": ["-c", "exec \"${PLUGIN_ROOT}/mcp/run.sh\""]
```

(`vesma` execs `mcp/vesma-connector.sh`; `google-workspace` keeps its folded per-service args after the launcher path.) `${PLUGIN_ROOT}` is the reserved, host-injected token of Agent Plugins 1.0 — documented in the format table and backed by the schema env contract; both vendor mechanisms (string interpolation and env injection) make the pure form work. Any host path in the payload file risks containment rejection, so the undotted file stays pure. The dot-prefixed `.mcp.json` files keep the `${PLUGIN_ROOT:-…}` fallback form — they are inert for this build's discovery and serve other readers; the two files diverge by design from this decision on.

### 2. jira-tempo-mcp launcher hardening — the archcom mandatory conditions

- **Tripwire.** The exec line becomes `exec "${PLUGIN_ROOT:?D9: PLUGIN_ROOT not injected by host — vendor bug #3 (docs/adr/0005)}/mcp/run.sh"`: on unset `PLUGIN_ROOT` bash prints that named, greppable message to stderr and exits non-zero (probe: rc=127) instead of a silent `No such file`. The tripwire lives in the `mcp.json` exec line, not in `run.sh` — a `:?` guard inside the launcher would break the dot-file `:-` fallback path. The other four payloads carry the pure form without the tripwire; rollout there is an open owner call.
- **Self-containment.** When `PLUGIN_ROOT` is injected, the launcher verifies that `realpath "${BASH_SOURCE[0]}"` lies inside `realpath "${PLUGIN_ROOT}"` and refuses loudly (exit 1) otherwise — a symlink, a move, or a foreign harness. Unset → the check is silently skipped (the dot-file invocation path).
- **Sanitizer.** `unset PYTHONHOME PYTHONPATH VIRTUAL_ENV` + `export PYTHONNOUSERSITE=1` at the top of both launcher variants (vscode and zcode): host python layers must not leak into the server process or the self-bootstrap venv.
- **Bootstrap chain.** The `pip install --user --break-system-packages` fallback is removed from both variants. Final chain: venv → pipx → loud named manual-fix error. `flock` and the `--version` health probe are kept.

### 3. The payload-embedded bridge — diagnostic utility, ownership by server name

The payload-embedded `mcp/vscode-mcp-bridge.py` (all five payloads and mirrors, byte-identical) keeps `sync`/`status`/`remove`. Ownership keys on **server name** — the names declared in the sibling undotted `mcp.json`; the pure render carries no path for a substring mark, and a foreign entry is any name outside our set (stale-ours included), never touched. The render writes the pure `${PLUGIN_ROOT}` form, so a tripwire payload renders clean with no host path in user-level entries.

The bridge is documented as a **diagnostic/escape utility, not the primary channel**: the primary channel is the vendor's own Agent-Plugins discovery. A manual bridge run would violate the zero-steps doctrine and — on a build that drops unknown files — the script may not even be present post-install.

## Alternatives considered

| Alternative | Rejection |
|---|---|
| `$HOME`-fallback form (ADR-0005's vscode form) | The containment validator reads the `$HOME` segment as a path escaping the plugin source directory → the whole `mcpServers` block is rejected and the skip is silent. |
| Relative `./mcp/run.sh` form | The naive host resolves `command` from an arbitrary cwd → `entity not found` (the ADR-0005 root cause). |
| `$(pwd)` fallback | Reproduces the cwd failure (spawn cwd is not the plugin dir) and adds foreign-launcher execution risk — a same-named launcher earlier on PATH would run instead. |
| `pip --user` bootstrap fallback | Writes outside the plugin boundary; produced a broken shim on PEP-668 externally-managed python3.14; the resulting state is unhealable (foreign installation). |
| `mcp-config.json` bridge as the **primary** channel | Violates the zero-steps doctrine (manual run required); the bridge file survives uninstall = rudiments; double registration once the vendor fixes discovery. Kept as diagnostics only. |
| Copilot-format conversion (drop `$schema`, ship plain Copilot format) | Tested 2026-12-25: a local-source install produced an inconsistent tree — inconclusive. The path is closed pending vendor input; the shipped payloads keep the Agent-Plugins schema marker. |

## Consequences

- **On builds that resolve/inject `${PLUGIN_ROOT}`** (both vendor mechanisms): install-works-uninstall-clean with zero manual steps — discovery, containment validation, and spawn all driven by the payload alone.
- **On this build pending vendor confirmation:** the tripwire turns the previous silent skip into a loud named failure — the stderr message names the defect and carries the `vendor bug #3` escalation handle. Uninstall-clean is preserved either way.
- **The spawn-during-install race stays handled inside the launcher** (flock + health probe + in-place venv rebuild), not by host coordination; the sanitizer and the absolute-exec-path contract keep the spawned process independent of host python layers.
- **Permanent guards in `tools/validate.py`:**
  - the `mcp-command-portability` gate stays ERROR-level over all plugins × five surfaces, and `SHELL_PROGRAM_TOKEN_RE` now accepts the `:?` tripwire token alongside bare and `:-` forms;
  - `.mcp.json` stays whitelisted in `VSCODE_INSTANCE_ALLOWED` — dot-file readers remain legal;
  - the `$schema` requirement gate keeps every vscode `plugin.json` pinned to the Agent-Plugins schema.
- **The shipped truth on the schema marker:** the five shipped vscode payloads retain the Agent-Plugins `$schema` marker and its semantics; only the containment-conformant command form and the launcher hardening changed here. The marker-drop experiment on this branch was tested and closed without adoption — the marker stays.
- **Open owner calls carried forward:** tripwire rollout to the other four payloads (a one-line change each, gate-clean under the extended token regex); the vendor escalation dossier (filed 2026-12-29 as microsoft/vscode#355043).

### Observation 2026-12-28 — plugin-scope MCP tools are enumerated but ungovernable

On the owner's VS Code build, after a clean full reinstall (the ADR-0007
lifecycle sequence), the plugin-channel MCP servers DO register and connect:
the MCP Servers panel shows `bathys`/`jira-tempo`/`vesma` labelled
`Plugin: <p>`, and the Tools panel counts their tools per plugin
(0/10, 0/226, 0/22, …). But the Tools panel renders **no per-tool sliders**
for the Plugins group, the enablement state carries no entries for these
plugin-scope tool ids, and a fresh chat confirms the model receives zero
plugin-provided MCP tools. Net effect: plugin-scope MCP is a half-live
channel on this build — discovered, counted, default-disabled,
un-toggleable.

Consequences for this repo's doctrine (unchanged, now empirically closed):

- **user-level `mcp-config.json` stays the only working MCP surface** for
  these servers on this build — ADR-0006's decision stands; the migration
  to plugin-bound MCP waits for a vendor fix of this gap (filed into the
  vendor escalation dossier below);
- a plugin (un)install rewrites `mcp-config.json` and erases the entries —
  the ADR-0007 §3 backup/restore policy is not theoretical; it was
  re-observed exactly as documented on 2026-12-28 (the reinstall dropped
  the three live entries; restored as `-live`-suffixed names to avoid
  same-name merger with the plugin-scope registrations);
- the `tools: ["*"]` field carried into `marketplace.mcpServers` was OUT
  OF CONTRACT — two independent documentation passes (2026-12-28,
  code.visualstudio.com /docs/agents/* + agent-plugins.org JSON schemas
  1.0.0/1.1.0, closed `additionalProperties: false`) confirm `tools`
  exists only for NATIVE mcp-configuration entries (where `["*"]` is
  documented as all-tools, not approval-bypass) and NOT in the plugin
  mcp.json schema. The field is removed from both marketplace manifests
  (13 entries each); the bridge's native-config renderer keeps it — it
  is documented there;

On 2026-12-28 two independent doc-audits (orchestrator + bathys
source_check) converged: enable-toggle vs Start button is documented
semantics (`Disabling is different from stopping`); the per-tool
survivor UI for the Plugins group (expanding rows, the `0/N` badge)
is UNDOCUMENTED in any shape. The adjacent component-visibility issue
(microsoft/vscode#347955) was closed 2026-12-09; the precise gap — plugin
MCP servers connect yet their tools are default-disabled with no UI to
enable them, and no payload-side grant exists (agent `tools:` is a
restrictor, per-agent `mcp-servers` is not forwarded, tool sets are
deprecated) — is filed as microsoft/vscode#355043. Vendor-side; carried
to the escalation dossier; not worked around in payloads. Docs also confirm: `chat.plugins.enabled`
defaults false, autostart (`chat.mcp.autostart`, default
`newAndOutdated`) governs the editor leg only, and copying plugin
servers into personal configuration is discouraged unless an
independent entry is intended — so the `-live` experiment was reverted
for being both undocumented-merge-risky and doc-contrary.

### Observation 2026-12-29 — marketplace transfer orphans installed plugin records (store keyed by clone path)

After the hub's org transfer (`Korrnals/agent-plugins` → `vesmaro/agent-plugins`, 2026-12-27), the owner's build kept serving plugins from the pre-move payload. Mechanism: `~/.config/Code/agentPlugins/cache.json` records are keyed by the marketplace **clone path** — `{uri: file:///…/.vscode/agent-plugins/github.com/<org>/agent-plugins/plugins/<p>/zcode, nonce}` — with the payload copied into the nonce directory. Once the old org's clone directory is emptied, the installed record keeps serving its snapshot with no visible signal: the store copy stayed `vesma 6.23.11` (nonce mtime 2026-12-26, pre-wildcard agent grammar — i.e. still the empty-profile class) while the new clone and the native `mcp-config.json` launcher had already moved to 6.25.2. No official documentation describes install-record migration, dedupe or repair across marketplace re-registration (docs-audit card f83ef520 §4 — same unclassified-precedence class). Box remedy: with the app closed, drop the stale `file://` cache records and orphaned nonce directories (backup first), reinstall the plugin from the current registration — a plain Update is expected not to re-resolve the dead source URI; **field confirmation pending the owner's vesma reinstall (2026-12-29)**. Doctrinal consequence: after any marketplace repo move, installed plugin payloads are frozen at last-synced version until reinstall; hub announcements must state the reinstall step explicitly.

## References

- **ADR-0005** «MCP command portability» — this repo (`docs/adr/0005-mcp-command-portability.md`): adjacent; the bash -c convention, the naive-host root cause, the portability gate. The undotted vscode form is superseded here; all other surfaces stand.
- Archcom protocol 2026-12-26 (team-local, outside the repo): `~/.gcw/architectural-committee/2026-12-26-vscode-plugin-mcp-lifecycle.md`.
- Vendor escalation dossier — filed 2026-12-29 as microsoft/vscode#355043 (plugin MCP tools default-disabled, Tools-panel groups `0/N` not expandable, no payload-side grant); the adjacent component-visibility issue microsoft/vscode#347955 was closed 2026-12-09 not-fixed. Launcher stderr keeps the `vendor bug #3` handle meanwhile.
- Plugin docs — agent-plugin-reference: format table and the reserved env contract (`PLUGIN_ROOT` / `PLUGIN_DATA` host injection).
- Source commits on this branch: `170db3f` (pure `${PLUGIN_ROOT}` form, x5) and `dbf60fb` (tripwire, containment, sanitizer, pip-fallback removal, bridge ownership by server name).
