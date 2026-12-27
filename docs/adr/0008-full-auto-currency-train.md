# ADR 0008: Fully automated currency train (detect → sync → release)

## Status

Accepted — 2026-12-27 (owner directive 2026-12-27: «детект→синк→релиз полностью автоматом»). Overrides the manual-discipline elements of the 26.12 SEAM workflow for the enrolled plugins. Sole owner of the pipeline: the auto-train workflow itself; amendments land as new ADRs.

## Context

Since the D10/D11 waves, upstream currency detection is fully event-driven (daily 06:00 UTC sweep + release dispatches) and produces `[currency-drift] <plugin> <hub> → <upstream>` tracking issues — but everything after detection was manual: a human read the issue, ran the delta audit against a moving upstream clone, ported mirrored-surface content, bumped labels, opened a PR, merged, cut the release, closed the issue. The v0.2.0 label train (PR #50, 2026-12-27) demonstrated the full manual ceremony once more. The owner then directed that the whole loop close automatically for the plugins where it is safe, with machine gates replacing the human-in-the-loop.

## Decision

1. **One driver, one train.** `tools/auto_train.py <plugin>` runs a complete train: resolve upstream version (audit or `--upstream-tag`) → delta-audit the mirrored surfaces between the state anchor tag and the new tag → classify the wave (LABEL-ONLY when delta == 0, CONTENT otherwise) → apply (three-way mv-only port + `tools/version_bump.py`) → hard gates → branch `auto-train/<plugin>-<ver>` → PR → merge → annotated tag + release (label-only ⇒ PATCH, content ⇒ MINOR, per ADR-0004 versioning) → close the drift issue with evidence. **DRY-RUN is the default**; `--apply` is the execution switch.

2. **Machine gates replace the human.** The reviewer role of the manual discipline is played by: `tools/validate.py` (0 ERROR, ≤ 2 known WARN), `tools/plugin-sync selftest`, `tools/tests/lifecycle_vscode.py`, the scope gate (worktree delta is M/A only, inside the plugin's version-label rows and — content waves — mirrored payload surfaces), the metadata guard (`metadata.version` 0.56.2, gcw lockstep — never touched), and the three-way conflict rule (a payload-adapted file that also changed upstream is NEVER auto-overwritten; the train fails loud with a manual-port list).

3. **Enrollment is explicit.** Only `vesma` (surface-mapped: upstream `integrations/{skills,agents,instructions}` → payload flavors, with flavor transforms for the zcode/copilot tool grammars and the rules marker) and `sculta` (label-only engine class: unpinned npx) are enrolled. Any other plugin's drift issue stays the signal for a MANUAL release train; the workflow posts a notification comment on such issues. A content delta on `sculta` fails loud (no surface mapping for the 3d vendor package).

4. **The upstream clone is read-only and parameterized.** Locally `VESMA_UPSTREAM_CLONE` (default `/var/home/abyss/LABs/Projects/Project-Vesma/vesma`, a moving foreign worktree — the tool only ever `git diff/show/rev-parse`s it). In CI the workflow shallow-clones `vesmaro/vesma` by tag into `upstream-vesma` and additionally fetches the anchor tag shallowly (the delta audit needs `anchor..new`).

5. **State is committed.** `tools/auto_train_state.json` carries the per-plugin anchor (last synced upstream tag) and the last-train timestamp; the timestamp enforces **max one train per plugin per 24h** (`--force` is the operator override). The seed anchors vesma at `v6.25.0` (the manual v0.2.0 label train of 2026-12-27 counts as that day's train).

6. **Merge authority.** `GITHUB_TOKEN` with explicit `permissions: contents: write` merges the train PR (main is unprotected), pushes the annotated tag and publishes the release — the ADR-0004 «merge ⇒ release, same act» rule executed by the machine. Release bodies follow the ADR-0004 rule-3 template (merge/tree shas, gate numbers, plugin-sync blob+sha256, support matrix, supply-chain posture). Tags remain immovable (ADR-0004 rule 4).

7. **Rollback is loud.** Any red gate or failed step before the merge deletes the branch (local + remote, closing any PR), comments `::error::auto-train failed: <gate>` on the drift issue (which stays open), and exits non-zero. Nothing is silently ignored. A failure after a successful merge leaves the tree on main and reports the partial state on the issue (the release object must then be cut manually — recorded, never swallowed).

8. **Kill switch.** The workflow's `workflow_dispatch` defaults to `mode=dry-run` — a manual run writes nothing. Scheduled and dispatch-triggered runs apply; disabling the schedule (or reverting this ADR) returns the loop to the manual discipline of 26.12.

## Consequences

- The 06:30 UTC auto-train job processes whatever drift issues the 06:00 sweep opened, same-day, with no human in the loop for vesma and sculta.
- Adaptation-protection means upstream improvements to ALREADY-ADAPTED payload files (e.g. the payload-local tag-contract wording) surface as manual-port conflicts, not silent regressions. That is the designed cost of owning local deltas.
- Upstream deletions and foreign/flavor-specific payload files are structurally unreachable (mv-only scope gate) — no deletion can ride a train.
- The pipeline is limited to hubs whose surfaces have a mapping table; extending enrollment to another plugin means adding its surface mapping and transformations to `tools/auto_train.py` — a reviewed code change, never a config afterthought.
