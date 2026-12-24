# ADR 0001: Plugin sync contract (hub ↔ boxes)

## Status

Accepted — 2026-12-17 (plugin sync architectural committee session; consensus 3/3 after mutual revisions in the critique phase). No superseding decisions; amendments land as new ADRs.

Adjacent prior decision, not superseded by this one: the **hub-architecture** decision (ratified 2026-11-16) — a different plane of the same system (release digest manifests, versioned cache with provenance, pointer-based rollback). This contract builds on its principles and applies them to the native zcode plugin system served by this repository.

## Context

This repository is the hub: a plugin marketplace and the payload source for seven plugins. Boxes install payloads into the zcode plugin cache (`~/.zcode/cli/plugins/cache/<marketplace>/<plugin>/<version>/`, each version directory carrying a `.zcode-plugin/plugin.json` manifest) and register installations in `installed_plugins.json`.

Synchronization was an ad-hoc manual act by whichever agent noticed drift. On 2026-12-17 a broken manual deploy left a version directory **without its manifest** while the registry **silently kept the old version** — the desync was visible only to the owner in the UI. A manual repair the same day (payload materialized from hub git objects, sha256 tree over the files, registry edit with backup, old version swept to `/tmp`) proved the mechanics. It proved the need for a contract, not a repetition of the act.

Owner requirement: plugin synchronization is a **leg of the release train** ("the release specialist cuts a release → plugin changes follow"), not an optional cleanup.

Verified constraints (2026-12-17):

- **No plugin CLI.** `zcode plugin` spawns the GUI; there is no scriptable install surface to build on or wait for.
- **HTTPS git-push to the hub is blocked GitHub-side.** Hub writes go through SSH from the release machine only.
- **Live-session degradation.** Swapping the plugin cache in a live session degrades the runtime (the plugin MCP server and the subagent spawn gate) until the harness restarts. Verified empirically; it is a design input, not a hypothetical.
- **Tokens live only in process memory.** A stored-secret headless sync job is impossible; the sync leg executes inside the live release-train session.

## Decision

Plugin synchronization is a mandatory leg of the release train, gated by a **pinned commit** and executed by **one idempotent tool**.

### 1. Single root of trust: the pinned commit SHA

- When the release is cut, the release specialist pins the hub commit SHA (`commit-sha`) **in the release object** — a delivery channel separate from the payload. The release tag is a declarative alias; the tag ↔ SHA binding is published in the release object. Tags are never used as anchors (they are movable) and never moved (fixes ship as new releases).
- Box-side verification: fetch → `git rev-parse` equals the pin → `git ls-tree -r <sha>` → re-hash every payload file with `git hash-object` and compare against the pinned commit's tree. This `hash-object` chain is the only root.
- sha256 manifests (`manifests/<plugin>/<version>.sha256`, committed by the same atomic hub commit as the payload) are **derivatives**: used for `TREE_IDENTICAL` transport checks and audit. Hashes delivered by the same channel as the payload can be forged together with it — they never serve as the root.

### 2. One idempotent tool: `plugin-sync`

- **Source of record:** `tools/plugin-sync` in this repository (next to `tools/validate.py`) — reviewed and versioned here, **never executed** from the hub or the cache.
- **Executing copy:** box-local at `~/.local/share/plugin-sync/plugin-sync` — outside the synchronized channel, its sha256 pinned in this ADR and in every release object that carries a sync leg. Updating the copy happens only by explicit re-installation against the pin. A verifier mutable by the repo it verifies would be self-referential trust.
- **Pin (current — re-pinned by the vesma 6.24.0 sync train, ADR-0004 rule 6):**
  the bytes of `tools/plugin-sync` at hub commit
  `19cd2a90a9a2555f76a92afe8ddc823164eab2c5` (blob
  `0c38ef1d94e8fadc52ae4503a8ac74f35c1e6b24`) — `sha256(tools/plugin-sync) =
  4d1c0aa594ea7d449cda201db26c2ed8b9c47d61da291b5cfd8ddd291badeb3c`. That is
  the only operative pin: a copy whose hash differs from the latest pin must
  not execute installs. History: Ф0 landed at
  `443434e4e523df031d13d2ee58e4d941022e38778f6052fa0d0226f49fbe31a6`
  (source-of-record and executing copy shipped identical bytes; the build is
  broken on Python 3.14.4 by the argparse `SUPPRESS` behavior change — a
  stale pin, never silently skipped), re-pinned to
  `edd11ff70fb6d7bf2fa984dbc415f4d503d68fc2` (`82dbb018…c5fb`) by the vesma
  6.23.6 train, re-pinned to `19cd2a9` (`4d1c0aa5…b3c`, the `v0.1.0` state
  carrying ADR-0003 waves R1–R3) by the 6.24.0 train.
- **Modes:** `audit` (read-only; parity check + cache-tree check against the hub; verdicts `OK` / `update-available` / `not-installed` / `drift-incident`) and `install <plugin> <version> <commit-sha>` (the gate chain below).
- **Mechanics:** extraction into a same-filesystem staging directory, atomic `rename` into place; write order **payload → registry → sweep**; every gate is named and fails loud (expected/actual on stderr, exit ≠ 0); an append-only journal (`~/.local/share/plugin-sync/journal.jsonl`: mode, plugin, versions, gates, hashes, verdict) makes desync auditable.
- **Idempotency:** every run executes the full gate chain ("version matches" ≠ "version is valid" — the 2026-12-17 lesson), skips steps already at target state, and converges to one state on re-run.

### 3. Install gate chain (G1–G7)

| Gate | Check | On failure |
|---|---|---|
| **G1 pin** | `git rev-parse <sha>^{commit}` exists; SHA came from the release object, not the synchronized channel | abort, journal |
| **G2 verify tree** | bare fetch; `hash-object` chain of every payload file vs the pinned commit tree; staged sha256 tree as derivative cross-check | abort, journal |
| **G3 staging** | `git archive <sha>` extracted to `.staging-<version>-<pid>` inside the plugin's cache directory (same FS, atomic rename possible) | abort, remove staging, journal |
| **G4 manifest** | `.zcode-plugin/plugin.json` present and valid; version matches in all four parity points (manifest / `marketplace.json` / argument / core tag via the release object) | abort, remove staging, journal — never silently keep the old version |
| **G5 rename** | atomic rename staging → `<version>`; re-hashed sha256 manifest in the final location equals the staging one (`TREE_IDENTICAL`) | abort, journal |
| **G6 registry** | `installed_plugins.json` backed up (copy, not move), edited via temp + rename in the same directory, read back — only after G1–G5 pass | abort, journal |
| **G7 sweep** | last operation: `mv` the old version to `/tmp/plugin-sync-quarantine/<plugin>-<old>-<ts>`, never `rm`, only when the registry is at target and the directory is not | abort, journal |

A directory without a valid manifest is unreachable in this scheme: the root cause of the 2026-12-17 incident cannot recur silently.

### 4. Credentials and write surface

- Box-side executor: **read-only** credentials (fine-grained PAT with `contents:read`, or a read-only deploy key); token in process memory only — never argv, env, or files.
- Hub writes: **release machine only**, via SSH.
- Box-side writes are confined to the plugin cache, `installed_plugins.json`, and the sync journal.

### 5. Trust-boundary rules

- **Background auto-sync is forbidden** (no merge-triggered deploy, no scheduled mutator job): auto-deploy turns hub compromise into code execution on every box and removes the review gate; a second writer swaps caches under live sessions. Sync happens only as a release-train step.
- **Audit is a read-only detect layer** — periodic `plugin-sync audit` runs detect drift and classify it; they never mutate.
- **Content review lives in release review, not in the box sync.** Consistency gates verify structure, not semantics; payload content is reviewed against the previous release at train time. If diff triggers are unresolved at release time, the release object records "awaiting review" and boxes are not required to converge yet.

### 6. Four-point parity

`registry version` == `marketplace.json version` == `cache directory name` == `core release tag`, with the `commit-sha` carried alongside in the bump. `marketplace.json` is generated from the release event; manual edits are forbidden. Parity is required for installed plugins only: "hub ahead of an uninstalled plugin" is `not-installed`, "hub ahead of an installed plugin" is `update-available` (legitimate), "box ahead of the hub" or a version absent from hub history is `drift-incident`.

### 7. Live sessions

Cache swap degrades live sessions, so an install with live harness processes detected **refuses by default**; `--allow-live` overrides explicitly. The train schedules installs at session-rotation boundaries and records a "restart required" marker; the harness restarts at the next clean boundary.

### Diff-gate classification rules (codified)

- **Review scope is the delta against the previous release**, not the whole tree — consistent with the diff-only review canon. The four-point parity check plus the delta review cover the entire change surface of a release.
- A delta **requires release review** (blocks the sync leg until reviewed) when it contains any of:
  1. **New executable files** — shebang scripts, binaries, anything that gains an execute bit;
  2. **MCP connector changes** — `mcp.json` modifications, connector scripts, server launch surfaces;
  3. **Permission or capability expansion** in manifests — new tools, widened masks, new credential surfaces, new host permissions.
- Anything else in the delta rides the standard release review of the train.

### 8. Ownership and amendment

- This contract is an ADR of this repository; it changes only through a new ADR, never by silent drift.
- Release-train legs (tag + release object; hub materialization) belong to the release specialist; hub materialization code is reviewed before landing.
- The `tools/plugin-sync` source of record follows the normal review flow of this repository; the box-local executing copy changes only by re-installation against a fresh pin.
- Drift classification and repair follow Appendix A; disputes over classification are escalated as design questions, not patched ad hoc.

## Alternatives considered

| Alternative | Why rejected | Raised in review by |
|---|---|---|
| Auto-deploy on merge / scheduled background mutator job | Widens hub-compromise radius to execution on every box at next sync, removes the review gate, second writer breaks live sessions' MCP state | Security (Architect concurred) |
| sha256 as the sole root of trust (incl. `.sha256` committed in the same commit as root) | Hashes delivered by the same channel as the payload are forged together with it | Security (System Engineer and Architect concurred after critique) |
| Pinning by release tag | Tags are movable; the anchor must be the immutable commit SHA, the tag is an alias | Security (Architect accepted) |
| `tools/plugin-sync` in the hub repo as the executing verifier | A verifier mutable by the repo it verifies is self-referential trust; source of record stays here for review, the executing copy lives outside the channel | Security, Architect |
| "Mandatory line in the release brief" as the permanent mechanism | A convention, not a mechanism; the train leg plus the journal entry is the gate, the brief is documentation | Architect, Security |
| Manual "whoever notices" repair as the mechanism | That is the 2026-12-17 incident: desync visible only to the owner | All (unanimous) |
| Registry edit before payload verification / in-place version overwrite / hard `rm` of old versions / waiting for a plugin CLI | Registry pointing at unverified payload (the incident state), non-atomic mutation, rollback lost; `zcode plugin` spawns a GUI — no CLI exists to wait for | System Engineer |
| Silent keep-old-version on gate failure | The root cause of the 2026-12-17 incident; replaced by fail-loud abort and staging removal | Security, System Engineer |

## Consequences

**Simpler:**

- One repeatable, idempotent command replaces improvised repair; drift becomes a classified audit verdict instead of a UI surprise.
- The release train gains a mechanical leg: cut the release, pin the SHA, materialize the hub payload, run the box install — the journal proves each step.
- Payload review gets a stable scope: the delta against the previous release, with explicit triggers.

**Harder:**

- No drive-by plugin installs: every payload change rides the train and passes the gate chain.
- Verifier updates require explicit re-installation against the pinned sha256 — deliberate friction by design.
- Installs are blocked while sessions are live; restarts must be scheduled at clean boundaries.

**Accepted residual risks:**

| Risk | Mitigation | Rationale for accepting |
|---|---|---|
| No Sigstore/GPG signing: the anchor is the integrity of the GitHub account plus the release machine | Commit-SHA pin + verifier pin + least-privilege credentials | Single-tenant, local-first setup; signing is an optional future phase |
| Full box compromise equals owner compromise | Loud-drift detection (audit + journal) turns local tampering into visible drift | Single-tenant; the trust boundary is the machine itself |
| Live-session degradation on cache swap remains | Detection, `--allow-live`, rotation-boundary scheduling, restart marker | Degradation becomes planned, not accidental |
| `.sha256` files are forgeable derivatives | Root is the pinned commit tree; sha256 is a transport check only | Derivative checks transport, not provenance |
| Drift of the executing verifier copy | sha256 pin in this ADR and release objects; re-install only against the pin | Copy drift is caught by journal and audit |

**Phasing:**

| Phase | Content | Gate |
|---|---|---|
| **Phase 0** (immediate) | This ADR; `tools/plugin-sync` (`audit`/`install`); executing copy installed and pinned; first audit run; repair runbook (Appendix A) | Audit reports all installed plugins at parity or with classified drift |
| **Phase 1** (next train) | Hub materialization leg + box install leg wired into the release cycle; release object carries `commit-sha` + verifier `sha256` | Release checks pass; sync journal shows the leg ran |
| **Phase 2** (after Phase 1) | "Restart required" marker integrated into the session lifecycle (cross-project coordination) | Integration agreed with the session-lifecycle line |
| **Phase 3** (optional, owner's call) | Sigstore signing of releases; drift monitor on the board; upstream request for a plugin CLI | Owner decision |

## References

- Memory decision entry `524318d1` (committee decision record) and `87fc1d7e` (contract card) — persistent memory store ids, cited by id only.
- Prior decision: **hub-architecture** (plugin hub architecture, ratified 2026-11-16) — release digest manifests, versioned cache with provenance, rollback by pointer change; adjacent plane, principles inherited.
- In-repo: `tools/plugin-sync` (source of record), `tools/validate.py` (existing validation tooling), `marketplace.json` (parity point, generated).

## Appendix A — Repair runbook (`drift-incident`)

1. Run `plugin-sync audit` and classify the drift (`update-available` / `not-installed` are legitimate states; `drift-incident` needs repair).
2. Take the target commit SHA from the **release object** (or, if the hub itself is consistent, the latest valid hub commit with four-point parity). Never take the SHA from the synchronized channel.
3. Run `plugin-sync install <plugin> <version> <sha>` — the idempotent gate chain converges the box to the target state.
4. Restart the harness at the next clean session boundary; record the restart flag in the journal.
5. **If the hub itself is in drift** (box ahead of the hub, or a version absent from hub history): stop. Hub repair is a separate slice on the hub side; a box-side sync must not paper over it.
