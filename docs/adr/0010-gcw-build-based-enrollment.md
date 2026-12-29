# ADR 0010: gcw enrollment — build-based surface mapping

## Status

Accepted — 2026-12-29 (owner directive 2026-12-29: «хаб должен обновляться всегда! когда подключенные к нему сервисы (репы) выкатывают очередной релиз»). Amends ADR-0008 (fully automated currency train); the 0008 contract (machine gates, mv-only scope, three-way conflict rule, 24h cap, rollback, merge authority) stays in force for the new class unless stated otherwise here.

## Context

The auto-train (ADR-0008) enrolls only `vesma` (surface-mapped) and `sculta` (label-only). When the GCW mirror cut `v0.58.2` (2026-12-29T14:19Z), the hub's drift detection worked exactly as designed — tracking issue #77 opened, the train refused with the notification comment (`gcw NOT enrolled`) — but the owner's directive makes the refusal a defect: the hub must follow every enrolled repo's releases automatically.

gcw is structurally different from vesma. The hub does not mirror upstream *source* paths: the VS Code flavor mirrors the **output of GCW's own marketplace bundler** (`integrations/vscode-plugin/build.sh` → `dist/plugins/gcw`, gitignored upstream). Verified at the anchor generation (vesmaro/GCW `v0.56.1` ↔ hub label `0.56.2`): 51/51 dist agents byte-identical to the hub's `com.github.copilot/agents/*.agent.md` (rename) **and** to the wrapper mirror `vscode/plugins/gcw/agents/*.md`; 136/136 dist skills byte-identical to the wrapper, 127/127 to the payload (the payload omits the 9 prompt-derived slash skills by design); LICENSE byte-identical; 33/33 shipped rules byte-identical to upstream `instructions/`. A path-based surface audit like vesma's would be wrong — the correct unit of drift for a build-mirrored plugin is the **built artifact**.

## Decision

1. **Enrollment.** `gcw` joins `ENROLLED` in `tools/auto_train.py` as class `surface-mapped-build`; the workflow's select-side copy routes it. Upstream source is the **public mirror `vesmaro/GCW`** (release tags); the private working org is never a CI source. The state anchor seeds at `v0.56.1` — the tag the current hub payload generation was ported from (commit `914495e` records the release-aligned port; the hub `0.56.2` label is that port's hub-local delta bump, not an upstream version).

2. **Build-based delta audit.** For a gcw train the audit builds the bundle at BOTH the anchor tag and the new tag — `git archive` of each tag materialized into a temp dir, then GCW's own `integrations/vscode-plugin/build.sh` run against it. The upstream clone is never written and no build runs inside it (ADR-0008 §4 read-only rule preserved). Delta rows are the dist diff (`bundle/…` namespace) plus the git-level diff of the rules carriers (`instructions/`, `plugins/*/instructions/`). Empty delta ⇒ **LABEL-ONLY** wave; non-empty ⇒ **CONTENT** wave (ADR-0008 §1 classification unchanged; release policy unchanged: PATCH / MINOR per ADR-0004). The three-way conflict rule and mv-only port apply per row exactly as for vesma; the merge base is the anchor build, not a marker (gcw mirrors carry no integration markers). No-anchor fallback does NOT exist for this class — the state anchor is mandatory, the train refuses loud without it.

3. **Metadata lockstep.** `.github/plugin/marketplace.json` `metadata.version` is the gcw label (the `tools/validate.py` provenance gate ERRORS on drift; precedent commits `a2e77ce`, `914495e`: every gcw bump moves it). Therefore the ADR-0008 §2 «metadata never touched» guard is **class-scoped**: vesma/sculta trains still never move it; a gcw train asserts the lockstep held before the bump (pre-condition), syncs the field to the new version in the same commit, and asserts the result — a gcw train that left it behind would die at its own validate gate. A pre-drifted lockstep fails loud.

4. **Automation boundary — the zcode leg is manual.** GCW's zcode installer (`integrations/zcode/install_zcode.py`) produces a *profile deployment* — its own frontmatter policy and a `Canonical repo: <machine path>` provenance header — not a hub bundle; the hub's `plugins/gcw/zcode/**` tree predates the translation policy and diverges structurally. This ADR registers the boundary explicitly rather than inventing a generator: a gcw content wave writes **no** files under `plugins/gcw/zcode/` (scope gate enforces), bumps only its version label, and prints a **manual-port advisory** (upstream source changes across `agents/`, `skills/`, `instructions/`, `plugins/`, `integrations/zcode/`) into the report and the PR body. The vscode leg (payload + wrapper mirror) is fully automated. Revisiting the boundary requires a hub-side zcode bundle generator upstream — until then every gcw content wave ends with a zcode port task.

5. **Mirror map (built bundle → hub).** Payload `plugins/gcw/vscode/` + wrapper `vscode/plugins/gcw/` (ADR-0005 mirror parity — the wrapper is written by the train, not left to manual sync):

   | upstream row | payload target | wrapper target | transform |
   |---|---|---|---|
   | `bundle/agents/<n>.md` | `com.github.copilot/agents/<n>.agent.md` | `agents/<n>.md` | identity + rename |
   | `bundle/skills/<stem>/…` | `skills/<stem>/…` *omitting prompt-derived slash-skill stems* | `skills/<stem>/…` (full set) | identity |
   | `bundle/LICENSE`, `bundle/docs/…`, `bundle/assets/…` | `LICENSE` (payload has no docs/assets) | same path | identity |
   | `instructions/<f>`, `plugins/<dept>/instructions/<f>` | `com.github.copilot/rules/<f>` | `com.github.copilot/rules/<f>` | identity |

   The bundle's generated manifests and README pair are NOT mirrored (hub manifests are hub-authored; only their version labels move). The slash-skill stems are derived per run from upstream `plugins/*/prompts/*.prompt.md`, not hardcoded. The hub-curated not-shipped rules set (`cascade-fullproject`, `inter-session-communication`, `secrets-in-text` — the `914495e` curation) is skipped with a report note, never ADD-ported; hub-only files (`session-runtime.instructions.md`, the payload's missing slash-skill dirs) are structurally unreachable. Binary bundle files (e.g. `skills/report-forms/example/report-example.pdf`) are diffed by sha256 digest: unchanged they stay untouched, changed they go to the manual-port conflict list — the train's mv-only writer is text-only.

6. **CI.** `auto-train.yml` gains the gcw clone pair (shallow by tag + shallow anchor-tag fetch, same recipe as vesma) and exports `GCW_UPSTREAM_CLONE`. The bundle builds need only bash/python3/tar — already present. `tools/tests/auto_train_selftest.py` gains the gcw scenarios (content, conflict, label-only) on a stubbed `build_bundle` boundary: zero network, zero external-repo builds in the fixture.

## Consequences

- A GCW release dispatch or the 06:30 sweep now closes the drift same-day for the vscode leg; issue #77 was the last manual gcw train.
- First live content wave (anchor `v0.56.1` → `v0.58.2`): 17 bundle rows (10 new agents, 7 modified, 2 new skills + 1 new skill file, 5 modified skills) and 4 rules rows (2 added, 2 modified) ⇒ ≈57 ported files across the two hub trees, plus the ~129-file zcode manual-port advisory. Upstream deletions never ride.
- The zcode leg keeps the hub's known cost: label and payload drift apart until the manual port lands — visible in every PR body, never silent.
- Marketplace/description wording that quotes payload counts («51 specialists, 136 skills…») is hub prose: the train does not rewrite it; description refresh is a manual follow-up in each release cycle's docs task.
- Extending this class to another build-mirrored plugin means adding its map + build boundary to `tools/auto_train.py` — ADR-0008's reviewed-code-change rule stands.
