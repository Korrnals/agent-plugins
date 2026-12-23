# ADR 0004: Hub release ritual

## Status

Accepted — 2026-12-23 (owner directive 2026-12-23, after the HIM wave exposed that the hub had shipped no releases at all). Sole owner: the release specialist (Git Workflow Specialist). Amendments land as new ADRs, per ADR-0001 practice.

## Context

Until `v0.1.0` this repository cut no releases and no tags. A merged slice landed on `main` indistinguishable from unreleased WIP — there was no answer to "when was X done or fixed?". The first anchor, `v0.1.0`, was cut on the merge commit of PR #35 (`19cd2a9`, HIM waves R1–R3). This ADR turns that act into standing procedure.

## Decision

1. **Merge ⇒ release, in the same act.** Every accepted slice that merges to `main` closes with an annotated tag `vMAJOR.MINOR.PATCH` on the merge commit and a published (not draft) GitHub release object, created by the release specialist in the same working act as the merge. No wave is "done" while its release tag is missing.
2. **Versioning.** The hub version versions the hub tree: sync tooling, contracts (ADRs), validators and the payload state it publishes. Per-plugin versions in `marketplace.json` remain independent — their parity is enforced by `tools/validate.py`, not by the hub tag. While `0.x`: additive waves bump MINOR, fixes bump PATCH, a breaking change to the ADR-0001 sync contract bumps MINOR with a `BREAKING CHANGE:` line in the tag message. `1.0.0` is declared once two consecutive waves have executed under this ritual.
3. **Self-describing release object.** Every release body carries: the merged commit sha and tree sha; the git blob sha and sha256 of `tools/plugin-sync` at the tag; gate counts at the release commit (`validate` rc, `plugin-sync selftest`, negative suites); the supported HIM matrix schema version; supply-chain posture (no build artifacts — the git tree is the artifact; the sync tool is stdlib-only Python 3). Consumers re-pin from the release object, never from the movable-alias assumption of a tag; tags here are also never moved (rule 4).
4. **Tags are immovable.** A fix ships as a new PATCH release; deleting or re-pointing a tag requires explicit owner confirmation per incident.
5. **No CHANGELOG file.** The release-note body is the changelog for each cut. If a changelog file is introduced later, entries are additive and the section between the last tag and `main` seeds it.
6. **Pin drift is a named finding.** When a release changes the bytes of `tools/plugin-sync`, the executing-copy sha256 pinned in ADR-0001 §2 is re-pinned in the next sync train, and the release body states the new sha256 so boxes can verify before executing. A stale pin is never silently skipped.

## Consequences

- `v0.1.0` is the first release under rules 1–3; its release object demonstrates the required content.
- ADR-0001 §2 pins the Ф0 `plugin-sync` sha256; that pin predates HIM waves B/C and is stale at `v0.1.0`. Re-pinning rides the next vesma-side sync train, with the sha256 published in the `v0.1.0` release body.
