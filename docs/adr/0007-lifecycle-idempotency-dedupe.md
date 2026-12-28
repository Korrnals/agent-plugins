# ADR 0007: Lifecycle idempotency & dedupe policy (dual VS Code inventories)

## Status

Accepted — 2026-12-27 (lifecycle-hardening slice). Appendix to ADR-0006: its
rule «amendments land as new ADRs» governs, so the lifecycle policy below is a
standalone ADR adjacent to ADR-0006, not an edit of it. Facts cited as
«observed» were verified on the box (vscode-box inventories, 2026-12-26/27).

## Context

The VS Code fork build carries vendor lifecycle facts that make naive
dedupe/cleanup harmful. All are machine-replayed by
`tools/tests/lifecycle_vscode.py`:

1. **Two install inventories, no cross-cleaning.** The CLI store
   `<HOME>/.copilot/installed-plugins/agent-plugins/<plugin>/` and the
   «From VS Code» store
   `<HOME>/.config/Code/agentPlugins/file-var-<encoded-clone-path>-<face>/<hash>/`
   materialize the same plugin independently. Observed on the box: 4 plugins
   in each store, 4/4 duplicates with a +1 version skew between them.
   **Uninstall removes only its own store's copy** — the other inventory
   keeps its materialization (observed vendor behavior).
2. **`~/.copilot/mcp-config.json` is rewritten by plugin-management on every
   install/remove; foreign server entries are erased** (observed). The
   owner's live MCP surface lives there — per the ratified architecture the
   servers point at direct, healthy binaries outside the payload lifecycle,
   so one careless plugin op can delete the owner's working MCP entries.
3. **Artifact survival map (observed).** Launcher scripts survive BOTH stores
   (`mcp/run.sh`, `mcp/vesma-connector.sh` verified present in both).
   Dot-files and unknown files inside `mcp/` subdirectories do not survive
   the installer entity-walker (`mcp/vscode-mcp-bridge.py` was dropped,
   silently: the installer logs only «Best-effort plugin preparation
   skipped»). The payload-level D5 pair — dot-prefixed `.mcp.json` +
   undotted `mcp.json` — is **intentional, shipped for future builds**, and
   must stay validator-clean (`.mcp.json` remains whitelisted in
   `VSCODE_INSTANCE_ALLOWED` per ADR-0006).
4. **The marketplace clone can lag main.** The vendor installs from its own
   clone (`<HOME>/.vscode/agent-plugins/github.com/<owner>/<repo>`), not
   from the hub worktree; the box clone was observed one release behind main
   (the +1 version skew above). The hub moved to the vesmaro org
   (2026-12-27), so a non-canonical clone origin is itself a lifecycle risk.
5. **Unstamped duplicates in global user catalogs** (`~/.zcode/skills`,
   `~/.copilot/skills`) exist outside every vendor store and outside the
   plugin cache (audit Tier B: content-identical gcw copies in
   `~/.zcode/skills`, content-divergent `jira-tempo-reports` in
   `~/.copilot/skills` — observed 2026-12-27).

## Decision

Four policies, effective immediately:

### 1. The dedupe policy is uninstall + clean reinstall — never in-place dedupe

A plugin duplicated across the two inventories is converged by the harness
sequence **uninstall (both stores) → verify both gone → clean reinstall**,
which returns the state to exactly one materialization per inventory at the
manifest version. Nothing edits or prunes vendor materializations in place.
`plugin-sync heal` never touches the vendor stores: its surface is the
plugin cache (Tier A) only.

### 2. Unstamped copies in global user catalogs are report-only

Unstamped duplicates in `~/.zcode/skills` and `~/.copilot/skills` stay loud
red report lines in `plugin-sync audit` (Tier B) — **heal never moves, never
deletes, never restamps them**. Reclassifying any of them as healable is an
archcom decision (ADR-0002 Phase 2 boundary), not an operator shortcut.

### 3. Every install/uninstall operation = backup + restore of `~/.copilot/mcp-config.json`

Before ANY install/update/uninstall on the box: copy
`~/.copilot/mcp-config.json`; after the op: restore the foreign (non-plugin)
server entries the vendor rewrite erased. The plugin's own entries come from
the op itself; foreign entries (the owner's direct-binary servers) are
merged back byte-value-identical. This applies to every actor — operator
runbooks, the harness dedupe sequence of policy 1, and any future automated
lifecycle tooling. The mechanical proof lives in
`tools/tests/lifecycle_vscode.py` (control-asserts the erasure mid-op, then
asserts the foreign entry survives).

### 4. Canonical origin + freshness preflight before any install

An install proceeds only after the source view is verified:
`tools/mp-refresh <clone>` fetches and fast-forwards a marketplace clone
(diverged clones are never force-moved; offline is a warning, `--strict`
escalates) and warns on a non-canonical origin;
`plugin-sync install` opens with the same checks at hub level (canonical
`vesmaro/agent-plugins` origin, HEAD vs `origin/main` freshness) as
warning-level preflight lines — the G1 pin + G4 manifest parity keep a
skewed view safe, but the drift is named, never silent.

### 5. User-level prompt files are a legacy surface — never accept the VS Code prompt→skill migration

The vesma CLI integration (v6.25.1 and earlier) deploys the pack surface
`integrations/prompts/vesma-memory.prompt.md` into
`~/.config/Code/User/prompts/` even when the vesma plugin carrier — which
ships the same guidance as the 20 `vesma-*` skills — is installed (the
carrier-ownership skip exists for SKILLS only, not PROMPTS; tracked in
vesma issue vesmaro/vesma#578). The new VS Code agent runtime scans that
directory and offers a **Migrations** action «Convert Prompt to Skills»,
which would mint an orphan copy under `~/.copilot/skills/` — a third
survivor class: it is not owned by any plugin, survives every uninstall,
and carries `disable-model-invocation: true` semantics nobody asked for.

Policy: **click «Ignore»** on that migration (VS Code persists the ignore;
`Show Ignored Migrations` lists it). The plugin's skills are the canonical
VS Code surface; the prompt file is Hermes-target content landing in a
VS Code directory by deploy-map legacy. Interim cleanup is a reversible
quarantine of the stamped file (move aside, keep the `vesma-integration:`
marker for provenance), never an in-place migration. Once vesma ships the
PROMPTS carrier-skip, neither the file nor the nag reappears.

## Consequences

- **Dedupe is a runbook, not a tool.** Policy 1 needs no new mutation code:
  the vendor's own uninstall/install are the dedupe engine; the policy only
  orders the steps and guards mcp-config around them (policy 3).
- **heal stays out of vendor territory by contract**, closing the «who
  cleans the From-VS-Code store» question: the answer is the reinstall
  sequence, not the healer.
- **mcp-config damage becomes recoverable by construction** on every actor
  that follows policy 3; the lifecycle driver proves both halves (the
  vendor's destructive rewrite is real, and the backup/restore beats it).
- **Version skew between inventories gets a named cause** (stale marketplace
  clone, V6) and a named fix (`tools/mp-refresh` / the preflight) instead of
  a mystery +1 version drift between stores.
- **The validator is intentionally NOT extended in this slice** (no new
  gates); the D5 dot+undotted payload files keep passing per ADR-0006's
  whitelist.
- **Simulation honesty:** with no invocable plugin-management CLI on this
  build (the rust module is embedded in the fork's GUI), the lifecycle
  driver runs in SIMULATION mode with explicit SIM-PASS labels — it proves
  the policy and the repo-side invariants, not the vendor binary; a REAL
  mode (`--real-cli` template) activates the same asserts against a real
  CLI when one appears.

## References

- **ADR-0006** — VS Code plugin-MCP lifecycle: the containment-conformant
  command form, the entity-walker drop behavior, the «amendments land as new
  ADRs» rule this ADR follows.
- `tools/tests/lifecycle_vscode.py` — the lifecycle driver (install →
  reinstall → update → uninstall → reinstall on an isolated fixture HOME;
  run `python3 -I tools/tests/lifecycle_vscode.py`, rc=0 = all asserts
  green).
- `tools/mp-refresh` — marketplace clone refresh (fetch + ff-only +
  canonical check).
- `tools/plugin-sync` — the install preflight lines (`[preflight]`), the
  Tier A/B heal boundary (ADR-0002/0003), the audit that reports Tier B
  duplicates.
- Box observations 2026-12-26/27: dual inventories (4/4 duplicates, +1
  skew), mcp-config rewrite erasure, launcher survival in both stores,
  `vscode-mcp-bridge.py` drop.
