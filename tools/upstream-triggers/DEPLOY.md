# Upstream currency triggers — deployment guide (D10)

Event-driven upstream-currency auditing for the vesmaro/agent-plugins hub.
This document covers the DEPLOY phase only — code review and hub-side merge
follow the normal release train (hub side ships on branch
`feat/upstream-currency-triggers`).

## What ships where

| Piece | Location | Ships with |
|---|---|---|
| Hub audit workflow | `.github/workflows/upstream-currency-audit.yml` | hub branch (this repo) |
| Audit tool | `tools/upstream_currency.py` | hub branch |
| Parity bump tool | `tools/version_bump.py` | hub branch |
| Upstream notify workflows | `tools/upstream-triggers/<owner>/<repo>/notify-hub.yml` (staging) | copied into five upstream repos |

Staging directory to upstream repo mapping (plugin name is already correct in
each staged file):

| Staged file | Upstream repo | Hub plugin |
|---|---|---|
| `tools/upstream-triggers/vesmaro/GCW/notify-hub.yml` | vesmaro/GCW | `gcw` |
| `tools/upstream-triggers/vesmaro/vesma/notify-hub.yml` | vesmaro/vesma | `vesma` |
| `tools/upstream-triggers/Korrnals/bathys/notify-hub.yml` | Korrnals/bathys | `bathys` |
| `tools/upstream-triggers/Korrnals/a2a-orchestrator/notify-hub.yml` | Korrnals/a2a-orchestrator | `a2a-orchestrator` |
| `tools/upstream-triggers/Korrnals/jira-tempo-mcp/notify-hub.yml` | Korrnals/jira-tempo-mcp | `jira-tempo-mcp` |

## Architecture recap

- **Event path (owned upstreams only) — the PRIMARY freshness mechanism**
  (owner directive 2026-12-30, hook-first). A published release in any owned
  repo fires `notify-hub.yml`, which POSTs a `repository_dispatch`
  (`event_type: upstream-released`, payload `{plugin, version, release_url}`)
  to `vesmaro/agent-plugins`. The hub's `upstream-currency-audit` workflow
  runs the audit limited to that plugin: on drift it upserts a tracking issue
  titled `[currency-drift] <plugin> <hubver> → <upstreamver>` (idempotent by
  title prefix; existing issue gets title/body refresh + a re-detection
  comment — no close/reopen churn) **and immediately emits
  `event_type: auto-train` `{plugin, version}`** for every enrolled plugin —
  release → hub sync → hub release, no clock dependency. Manual
  `workflow_dispatch` runs (version-override tests) never auto-emit.
- **Scheduled path (all plugins) — SAFETY NET, not the freshness
  mechanism.** Daily 06:00 UTC sweep runs `tools/upstream_currency.py audit
  --json` over every marketplace plugin: npm registry for `vesma`
  (`@vesmaro/vesma`) and `sculta` (`sculta-3d`), PyPI for `jira-tempo-mcp`,
  GitHub releases for `gcw` / `bathys` / `a2a-orchestrator`. The sweep also
  emits auto-train (same follow-through as events), which makes it the retry
  loop for guard-deferred drifts and for any missed hook.
- **Label-only auto-PR allowlist.** `AUTO_LABEL_BUMP = {"sculta"}` (defined
  once in `tools/upstream_currency.py`): when sculta drifts, the workflow
  bumps version labels via `tools/version_bump.py` on branch
  `currency-auto/sculta-<upstream>` and opens a `[currency-auto] ...` PR.
  This is safe because sculta's engine is unpinned npx. Content syncs for
  vesma / bathys / gcw / a2a-orchestrator / jira-tempo-mcp / google-workspace
  remain release-train work per the SEAM / manual discipline — the tracking
  issue is their signal.
- **Vendor constraint (why the scheduled sweep cannot be replaced by events).**
  Third-party upstreams — the sculta-3d vendor npm package and Google's remote
  MCP — are repositories we do not own: they cannot carry our notify workflow.
  `google-workspace` is additionally skipped by design (Google remote MCP is
  always-latest, no versionable release to compare). The daily sweep is the
  only currency signal for both.

## Step 1 — Create the fine-grained PAT (once, all five repos share it)

1. github.com → Settings → Developer settings → Personal access tokens →
   **Fine-grained tokens** → Generate new token.
2. Repository access: **Only select repositories** → `vesmaro/agent-plugins`
   ONLY (nothing else, no org-wide access).
3. Permissions: **Contents: Read and write**. Nothing more — this is all
   `POST /repos/vesmaro/agent-plugins/dispatches` needs.
4. Expiry: per house rotation policy. On renewal, re-set the secret on all
   five repos (Step 3) — an expired token makes every notify run fail loudly
   (non-204, see the workflow's error message), so drift reports go silent
   only if the daily sweep also breaks.

> **Org-move note (2026-12-30).** The hub now lives in the `vesmaro` org. A
> fine-grained PAT still scoped to the old `Korrnals/agent-plugins` location
> is dead on every endpoint (403) even though the GitHub UI keeps showing its
> permissions as granted (and secret lists come back empty for such tokens —
> GET rights lie). Always select `vesmaro/agent-plugins` when minting the
> token. **Resealed 2026-12-30:** `HUB_NOTIFY_TOKEN` on all six carriers
> (`vesmaro/vesma`, `vesmaro/GCW`, `Korrnals/bathys`, `Korrnals/a2a-orchestrator`,
> `Korrnals/jira-tempo-mcp`, `vesmaro/sculta`) now holds a working hub-scoped
> token (POST `/dispatches` → 204 verified). The earlier jtm re-export had
> sealed the dead old-scope token: its notify runs FIRED and failed on the
> non-204 check — which had been misread as "workflows do not start
> (account-level)". There is no account-level blocker on this chain.

## Step 2 — Copy the notify workflow into each upstream repo

For each of the five repos: copy the staged `notify-hub.yml` to
`.github/workflows/notify-hub.yml` on the repo's **default branch** (commit
message suggestion: `ci: notify agent-plugins hub on release publish (D10)`).
The file is identical across repos except the payload plugin name.

Prerequisite on the hub side: the hub's `upstream-currency-audit.yml` must be
merged to the hub default branch first — `repository_dispatch` triggers only
workflows on the default branch. Deploy order: hub branch merge → upstream
repos → secrets → verification.

## Step 3 — Set the `HUB_NOTIFY_TOKEN` Actions secret per repo

**UI path (primary).** For each of the five repos:

1. Repo → Settings → Secrets and variables → Actions → **New repository
   secret**.
2. Name: `HUB_NOTIFY_TOKEN`. Value: the PAT from Step 1.

**API path (documented for completeness; expect 403).**
`POST /repos/{owner}/{repo}/actions/secrets` requires `admin:actions` on the
target repo plus a libsodium-sealed value — fine-grained PATs generally lack
`admin:actions` on these repos, so the UI path is the reliable one. If you
hold an admin token, the sequence is: get the repo public key
(`GET /repos/{owner}/{repo}/actions/secrets/public-key`), seal the secret
with libsodium sealed boxes, `PUT .../actions/secrets/HUB_NOTIFY_TOKEN`.

Secret hygiene (CR-055): the token value never goes into issues, PRs, logs,
chat or commit messages; quote it by reference only.

## Step 4 — Verification (one repo, one test pre-release)

1. Publish a test **pre-release** on ONE repo, e.g. vesmaro/vesma:
   `gh release create v0.0.1-d10-notify-test --prerelease --title "D10 notify test" --notes "currency-trigger verification; delete after"`.
   A version older than the hub pin deliberately produces `hub-ahead` — the
   cleanest no-cleanup test.
2. Upstream repo → Actions → "Notify hub on release" run must log
   `repository_dispatch delivered (HTTP 204)`. A failure here means the
   secret is missing/expired or lacks contents:write on the hub.
3. Hub repo → Actions → "Upstream currency audit" (trigger:
   `repository_dispatch`) — the log prints the single-plugin audit row and
   the processing verdict.
4. To exercise the drift path deliberately, tag the test release
   `v99.0.0-d10-test` instead — expect a `[currency-drift] vesma ...` issue
   in the hub. Close it after the test; future detections recreate it by
   title-prefix match.
5. Rollback: delete the test release, remove the notify workflow + secret
   from the repo (hub side: disable the workflow).

## Sculta fork (owner directive — third-party upstream with a trigger)

wrong-nebula/sculta is third-party: no push/admin there, so no notify workflow
can be installed upstream. Instead a FORK in our namespace — `Korrnals/sculta`
at authoring time, SINCE MOVED to `vesmaro/sculta` (old URL 301-redirects; the
sync/notify workflow is active on the new location, secrets resealed 2026-12-30;
`tools/ensure_sculta_fork.py` targets the new path since card 614a0b93) —
mirrors the upstream and carries the trigger. The fork's only job is the
notify: the hub audit still reads npm (`registry.npmjs.org/sculta-3d`) as
sculta's source of truth, and sculta stays in `AUTO_LABEL_BUMP` (label-only
auto-PR).

| Piece | Location | Ships with |
|---|---|---|
| Fork-ensure tool | `tools/ensure_sculta_fork.py` (modes: default ensure, `--dry-run`, `--set-secret`, `--self-test`) | hub branch |
| Fork sync workflow | `tools/upstream-triggers/Korrnals-sculta/sync-upstream.yml` (staging; the directory name is a leftover of the pre-org-move location — the workflow itself targets `vesmaro/sculta`) | copied into the FORK as `.github/workflows/sync-upstream.yml` |
| Fork secret | `HUB_NOTIFY_TOKEN` on `vesmaro/sculta` | deploy phase (Step F3) |

### F1 — Create the fork + enable Actions (idempotent)

```bash
GH_TOKEN=<fine-grained PAT, public repos read> python3 tools/ensure_sculta_fork.py --dry-run   # read-only plan
GH_TOKEN=<same PAT> python3 tools/ensure_sculta_fork.py                                        # executes
```

Sequence (every HTTP status reported verbatim; reruns are no-ops once done):

1. `GET /repos/vesmaro/sculta` — 200 means the fork exists (skip creation);
   404 → `POST /repos/wrong-nebula/sculta/forks` (202, async) and poll the
   GET until 200 (up to 180 s, 10 s interval — override with
   `--poll-timeout` / `--poll-interval`).
2. `PUT /repos/vesmaro/sculta/actions/permissions`
   `{"enabled": true, "allowed_actions": "all"}` → 204. Without this the sync
   workflow will not run.

The token here needs no write scope on the source repo — forking a public
repo only requires authenticated identity. The same fine-grained PAT from
Step 1 (contents:write on `vesmaro/agent-plugins`) satisfies both this tool
and the notify secret.

### F2 — Upload the sync workflow to the FORK

Copy `tools/upstream-triggers/Korrnals-sculta/sync-upstream.yml` to
`vesmaro/sculta` → `.github/workflows/sync-upstream.yml` on the fork's
default branch. Two paths:

- git path: `gh repo clone vesmaro/sculta` → copy the file → commit
  (`ci: sync upstream sculta and notify hub (D10)`) → push;
- contents API path: `PUT /repos/vesmaro/sculta/contents/.github/workflows/sync-upstream.yml`
  with the base64 content (needs contents:write on the fork).

What the workflow does per run (schedule 05:30 UTC daily + manual
workflow_dispatch): reads wrong-nebula/sculta's latest release (public API) →
skips silently if the fork already carries that tag (checked BEFORE fetching
upstream refs, so upstream tags cannot false-positive) → fetches upstream →
merges `upstream/main` (ff-only, else merge commit) → pushes the fork branch →
copies the release tag onto the fork's sync state → publishes the fork
release (via `github.token`, not the PAT) → sends the `upstream-released`
`repository_dispatch` to the hub (`plugin: sculta`, upstream release URL).

Platform caveat (documented in the workflow): GitHub auto-disables scheduled
workflows after 60 days without activity — real syncs create commits (activity)
and the hub's daily 06:00 UTC sweep is the safety net (it reads npm directly).

### F3 — Set `HUB_NOTIFY_TOKEN` on the fork

- Automatic (only where PyNaCl is importable):
  `GH_TOKEN=<PAT> HUB_NOTIFY_TOKEN=<value> python3 tools/ensure_sculta_fork.py --set-secret`.
  The value is read from the environment only (never argv — /proc leak),
  sealed with the repo public key (libsodium sealed box) and
  `PUT .../actions/secrets/HUB_NOTIFY_TOKEN` (201/204).
  This tool never pip-installs anything: on machines without PyNaCl the mode
  fails loudly and points here.
- Manual UI path (primary when PyNaCl is absent): fork repo → Settings →
  Secrets and variables → Actions → New repository secret → name
  `HUB_NOTIFY_TOKEN`, value = the same fine-grained PAT as Step 1.

### F4 — Verification (fork path)

1. `vesmaro/sculta` → Actions → "Sync upstream and notify hub" → run
   workflow (workflow_dispatch). First run with a new upstream release:
   merge + tag + fork release + `repository_dispatch delivered (HTTP 204)`.
   A second run must print `fork already has tag ... — no new upstream
   release, exiting` (idempotency check).
2. Hub repo → Actions → "Upstream currency audit" (trigger
   `repository_dispatch`) — log shows the sculta row (npm lookup) and, when
   npm is ahead of the hub pin, the `[currency-drift] sculta ...` issue plus
   the `[currency-auto] sculta ...` label-only PR (AUTO_LABEL_BUMP).
3. Rollback: remove the workflow + secret from the fork; the hub's scheduled
   npm sweep continues to cover sculta either way.



## Operational notes

- The dispatch endpoint answers `204` with an empty body — the notify
  workflow fails loudly on anything else (missing secret = explicit pre-check
  error, not a silent skip).
- **Hook inventory (audited & repaired 2026-12-30):** `vesmaro/vesma` notify
  — deployed, two proven green release runs. `Korrnals/jira-tempo-mcp` /
  `Korrnals/bathys` / `Korrnals/a2a-orchestrator` — notify deployed and
  firing; jtm releases v0.11.0–v0.12.0 produced RED notify runs because the
  sealed `HUB_NOTIFY_TOKEN` was the dead old-scope token, NOT an
  "account-level" blocker — all carrier secrets are now resealed to a
  working hub-scoped token. `vesmaro/GCW` — had no workflow file at all
  (0 Actions runs ever); `notify-hub.yml` deployed to main on 2026-12-30.
  The sculta fork moved `Korrnals/sculta → vesmaro/sculta` (old URL 301s);
  "Sync upstream and notify hub" is active there and resealed.
- **Scheduled runs can be skipped or delayed** — the GitHub scheduled-runner
  backlog is not guaranteed (observed 2026-12-30: neither the 06:00Z audit
  nor the 06:30Z train started on time). When a day shows no audit run,
  re-fire it via `workflow_dispatch` (optionally scoped to one plugin) —
  that is the documented fallback of the detection chain, not an incident.
  The audit now watchdogs itself (card 614a0b93): >26h without a prior
  scheduled run opens/refreshes ONE `[schedule-sentinel] Upstream currency
  audit schedule stale` issue in the hub — that issue is the machine signal
  to re-fire; healthy days stay silent.
- Audit tool exit codes: `0` no drift, `2` drift, `3` uncertain
  (network-error / no-release / unmapped — never treated as up-to-date),
  `1` usage error. The hub job turns `3` into a red run after processing any
  drift that was still readable; drift itself stays green (the issue/PR is
  the signal).
- GitHub API calls honor `GH_TOKEN`/`GITHUB_TOKEN` for rate limits; the
  value is never printed.
- Auto-PR idempotency: an existing open PR for the branch (or a remote branch
  without an open PR) skips creation — the human decides.
- `tools/version_bump.py` is atomic: all parity files are computed and
  validated in memory before any write; the `.github/plugin/marketplace.json`
  `metadata.version` is structurally guarded (entry-scoped replacement +
  before/after assert).
- Both tools carry `--self-test` (no network); run them after any edit:
  `python3 tools/upstream_currency.py --self-test && python3 tools/version_bump.py --self-test`.

## Auto-train (ADR-0008, owner directive 2026-12-27)

Closes the loop: what the audit workflow detects, the auto-train workflow
syncs and releases. Code review and hub-side merge follow the normal release
train (ships on branch `feat/auto-train`).

### Architecture

| Piece | Location |
|---|---|
| Train driver | `tools/auto_train.py` (dry-run default; `--apply` executes) |
| Train workflow | `.github/workflows/auto-train.yml` — PRIMARY trigger: `repository_dispatch` `auto-train` `{plugin, version}` emitted by the audit on every enrolled drift (event & sweep); fallback: schedule 06:30 UTC; operator: `workflow_dispatch` |
| State (anchor + daily guard) | `tools/auto_train_state.json` — committed; `anchor_tag` = last synced upstream tag, `last_train_utc` feeds the max-1-train-per-plugin-per-24h guard |
| Decision record | `docs/adr/0008-full-auto-currency-train.md` |
| Fixture suite | `tools/tests/auto_train_selftest.py` (`python3 -I tools/tests/auto_train_selftest.py`, zero network) |

Flow per open `[currency-drift]` issue (or dispatch target):

1. **Select** job parses open drift issues / the dispatch payload; every
   plugin enrolled in the ADR-0010 catalog (class ≠ unmapped — currently
   vesma, gcw, bathys, sculta, jira-tempo-mcp, a2a-orchestrator) becomes a
   train target; any other plugin gets a notification comment (its drift
   stays manual release-train work).
2. **Train** job (matrix, max-parallel 1) runs
   `python3 tools/auto_train.py <plugin> --upstream-tag v<ver> --apply`.
   For vesma it first shallow-clones `vesmaro/vesma` by tag into
   `./upstream-vesma` (actions/checkout) and fetches the anchor tags
   shallowly (the delta audit needs `anchor..new`); the tool consumes it
   READ-ONLY via `VESMA_UPSTREAM_CLONE`.
3. The driver: delta-audits the mirrored surfaces
   (`integrations/{skills,agents,instructions}`) between the state anchor and
   the new tag → LABEL-ONLY wave (delta 0: version labels via
   `tools/version_bump.py`) or CONTENT wave (mv-only three-way port into the
   payload flavors; adapted payload files that also changed upstream are
   conflicts → the train fails loud with a manual-port list) → gates
   (validate 0 ERROR/≤2 known WARN, plugin-sync selftest, lifecycle_vscode,
   scope check M/A-only, metadata.version guard) → branch
   `auto-train/<plugin>-<ver>` → PR (adopts an existing open
   `currency-auto/...` label PR for the same change) → merge with
   `GITHUB_TOKEN` (contents: write) → annotated tag + release
   (label-only ⇒ PATCH, content ⇒ MINOR; ADR-0004 rule-3 body) → drift issue
   closed with evidence.

### Kill switch and safe modes

- `workflow_dispatch` defaults to `mode=dry-run` — a manual run prints the
  plan and writes nothing. `mode=apply` is the deliberate live switch.
- Local dry-run from a fresh hub checkout (no writes anywhere):
  `python3 tools/auto_train.py vesma` — optionally
  `--upstream-tag v6.25.1` to skip the registry audit, `--root DIR` for a
  non-cwd checkout, `VESMA_UPSTREAM_CLONE=/path/to/vesma` for the delta
  source (default: the local Project-Vesma clone; never written to).
- Disable the schedule (or revert ADR-0008) to return the loop to the manual
  SEAM discipline.

### Failure playbook

- Daily-guard block in apply mode is NOT a failure (hook-first, 2026-12-30):
  the driver exits GREEN as `TrainDeferred`, comments the drift issue with
  `DEFERRED, retry after <last_train+24h>`, and the next upstream release
  event or the daily sweep re-trains automatically. No branch, no PR, no
  red run.
- ANY red gate or step failure before merge: the train branch is deleted
  (local + remote, closing the PR), the drift issue gets
  `::error::auto-train failed: <gate>` and STAYS OPEN, exit non-zero. Start
  here: read the comment, fix the cause, re-run.
- Failure AFTER a successful merge (tag/release legs): the tree is already on
  main; the issue comment names the exact leg. Cut the missing release object
  manually per ADR-0004 — do not re-run `--apply` blindly (the daily guard
  will refuse it anyway; `--force` overrides the guard once you understand
  the state).
- A train that fails with `manual port required` lists payload-adapted files
  that changed upstream: port them by hand (the three-way base is the
  payload file's `<!-- vesma-integration: v... -->` marker, or the state
  anchor), then re-run.
- State file corrupt/unexpected: it is committed — inspect its history;
  `anchor_tag` must always be a real upstream tag.
