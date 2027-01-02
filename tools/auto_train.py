#!/usr/bin/env python3
"""auto-train — one-shot detection→sync→release train driver for a hub plugin
(owner directive 2026-12-27; decision record ADR-0008).

    python3 tools/auto_train.py <plugin> [--upstream-tag vX.Y.Z] [--apply]
                                [--root DIR] [--force]

DRY-RUN IS THE DEFAULT: without --apply the tool prints the full train plan
and writes nothing (no branch, no files, no state, no GitHub calls).

Wave model (per ADR-0008):
  LABEL-ONLY  upstream delta on the mirrored surfaces is empty → bump the
              version labels via tools/version_bump.py, PR, merge, hub PATCH
              release, close the drift issue.
  CONTENT     delta > 0 → mv-only port of the changed surface files into the
              payload flavors, bump, PR, merge, hub MINOR release, close the
              drift issue. Upstream deletions are NEVER propagated (mv-only:
              no removals of foreign / flavor-specific files).

Mirrored-surface mapping (plugin `vesma`; upstream paths are relative to the
upstream clone root, payload paths to the hub repo root):

  integrations/skills/<n>.md      → plugins/vesma/<flavor>/skills/<n>/SKILL.md
                                    for every flavor carrying that skill dir;
                                    a brand-new skill lands in ALL flavors
                                    {vscode,zcode,hermes,pi,qwen}
  integrations/agents/<n>.md      → plugins/vesma/zcode/agents/<n>.md
                                    (tools grammar: mcp__vesma__ →
                                    mcp__plugin_vesma_vesma__)
                                  + plugins/vesma/vscode/com.github.copilot/
                                    agents/<n>.agent.md (tools grammar:
                                    mcp__vesma__ → vesma/)
  integrations/instructions/<n>   → plugins/vesma/vscode/com.github.copilot/
                                    rules/<n> (stamped
                                    <!-- vesma-integration: v<tag> --> after
                                    the frontmatter, matching the shipped set)

Because the payload mirrors are ADAPTED (tool grammars, markers, deliberate
text deltas), a blind upstream→payload copy would regress local adaptations.
The content wave therefore ports three-way, per file:

  merge base  = the `<!-- vesma-integration: v... -->` marker version in the
                payload file when present, else the state-file anchor tag.
  payload == transform(upstream@base) → safe forward-port: overwrite with
                transform(upstream@new).
  payload missing                   → ADD (new file, always safe).
  anything else                     → CONFLICT: the file is payload-adapted
                AND changed upstream — NEVER overwritten. Any conflict fails
                the train loudly (manual port list) before any commit.

Anchoring for the delta audit (tools/auto_train_state.json, committed):
  1. state file   plugins.<plugin>.anchor_tag (the last synced upstream tag);
  2. fallback     the newest `vesma-integration:` marker version across the
                    payload mirrors (basis reported honestly);
  3. last resort  tree-vs-payload file-hash compare over the mirrored
                    surfaces — adaptation-sensitive, so every divergent file
                    is reported as a conflict candidate and the train fails
                    loud rather than guessing (basis reported honestly).

Catalog policy (ADR-0010): EVERY hub plugin declares its class in PLUGINS —
`surface-mapped` (vesma: git-path mirror; gcw: BUILD-BASED mirror of GCW's
own bundle — see the gcw section; bathys: verbatim mirror of the upstream
agents/ carriers), `label-only` (sculta + a2a-orchestrator: parity label;
jira-tempo-mcp: engine-PIN sync) or `unmapped` (google-workspace: closed
refusal with a machine-readable reason — no carrier repo exists). An
undeclared plugin fails loud as a hub defect; an unmapped one answers with
its reason. Content refresh beyond a plugin's map (e.g. jira hub-adapted
agents) stays a manual port: its drift issue is the signal.

Gcw mirror mapping (ADR-0010, owner directive 2026-12-29 «хаб должен
обновляться всегда»). Upstream repo is the PUBLIC MIRROR `vesmaro/GCW`
(release tags; the private working org is never a CI source). The delta
audit is BUILD-BASED: GCW's own VS Code plugin builder
(integrations/vscode-plugin/build.sh) is run against a `git archive`
materialization of BOTH the anchor tag and the new tag (upstream clone
stays read-only — archive/show/diff only), and the dist payload is diffed:

  bundle/agents/<n>.md        → plugins/gcw/vscode/com.github.copilot/agents/
                                  <n>.agent.md (rename, verbatim bytes)
                                + vscode/plugins/gcw/agents/<n>.md (wrapper)
  bundle/skills/<stem>/...    → plugins/gcw/vscode/skills/<stem>/... — EXCEPT
                                  the prompt-derived slash skills (stems of
                                  plugins/*/prompts/*.prompt.md), which the
                                  payload omits by design; the wrapper mirror
                                  receives the full dist set.
  bundle/LICENSE              → payload + wrapper LICENSE (verbatim)
  bundle/docs/… bundle/assets/→ wrapper docs/assets (payload ships none)
  <root>/instructions/<f>     → payload com.github.copilot/rules/<f> +
                                  wrapper rules/<f> (direct copy, roots:
                                  instructions/ and plugins/*/instructions/;
                                  the hub-curated not-shipped set never
                                  ADD-rides a train)

The bundle's generated manifests/READMEs (plugin.json, marketplace index,
README pair) are NOT mirrored — hub manifests are hub-authored; only the
version LABELS move, via tools/version_bump.py. metadata.version in
.github/plugin/marketplace.json is the gcw LOCKSTEP field (validate.py
provenance gate): a gcw train syncs it to the new label in the same commit;
trains of every other plugin still never touch it.

Automation boundary (ADR-0010): the zcode flavor (plugins/gcw/zcode/**) is
NOT build-portable — install_zcode.py emits a profile deployment (its own
frontmatter policy + a machine-path provenance header), not a hub bundle.
A gcw content wave lists the affected upstream sources under
plugins/gcw/zcode as a MANUAL-PORT advisory; the train never writes that
tree. The wrapper mirror (ADR-0005 parity) IS written by the train.

Hard guards:
  - metadata.version (`.github/plugin/marketplace.json`) is NEVER touched by
    a vesma/sculta train — asserted unchanged before any commit; for the gcw
    build class it is the LOCKSTEP field of the gcw label (validate.py
    provenance gate) and the train syncs it to the new version in the same
    commit, asserting the pre-train lockstep held (ADR-0010 §3);
  - scope gate: the worktree delta must be M/A only, within the plugin's
    version-label rows + (content wave) mirrored payload surfaces;
  - max one train per plugin per 24h (state file; --force is the operator
    override);
  - mcp-config.json, other plugins' payloads and secrets are outside the
    allowed prefixes by construction and cannot be touched.

Rollback (apply mode): ANY red gate or failed step before the merge → the
train branch is deleted (local + remote, which closes any PR), the drift
issue gets a `::error::auto-train failed: <gate>` comment, exit non-zero.
Failures BEFORE branch creation have no branch to roll back — the driver
still comments `::error::auto-train failed: <reason>` on the drift issue
(nothing to clean, the worktree is left exactly as it was) — and dry-run
keeps its no-GitHub-writes contract (stderr only). Failures AFTER a
successful merge leave the tree on main (honest partial state, reported on
the issue and to the caller — never silently swallowed). The workflow adds
the last net: its `if: failure()` step names the exact failed step/gate for
failures that hit before the tool even started (checkout, deps, the tag
clones — ADR-0008 §7, card 6686bf1b) via resolve_failed_gate() /
build_early_failure_body(), deduplicated against the tool's own comment by
should_comment_early_failure().

GitHub interactions run through the `gh` CLI (GH_TOKEN in CI). The upstream
clone is READ-ONLY here (git diff/show/archive/rev-parse only) — locally
point <PLUGIN>_UPSTREAM_CLONE (VESMA_UPSTREAM_CLONE, GCW_UPSTREAM_CLONE) at
a checkout; in CI the workflow shallow-clones the enrolled repo
(vesmaro/vesma, vesmaro/GCW — public mirrors) by tag. The default clone
paths are foreign worktrees — never hardcoded outside this module.

Self-test: tools/tests/auto_train_selftest.py (synthetic fixture, zero
network; gate and gh boundaries are injected).
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import sys

EXIT_OK = 0
EXIT_FAILURE = 1

STATE_REL = os.path.join("tools", "auto_train_state.json")

# Default upstream clones — override with <PLUGIN>_UPSTREAM_CLONE envs.
# Both are used READ-ONLY (git diff/show/archive/rev-parse; ADR-0008 §4,
# ADR-0010 §2 — the gcw bundle builds happen on a git-archive
# materialization in a temp dir, never inside the clone).
DEFAULT_UPSTREAM_CLONE = "/var/home/abyss/LABs/Projects/Project-Vesma/vesma"
DEFAULT_GCW_CLONE = "/var/home/abyss/LABs/Projects/GCW"

# Upstream repo paths that count as mirrored surfaces (vesma delta audit).
UPSTREAM_SURFACE_ROOTS = (
    "integrations/skills",
    "integrations/agents",
    "integrations/instructions",
)

# Payload flavors that receive skill ports (vesma).
PAYLOAD_FLAVORS = ("vscode", "zcode", "hermes", "pi", "qwen")

MARKER_RE = re.compile(r"<!--\s*vesma-integration:\s*v?([\w.\-+]+)\s*-->")

# CATALOG POLICY (ADR-0010, owner directive 2026-12-29 «не хочу тебя каждый
# раз пинать по каждому плагину»): EVERY hub plugin declares its enrollment
# class here — `surface-mapped` (content mirrors upstream via a reviewed map),
# `label-only` (the engine comes from a registry/tag; no hub-mirrored content
# surfaces) or `unmapped` (explicit closed refusal with a reason — automation
# is structurally impossible today; the entry is the decision, not a gap).
# A plugin missing from this table is a hub defect: tools/validate.py errors
# when a marketplace plugin has no auto-train state row, and both
# auto_train.py and the workflow's select refuse an undeclared plugin.
# Keys:
#   class            surface-mapped | label-only | unmapped
#   repo             upstream GitHub repo (CI shallow-clone source; None for
#                    unmapped/label-only without surfaces)
#   clone_env / clone_default  read-only upstream clone resolution
#   surface_roots    git-level roots of the mirrored carrier surfaces
#   marker_re        payload integration marker (None = markers absent →
#                    the state anchor is mandatory for this plugin)
#   delta            delta-audit mode: "git" (surface paths) or "build"
#                    (upstream's own bundle rebuilt at both tags)
#   label_mode       label-only: "parity" (hub label = upstream version) or
#                    "engine-pin" (hub label is decoupled carrier numbering;
#                    the train syncs the launcher PIN and re-locks the label)
#   lockstep_metadata .github/plugin/marketplace.json metadata.version is
#                    THIS plugin's label (validate.py provenance gate) — a
#                    train syncs it; every other train must not move it
PLUGINS = {
    "vesma": {
        "class": "surface-mapped",
        "repo": "vesmaro/vesma",
        "clone_env": "VESMA_UPSTREAM_CLONE",
        "clone_default": DEFAULT_UPSTREAM_CLONE,
        "surface_roots": UPSTREAM_SURFACE_ROOTS,
        "marker_re": MARKER_RE,
        "delta": "git",
        "lockstep_metadata": False,
    },
    "gcw": {
        # surface-mapped, BUILD-BASED mapping (ADR-0010 §3): the hub mirrors
        # the output of GCW's own VS Code bundler, not upstream source paths.
        "class": "surface-mapped",
        "repo": "vesmaro/GCW",
        "clone_env": "GCW_UPSTREAM_CLONE",
        "clone_default": DEFAULT_GCW_CLONE,
        "surface_roots": ("instructions", "plugins"),
        "marker_re": None,
        "delta": "build",
        "lockstep_metadata": True,
        # dist/plugins/gcw subset that mirrors into hub trees; the rest of
        # the bundle (plugin.json, README pair, marketplace index) is
        # hub-authored and label-bumped instead.
        "bundle_scope": ("agents", "skills", "docs", "assets", "LICENSE"),
        # Hub-curated rules that intentionally never ship (commit 914495e);
        # a train skips their rows instead of ADD-ing them back.
        "rules_not_shipped": frozenset({
            "cascade-fullproject.instructions.md",
            "inter-session-communication.instructions.md",
            "secrets-in-text.instructions.md",
        }),
        # zcode flavor = manual-port boundary (ADR-0010 §4): upstream roots
        # whose changes are listed as an advisory; never auto-ported.
        "advisory_roots": ("agents", "skills", "instructions", "plugins",
                           "integrations/zcode"),
        "advisory_note": ("zcode flavor = manual-port boundary (ADR-0010 §4): {n} "
                          "upstream source change(s), the train writes NO plugins/gcw/zcode/**"),
    },
    "bathys": {
        # surface-mapped, git class: the hub verbatim-mirrors the upstream
        # agents/ carriers (verified byte-exact at v0.15.0: vscode agent +
        # wrapper agent == payload agent == upstream; skills identical in
        # all three carrier trees). zcode/agents/*.md is hub-grammatically
        # ADAPTED (adds the mcp__plugin_bathys_bathys__* tools line) — it is
        # a manual-port advisory, never auto-written.
        "class": "surface-mapped",
        "repo": "Korrnals/bathys",
        "clone_env": "BATHYS_UPSTREAM_CLONE",
        "clone_default": "/var/home/abyss/LABs/MCP/deepreserch",
        "surface_roots": ("agents",),
        "marker_re": None,
        "delta": "git",
        "label_mode": "parity",
        "lockstep_metadata": False,
        # hub-curated upstream files that intentionally never ship:
        "not_shipped": frozenset({
            "agents/skills/bathys-find-docs/SKILL.md",
            "agents/HARNESS-DROPIN.md",
        }),
        # zcode/agents/*.md carries the hub-side MCP-grammar adaptation —
        # advisory only, the train never writes it.
        "zcode_boundary": True,
        "advisory_note": ("zcode agents = manual-port boundary (ADR-0010 §5): {n} "
                          "changed upstream agent(s), the train writes NO "
                          "plugins/bathys/zcode/agents/** (hub-grammatical copy)"),
    },
    "jira-tempo-mcp": {
        # label-only, engine-pin mode: the engine is a PyPI package pinned in
        # the plugin launchers (run.sh x6 — the five channel instances + the
        # vscode tree mirror, all must move together or validate's
        # mirror-parity gate counts a third WARN); the hub's agent/skill payloads
        # are hub-authored adaptations of the upstream integration carriers
        # (verified divergent at v0.10.2 — 24-vs-25-tool policy wording,
        # rewritten zcode agent). Content refresh = manual port; the drift
        # issue stays its signal. Hub label numbering is DELIBERATELY ahead
        # (0.10.8 vs PyPI 0.10.1 — hotfix precedent); an engine-pin train
        # syncs the PIN and re-locks the label to the upstream version.
        "class": "label-only",
        "label_mode": "engine-pin",
        "repo": "Korrnals/jira-tempo-mcp",
        "pin_files": (
            "plugins/jira-tempo-mcp/vscode/mcp/run.sh",
            "plugins/jira-tempo-mcp/zcode/mcp/run.sh",
            "plugins/jira-tempo-mcp/pi/mcp/run.sh",
            "plugins/jira-tempo-mcp/hermes/mcp/run.sh",
            "plugins/jira-tempo-mcp/qwen/mcp/run.sh",
            "vscode/plugins/jira-tempo-mcp/mcp/run.sh",
        ),
        "pin_re": re.compile(r'PIN="(?P<ver>[\d][\w.\-+]*)"'),
        "clone_env": None,
        "clone_default": None,
        "lockstep_metadata": False,
    },
    "a2a-orchestrator": {
        # label-only, parity: the upstream repo ships NO plugin carriers
        # (src/tests/docs only — verified 2026-12-29); the whole hub payload
        # (launchers, bridge, manifests) is hub-authored. The engine is
        # unpinned (`python -m a2a_orchestrator` from the operator env), so
        # an upstream tag means: hub label follows, content has nothing to
        # port. Hub patch numbering rides ahead between trains (1.2.5 vs
        # v1.2.0) — the next upstream tag above the label re-locks parity.
        "class": "label-only",
        "label_mode": "parity",
        "repo": "Korrnals/a2a-orchestrator",
        "clone_env": None,
        "clone_default": None,
        "lockstep_metadata": False,
    },
    "sculta": {
        # label-only, parity: unpinned npx engine (ADR-0008 §3); a content
        # delta cannot be detected or ported — the vendor package is the
        # 3d artifact; the label IS the currency signal.
        "class": "label-only",
        "label_mode": "parity",
        "repo": None,  # npm registry is the source (tools/upstream_currency.py)
        "clone_env": None,
        "clone_default": None,
        "lockstep_metadata": False,
    },
    "google-workspace": {
        # unmapped = a CLOSED decision with a machine-readable reason, not a
        # TODO. The engine is Google's hosted remote MCP server: no carrier
        # repo exists, versions are Google's own (always-latest), the audit
        # SKIPS it (tools/upstream_currency.py SKIPPED_PLUGINS) so drift
        # issues never open for it. If Google ever publishes a versioned
        # artifact with content surfaces, re-classify via a catalog PR.
        "class": "unmapped",
        "reason": "no carrier repository: Google-hosted remote MCP is versionless from the hub's side (always-latest); the currency audit skips this plugin by design",
        "to_automate": "a Google-side versioned artifact (pinned client lib or release notes feed) that the audit could resolve; until then any manual change here trains as a normal hub slice",
        "clone_env": None,
        "clone_default": None,
        "lockstep_metadata": False,
    },
}

# Back-compat view: the trainable subset (unmapped plugins are DECLARED
# refusals, not enrollments — auto_train answers them with the reason).
ENROLLED = {p: d["class"] for p, d in PLUGINS.items() if d["class"] != "unmapped"}


def cfg_for(plugin):
    return PLUGINS[plugin]

# Upstream tags carry the v prefix; registry versions do not.
TAG_PREFIX = "v"


class TrainError(Exception):
    """Loud train failure — the message goes to the report and the issue."""


class RedGate(TrainError):
    """A gate failed — triggers branch rollback + issue comment."""


# ---------------------------------------------------------------------------
# Subprocess boundaries (injection points for the self-test)
# ---------------------------------------------------------------------------


def run_cmd(argv, cwd=None, check=True):
    """Run a command, capture output. Returns CompletedProcess."""
    result = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise TrainError(
            f"command failed (rc={result.returncode}): {' '.join(argv)}\n"
            f"stdout: {result.stdout[-2000:]}\nstderr: {result.stderr[-2000:]}"
        )
    return result


def run_git(root, *args, check=True):
    return run_cmd(["git", "-C", root, *args], check=check)


def run_gh(*args, check=True):
    """GitHub CLI boundary (GH_TOKEN comes from the environment)."""
    return run_cmd(["gh", *args], check=check)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def tag_for(version):
    """'6.25.1' → 'v6.25.1' (already-prefixed input passes through)."""
    text = (version or "").strip()
    return text if text.startswith(TAG_PREFIX) else TAG_PREFIX + text


def version_from_tag(tag):
    return tag[1:] if tag.startswith(TAG_PREFIX) else tag


def read_text(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def write_text(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)


# ---------------------------------------------------------------------------
# State file (committed anchor + daily guard)
# ---------------------------------------------------------------------------


def load_state(root):
    path = os.path.join(root, STATE_REL)
    if not os.path.isfile(path):
        return {"schema": 1, "plugins": {}}
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        raise TrainError(f"state file {STATE_REL} is not valid JSON: {exc}")


def save_state(root, state):
    write_text(os.path.join(root, STATE_REL), json.dumps(state, indent=2, ensure_ascii=False) + "\n")


def plugin_state(state, plugin):
    return state.get("plugins", {}).get(plugin) or {}


def daily_guard(plugin_state_row, force):
    """True when the 24h guard blocks a new train for this plugin."""
    last = plugin_state_row.get("last_train_utc")
    if not last:
        return False
    try:
        when = datetime.datetime.fromisoformat(last)
    except ValueError:
        return False
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    elapsed = datetime.datetime.now(datetime.timezone.utc) - when
    if elapsed < datetime.timedelta(hours=24):
        if force:
            print(f"  guard: last train {last} is <24h old — OVERRIDDEN by --force")
            return False
        return True
    return False


# ---------------------------------------------------------------------------
# Step A — versions
# ---------------------------------------------------------------------------


def hub_label(root, plugin):
    """The hub version label from plugins/<p>/vscode/plugin.json (Step A)."""
    path = os.path.join(root, "plugins", plugin, "vscode", "plugin.json")
    if not os.path.isfile(path):
        raise TrainError(f"payload manifest not found: {path}")
    data = json.loads(read_text(path))
    label = data.get("version")
    if not label:
        raise TrainError(f"{path} has no version field")
    return label


def upstream_from_audit(root, plugin):
    """Run the currency audit for one plugin; returns (version, source).

    Network-dependent (npm/PyPI/GitHub). Exit codes follow
    tools/upstream_currency.py: 2 = drift, 0 = clean, 3 = uncertain.
    """
    result = run_cmd(
        [sys.executable, "tools/upstream_currency.py", "check", plugin, "--json"],
        cwd=root,
        check=False,
    )
    try:
        rows = json.loads(result.stdout)["results"]
    except (json.JSONDecodeError, KeyError, IndexError):
        raise TrainError(
            f"audit output not parseable (rc={result.returncode}): {result.stderr[-500:]}"
        )
    if not rows:
        raise TrainError("audit returned no rows")
    row = rows[0]
    status = row.get("status")
    version = row.get("upstream_version")
    source = row.get("source") or "audit"
    if not version or status in ("network-error", "unmapped", "no-release"):
        # Uncertain audit — never a train signal; report honestly and take
        # the explicit no-train path (exit 0, clearly worded): an
        # infrastructure blip must not be dressed up as a train stopper.
        raise TrainUncertain(f"audit uncertain for {plugin}: status={status} ({row.get('detail') or ''})")
    if status == "hub-ahead":
        raise TrainUncertain(f"hub is ahead of upstream ({row['hub_version']} > {version}) — no train")
    if status == "up-to-date":
        raise TrainUncertain(f"no drift: hub {row['hub_version']} == upstream {version} — no train")
    if status != "drift":
        raise TrainUncertain(f"unexpected audit status {status!r} — no train")
    return version, source


class TrainUncertain(TrainError):
    """Audit says no train (clean / hub-ahead / uncertain) — exit 0 path."""


class TrainDeferred(TrainUncertain):
    """Daily guard blocks an apply train — exit 0 path with an issue trail.

    Owner directive 2026-12-30 (hook-first freshness): freshness must not
    depend on the clock being right at a scheduled moment. A guard-blocked
    train is therefore a GREEN deferral, never a red run: the next upstream
    release event or the daily sweep re-trains automatically."""


# ---------------------------------------------------------------------------
# Anchor resolution (state > markers > tree compare)
# ---------------------------------------------------------------------------


def payload_surface_files(root, plugin):
    """All payload files under the plugin's mirrored surfaces."""
    hits = []
    if plugin == "gcw":  # ADR-0010: the two mirrored hub trees (wrapper parity)
        for base_rel in ("plugins/gcw/vscode", "vscode/plugins/gcw"):
            base = os.path.join(root, *base_rel.split("/"))
            for dirpath, _dirnames, filenames in os.walk(base):
                for name in filenames:
                    hits.append(os.path.relpath(os.path.join(dirpath, name), root))
        return sorted(hits)
    base = os.path.join(root, "plugins", plugin)
    for flavor in PAYLOAD_FLAVORS:
        for sub in ("skills", "agents", "mcp"):
            walk = os.path.join(base, flavor, sub)
            for dirpath, _dirnames, filenames in os.walk(walk):
                for name in filenames:
                    hits.append(os.path.relpath(os.path.join(dirpath, name), root))
    copilot = os.path.join(base, "vscode", "com.github.copilot")
    if os.path.isdir(copilot):
        for dirpath, _dirnames, filenames in os.walk(copilot):
            for name in filenames:
                hits.append(os.path.relpath(os.path.join(dirpath, name), root))
    return sorted(hits)


def marker_anchor(root, plugin):
    """Newest vesma-integration marker version across the payload mirrors."""
    if cfg_for(plugin).get("marker_re") is None:
        return None  # markers absent by design (gcw mirrors carry none, ADR-0010)
    best = None
    for rel in payload_surface_files(root, plugin):
        try:
            content = read_text(os.path.join(root, rel))
        except (OSError, UnicodeDecodeError):
            continue
        for match in MARKER_RE.finditer(content):
            version = match.group(1)
            if best is None or _version_key(version) > _version_key(best):
                best = version
    return tag_for(best) if best else None


def _version_key(text):
    parts = re.split(r"[.\-+]", text)
    return tuple(int(p) if p.isdigit() else p for p in parts)


def upstream_tag_exists(clone, tag):
    result = run_cmd(["git", "-C", clone, "rev-parse", "-q", "--verify", f"{tag}^{{commit}}"], check=False)
    return result.returncode == 0


def resolve_anchor(root, plugin, state_row, clone):
    """Returns (anchor_tag_or_None, basis_string)."""
    anchor = state_row.get("anchor_tag")
    if anchor:
        return anchor, "state file tools/auto_train_state.json"
    inferred = marker_anchor(root, plugin)
    if inferred and upstream_tag_exists(clone, inferred):
        return inferred, f"inferred from payload vesma-integration markers (newest = {inferred})"
    if inferred:
        print(f"  anchor: marker version {inferred} not found in the upstream clone — ignoring")
    return None, "NO ANCHOR (tree-vs-payload compare; adaptation-sensitive)"


# ---------------------------------------------------------------------------
# Step B — upstream delta audit
# ---------------------------------------------------------------------------


def delta_audit(clone, anchor_tag, new_tag, plugin="vesma", roots=None):
    """git diff --name-status anchor..new on the upstream surface roots.

    Returns a list of dicts {status, path}. Raises when the tags are absent.
    """
    for tag in (anchor_tag, new_tag):
        if not upstream_tag_exists(clone, tag):
            raise TrainError(
                f"upstream clone lacks tag {tag} — fetch it or point "
                f"{cfg_for(plugin)['clone_env']} at a fresh checkout"
            )
    result = run_cmd(
        ["git", "-C", clone, "diff", "--name-status", "--no-renames", f"{anchor_tag}..{new_tag}",
         "--", *(roots or cfg_for(plugin)["surface_roots"])]
    )
    rows = []
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        status, path = line.split("\t", 1)
        rows.append({"status": status.strip(), "path": path.strip()})
    return rows


# ---------------------------------------------------------------------------
# Gcw build-based surfaces (ADR-0010)
# ---------------------------------------------------------------------------


def build_bundle(clone, tag, workdir):
    """Materialize upstream `tag` with `git archive` (the clone itself is
    never written) and run GCW's OWN VS Code plugin builder against it.
    Returns {relpath: text} of the mirrored bundle scope under
    plugins/gcw/ of the dist output. The builder is the product's trusted
    generator (integrations/vscode-plugin/build.sh) — this tool invents no
    generator of its own (ADR-0010 §2)."""
    cfg = cfg_for("gcw")
    src = os.path.join(workdir, f"src-{tag}")
    out = os.path.join(workdir, f"dist-{tag}")
    os.makedirs(src, exist_ok=True)
    archive = subprocess.run(["git", "-C", clone, "archive", "--format=tar", tag],
                             capture_output=True)
    if archive.returncode != 0:
        raise TrainError(f"git archive {tag} failed: {archive.stderr[-400:]}")
    extract = subprocess.run(["tar", "-x", "-C", src], input=archive.stdout)
    if extract.returncode != 0:
        raise TrainError(f"materializing {tag} into {src} failed (rc={extract.returncode})")
    env = dict(os.environ, GCW_SRC=src, GCW_PLUGIN_OUT=out)
    result = subprocess.run(["bash", os.path.join(src, "integrations", "vscode-plugin", "build.sh")],
                            capture_output=True, text=True, env=env, cwd=src,
                            )
    if result.returncode != 0:
        raise TrainError(
            f"GCW bundle build failed for {tag} (rc={result.returncode}): "
            f"{(result.stdout + result.stderr)[-800:]}")
    base = os.path.join(out, "plugins", "gcw")
    bundle = {}
    for entry in cfg["bundle_scope"]:
        target = os.path.join(base, entry)
        if os.path.isfile(target):
            bundle[entry] = bundle_read(target)
        elif os.path.isdir(target):
            for dirpath, _dirnames, filenames in os.walk(target):
                for name in filenames:
                    abs_path = os.path.join(dirpath, name)
                    bundle[os.path.relpath(abs_path, base).replace(os.sep, "/")] = \
                        bundle_read(abs_path)
    return bundle


BINARY_PREFIX = "sha256:"


def bundle_read(abs_path):
    """Text content, or a digest sentinel for binary files: a changed binary
    never auto-rides the port (the mv-only writer is text); it surfaces as a
    manual-port conflict instead. Unchanged binaries diff clean and stay
    untouched (ADR-0010 §5)."""
    with open(abs_path, "rb") as fh:
        raw = fh.read()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return BINARY_PREFIX + hashlib.sha256(raw).hexdigest()


def bundle_delta(anchor_bundle, new_bundle):
    """Diff two built bundles → delta rows on the 'bundle/' namespace."""
    rows = []
    for rel in sorted(set(anchor_bundle) | set(new_bundle)):
        if rel not in anchor_bundle:
            rows.append({"status": "A", "path": f"bundle/{rel}"})
        elif rel not in new_bundle:
            rows.append({"status": "D", "path": f"bundle/{rel}"})
        elif anchor_bundle[rel] != new_bundle[rel]:
            rows.append({"status": "M", "path": f"bundle/{rel}"})
    return rows


def prompt_stems(clone, tag):
    """Stems of upstream plugins/*/prompts/*.prompt.md — the dist
    slash-skill dirs; the payload flavor omits them (wrapper keeps them)."""
    result = run_cmd(["git", "-C", clone, "ls-tree", "-r", "--name-only", tag, "--", "plugins"])
    return {os.path.basename(line)[: -len(".prompt.md")]
            for line in result.stdout.splitlines() if line.endswith(".prompt.md")}


def is_rules_carrier(path):
    """instructions/<f> or plugins/<dept>/instructions/<f>."""
    parts = path.split("/")
    return parts[0] == "instructions" or (len(parts) > 2 and parts[2] == "instructions")


def gcw_delta_audit(root, plugin, clone, anchor_tag, new_tag, workdir):
    """ADR-0010 delta for gcw: built-bundle diff + rules-carrier git diff.

    Returns (rows, bundles, slash_stems, curated_notes). Curated not-shipped
    rules rows are removed (with a note); a bundle build for the anchor tag
    is always produced here — the three-way base needs it."""
    cfg = cfg_for(plugin)
    new_bundle = build_bundle(clone, new_tag, workdir)
    anchor_bundle = build_bundle(clone, anchor_tag, workdir)
    rows = bundle_delta(anchor_bundle, new_bundle)
    curated_notes = []
    for row in delta_audit(clone, anchor_tag, new_tag, plugin):
        if not is_rules_carrier(row["path"]):
            continue  # source-only change: no hub surface effect (bundle diff covers outputs)
        name = os.path.basename(row["path"])
        if name in cfg["rules_not_shipped"]:
            curated_notes.append(f"{row['status']} {row['path']} (hub-curated not-shipped — skipped)")
            continue
        rows.append(row)
    return rows, {"base": anchor_bundle, "new": new_bundle}, prompt_stems(clone, new_tag), curated_notes


def tree_compare_conflicts(root, plugin, clone, new_tag):
    """No-anchor fallback: hash upstream@new surface files vs payload mirrors.

    Every file that exists BOTH upstream and in the payload and differs is a
    conflict candidate (the payload is adapted, so a diff is expected even
    with zero real drift) — the caller fails loud with the manual list.
    """
    suspects = []
    for row in UPSTREAM_SURFACE_ROOTS:
        result = run_cmd(["git", "-C", clone, "ls-tree", "-r", "--name-only", new_tag, row])
        for upstream_path in result.stdout.splitlines():
            upstream_content = run_cmd(
                ["git", "-C", clone, "show", f"{new_tag}:{upstream_path}"]
            ).stdout
            name = os.path.basename(upstream_path)
            base = os.path.splitext(name)[0]
            candidates = [
                rel for rel in payload_surface_files(root, plugin)
                if os.path.basename(rel).split(".")[0] == base
                or os.path.basename(rel) == name
                or os.path.basename(rel) == f"{base}.md"
            ]
            if not candidates:
                continue  # hub-authored file with no upstream counterpart
            payload_content = read_text(os.path.join(root, candidates[0]))
            if payload_content != upstream_content:
                suspects.append(upstream_path)
    return suspects


# ---------------------------------------------------------------------------
# Surface transforms (upstream bytes → payload flavor bytes)
# ---------------------------------------------------------------------------

ZCODE_MCP_PREFIX = "mcp__plugin_vesma_vesma__"
COPILOT_MCP_PREFIX = "vesma/"


def t_identity(text, tag):
    return text


def t_zcode_agent(text, tag):
    return text.replace("mcp__vesma__", ZCODE_MCP_PREFIX)


def t_copilot_agent(text, tag):
    return text.replace("mcp__vesma__", COPILOT_MCP_PREFIX)


def t_rules(text, tag):
    """Copy + (re)stamp the vesma-integration marker after the frontmatter."""
    marker = f"<!-- vesma-integration: {tag} -->"
    text = MARKER_RE.sub("", text)
    match = re.match(r"^(---\n.*?\n---\n)", text, re.S)
    if match:
        return match.group(1) + "\n" + marker + "\n" + text[match.end():].lstrip("\n")
    return marker + "\n" + text


def map_upstream_path(root, plugin, upstream_path):
    """Upstream surface path → [(payload_relpath, transform, kind)]."""
    name = os.path.basename(upstream_path)
    base = os.path.join("plugins", plugin)
    if upstream_path.startswith("integrations/skills/"):
        stem = os.path.splitext(name)[0]
        existing = []
        for flavor in PAYLOAD_FLAVORS:
            rel = os.path.join(base, flavor, "skills", stem, "SKILL.md")
            if os.path.isfile(os.path.join(root, rel)):
                existing.append((rel, t_identity, "M"))
        if existing:
            return existing
        # brand-new skill: land in every flavor
        return [(os.path.join(base, f, "skills", stem, "SKILL.md"), t_identity, "A") for f in PAYLOAD_FLAVORS]
    if upstream_path.startswith("integrations/agents/"):
        return [
            (os.path.join(base, "zcode", "agents", name), t_zcode_agent, None),
            (os.path.join(base, "vscode", "com.github.copilot", "agents",
                          stem_of(name) + ".agent.md"), t_copilot_agent, None),
        ]
    if upstream_path.startswith("integrations/instructions/"):
        return [
            (os.path.join(base, "vscode", "com.github.copilot", "rules", name), t_rules, None),
        ]
    return []  # unmapped upstream surface file


def stem_of(name):
    return os.path.splitext(name)[0]


def map_upstream_path_gcw(root, plugin, upstream_path, slash_stems):
    """GCW mirror map (ADR-0010): built-bundle row / rules-carrier row →
    [(payload rel, wrapper rel)] hub targets. All transforms are identity —
    the hub mirrors dist bytes verbatim (verified at v0.56.1: 51/51 agents,
    127/127 payload skills, 136/136 wrapper skills, 33/33 shared rules)."""
    payload = os.path.join("plugins", plugin, "vscode")
    wrapper = os.path.join("vscode", "plugins", plugin)
    if upstream_path.startswith("bundle/"):
        rel = upstream_path[len("bundle/"):]
        if rel.startswith("agents/"):
            name = stem_of(rel[len("agents/"):])
            return [os.path.join(payload, "com.github.copilot", "agents", f"{name}.agent.md"),
                    os.path.join(wrapper, "agents", f"{name}.md")]
        if rel.startswith("skills/"):
            targets = [os.path.join(wrapper, rel)]
            stem = rel[len("skills/"):].split("/")[0]
            if stem not in slash_stems:  # payload omits prompt-derived slash skills
                targets.insert(0, os.path.join(payload, rel))
            return targets
        if rel == "LICENSE":
            return [os.path.join(payload, "LICENSE"), os.path.join(wrapper, "LICENSE")]
        if rel.startswith(("docs/", "assets/")):
            return [os.path.join(wrapper, rel)]  # payload ships no docs/assets
        return []  # generated manifest/README pair — hub-authored, out of mirror scope
    if is_rules_carrier(upstream_path):
        name = os.path.basename(upstream_path)
        return [os.path.join(payload, "com.github.copilot", "rules", name),
                os.path.join(wrapper, "com.github.copilot", "rules", name)]
    return []


def map_upstream_path_bathys(root, plugin, upstream_path):
    """bathys mirror map (ADR-0010 §5): upstream agents/ carriers → hub.
    Agent rows go to the payload Copilot instance (rename) + the wrapper
    mirror (both verified byte-identical to upstream at v0.15.0); skill rows
    go to all three carriers (payload vscode, payload zcode, wrapper — all
    three identical to upstream; the zcode agents dir is the boundary and
    never appears here)."""
    payload = "plugins/bathys/vscode"
    zpay = "plugins/bathys/zcode"
    wrap = "vscode/plugins/bathys"
    if upstream_path.startswith("agents/skills/"):
        rel = upstream_path[len("agents/"):]
        return [(f"{payload}/{rel}", t_identity, None),
                (f"{zpay}/{rel}", t_identity, None),
                (f"{wrap}/{rel}", t_identity, None)]
    if (upstream_path.startswith("agents/") and upstream_path.endswith(".md")
            and "/skills/" not in upstream_path):
        name = stem_of(os.path.basename(upstream_path))
        return [(f"{payload}/com.github.copilot/agents/{name}.agent.md", t_identity, None),
                (f"{wrap}/agents/{name}.md", t_identity, None)]
    return []


def make_mapper(plugin, root, slash_stems):
    cfg = cfg_for(plugin)
    if cfg["delta"] == "build":
        def mapper(upstream_path):
            targets = map_upstream_path_gcw(root, plugin, upstream_path, slash_stems)
            # kind is recomputed per target from the hub tree inside the port plan
            return [(rel, t_identity, None) for rel in targets]
        return mapper
    if plugin == "bathys":
        return lambda upstream_path: map_upstream_path_bathys(root, plugin, upstream_path)
    return lambda upstream_path: map_upstream_path(root, plugin, upstream_path)


def make_fetcher(plugin, clone, bundles):
    """(tag, upstream_path) → text. Bundle rows read the pre-built dist
    trees; rules-carrier rows read git (the clone stays read-only)."""
    if cfg_for(plugin)["delta"] != "build":
        return lambda tag, path: run_cmd(["git", "-C", clone, "show", f"{tag}:{path}"]).stdout

    def fetch(tag, path):
        if path.startswith("bundle/"):
            rel = path[len("bundle/"):]
            bundle = bundles["new"] if tag == bundles["tag_new"] else bundles["base"]
            if rel not in bundle:
                raise TrainError(f"bundle/{rel} absent from the {tag} build (fetcher)")
            return bundle[rel]
        return run_cmd(["git", "-C", clone, "show", f"{tag}:{path}"]).stdout
    return fetch


# ---------------------------------------------------------------------------
# Step C — port plan (three-way, mv-only)
# ---------------------------------------------------------------------------


def build_port_plan(root, plugin, clone, delta_rows, anchor_tag, new_tag, mapper, fetcher):
    """Returns (port_ops, conflicts, upstream_deletions).

    port_ops: {payload_rel, content, kind} for the CONTENT wave. `mapper`
    maps an upstream surface row to hub targets; `fetcher` reads upstream
    content at a tag (git for ADR-0008 classes, built-bundle/git hybrid for
    the ADR-0010 build class)."""
    marker_re = cfg_for(plugin).get("marker_re")
    conflicts = []
    deletions = []
    ops = []
    for row in delta_rows:
        if row["status"] == "D":
            deletions.append(row["path"])  # mv-only: deletions never propagate
            continue
        targets = mapper(row["path"])
        if not targets:
            conflicts.append(f"{row['path']} (no surface mapping)")
            continue
        upstream_new = fetcher(new_tag, row["path"])
        for rel, transform, kind in targets:
            target_abs = os.path.join(root, rel)
            if not os.path.isfile(target_abs):
                if upstream_new.startswith(BINARY_PREFIX):
                    conflicts.append(f"{row['path']} → {rel} (new BINARY upstream file — manual port, ADR-0010 §5)")
                    continue
                ops.append({"rel": rel, "content": transform(upstream_new, new_tag), "kind": "A"})
                continue
            try:
                payload_now = read_text(target_abs)
            except UnicodeDecodeError:
                conflicts.append(f"{rel} (binary payload file vs changed {row['path']} — manual port, ADR-0010 §5)")
                continue
            base_tag = anchor_tag
            if marker_re:
                marker = marker_re.search(payload_now)
                if marker:
                    candidate = tag_for(marker.group(1))
                    if upstream_tag_exists(clone, candidate):
                        base_tag = candidate
            if base_tag and upstream_new.startswith(BINARY_PREFIX):
                conflicts.append(f"{row['path']} → {rel} (changed BINARY upstream file — manual port, ADR-0010 §5)")
                continue
            if base_tag:
                upstream_base = fetcher(base_tag, row["path"])
                if payload_now == transform(upstream_base, base_tag):
                    ops.append({"rel": rel, "content": transform(upstream_new, new_tag), "kind": "M"})
                    continue
            conflicts.append(f"{rel} (payload-adapted vs upstream@{base_tag or 'unknown'}; changed in {row['path']})")
    return ops, conflicts, deletions


# ---------------------------------------------------------------------------
# Version-label rows (bump) and scope gate
# ---------------------------------------------------------------------------


def bump_allowed_paths(plugin):
    """Version-label rows touched by tools/version_bump.py (scope gate);
    engine-pin launchers join for the engine-pin mode (ADR-0010 §5)."""
    return {
        f"plugins/{plugin}/vscode/plugin.json",
        f"plugins/{plugin}/zcode/.zcode-plugin/plugin.json",
        f"vscode/plugins/{plugin}/plugin.json",
        "marketplace.json",
        ".github/plugin/marketplace.json",
        f"plugins/{plugin}/pi/",
        f"plugins/{plugin}/hermes/",
        f"plugins/{plugin}/qwen/",
    } | set(cfg_for(plugin).get("pin_files", ()))


def surface_allowed_prefixes(plugin):
    cfg = cfg_for(plugin)
    if cfg.get("delta") == "build":  # gcw (ADR-0010 §3): payload + wrapper mirror
        return (f"plugins/{plugin}/vscode/", f"vscode/plugins/{plugin}/")
    if plugin == "bathys":  # ADR-0010 §5: zcode AGENTS excluded (manual boundary)
        return (f"plugins/{plugin}/vscode/", f"plugins/{plugin}/zcode/skills/",
                f"vscode/plugins/{plugin}/")
    base = f"plugins/{plugin}/"
    return tuple(
        [base + f + "/skills/" for f in PAYLOAD_FLAVORS]
        + [base + f + "/agents/" for f in PAYLOAD_FLAVORS]
        + [base + f + "/mcp/" for f in PAYLOAD_FLAVORS]
        + [base + "vscode/com.github.copilot/"]
    )


def worktree_delta(root):
    """git status --porcelain → [(status, relpath)] (worktree vs HEAD)."""
    result = run_git(root, "status", "--porcelain")
    rows = []
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        status, path = line[:2].strip(), line[3:].strip()
        path = path.strip('"')
        if "->" in path:
            path = path.split("->")[-1].strip()
        rows.append((status, path))
    return rows


def scope_check(root, plugin, wave):
    """Every worktree delta is M/A within the wave's allowed prefixes."""
    allowed_files = bump_allowed_paths(plugin)
    prefixes = surface_allowed_prefixes(plugin) if wave == "content" else ()
    offenders, deletions = [], []
    for status, path in worktree_delta(root):
        if status.startswith("D"):
            deletions.append(path)
            continue
        if status not in ("A", "M", "??"):
            offenders.append(f"{status} {path}")
            continue
        ok_file = any(
            path == f or (f.endswith("/") and path.startswith(f)) for f in allowed_files
        )
        ok_surf = any(path.startswith(p) for p in prefixes)
        if not (ok_file or ok_surf):
            offenders.append(f"{status} {path}")
    problems = []
    if deletions:
        problems.append("deletions are never allowed in a train: " + ", ".join(deletions))
    if offenders:
        problems.append("out-of-scope changes: " + ", ".join(offenders[:10]))
    return problems


def metadata_guard(root, before):
    """metadata.version must be byte-unchanged."""
    after = read_metadata_version(root)
    if before != after:
        raise RedGate(
            f"metadata.version moved {before!r} -> {after!r} — metadata is never touched by a train"
        )
    if after is None:
        raise RedGate("metadata.version missing in .github/plugin/marketplace.json")


def read_metadata_version(root):
    path = os.path.join(root, ".github", "plugin", "marketplace.json")
    try:
        return json.loads(read_text(path)).get("metadata", {}).get("version")
    except (OSError, json.JSONDecodeError):
        return None


def sync_metadata_lockstep(root, new_version):
    """Move metadata.version with the gcw label (ADR-0010 §3). The field is
    not an independent version: tools/validate.py provenance gate ERRORS
    when it drifts from the root marketplace gcw version (precedent
    commits a2e77ce, 914495e — the lockstep moves with every gcw bump), so
    a gcw train that left it behind would die at its own validate gate.
    For every other plugin class the field stays untouched (metadata_guard).
    """
    path = os.path.join(root, ".github", "plugin", "marketplace.json")
    text = read_text(path)
    match = re.search(r'("metadata"\s*:\s*\{[^{}]*?"version"\s*:\s*")([\w.\-+]*)(")', text, re.S)
    if not match:
        raise RedGate("metadata.version not found in .github/plugin/marketplace.json")
    new_text = text[:match.start(2)] + version_from_tag(new_version) + text[match.end(2):]
    try:
        json.loads(new_text)
    except json.JSONDecodeError as exc:
        raise RedGate(f"metadata lockstep sync produced invalid JSON: {exc}")
    write_text(path, new_text)


def read_engine_pin(root, cfg):
    """The pinned engine version from the launcher files; all pin files must
    carry the same value (ADR-0010 §5 engine-pin mode)."""
    ver = None
    for rel in cfg["pin_files"]:
        try:
            text = read_text(os.path.join(root, rel))
        except OSError as exc:
            raise TrainError(f"pin file unreadable: {rel} ({exc})")
        match = cfg["pin_re"].search(text)
        if not match:
            raise TrainError(f'no PIN="..." line in {rel} — an engine-pin train refuses to guess')
        if ver is not None and match.group("ver") != ver:
            raise TrainError(f"pin files disagree ({ver} vs {match.group('ver')}) — resolve manually")
        ver = match.group("ver")
    return ver


def sync_engine_pin(root, cfg, old, new):
    """Rewrite every version token occurrence in the pin files (the PIN=
    line plus `package==<old>` install/comment references) with digit-boundary
    matching so 0.10.1 never rewrites inside 0.10.12. Returns occurrence count."""
    pattern = re.compile(r"(?<![\d.])" + re.escape(old) + r"(?![\d.])")
    total = 0
    for rel in cfg["pin_files"]:
        path = os.path.join(root, rel)
        text = read_text(path)
        hits = pattern.findall(text)
        if not hits:
            raise RedGate(f"engine pin {old} not found in {rel} — refusing a partial sync")
        write_text(path, pattern.sub(new, text))
        total += len(hits)
    return total


# ---------------------------------------------------------------------------
# Step D — gates
# ---------------------------------------------------------------------------


def run_validate(root):
    result = run_cmd([sys.executable, "-I", "tools/validate.py"], cwd=root, check=False)
    out = result.stdout + result.stderr
    errors = len(re.findall(r"^ERROR:", out, re.M))
    warns = len(re.findall(r"^WARN:", out, re.M))
    ok = result.returncode == 0 and errors == 0 and warns <= 2
    return ok, f"validate rc={result.returncode}, {errors} ERROR, {warns} WARN (allowed: 0 ERROR, <=2 known WARN)"


def run_sync_selftest(root):
    result = run_cmd([sys.executable, "-I", "tools/plugin-sync", "selftest"], cwd=root, check=False)
    ok = result.returncode == 0
    return ok, f"plugin-sync selftest rc={result.returncode}"


def run_lifecycle(root):
    result = run_cmd([sys.executable, "-I", "tools/tests/lifecycle_vscode.py"], cwd=root, check=False)
    ok = result.returncode == 0
    return ok, f"lifecycle_vscode rc={result.returncode}"


def run_chain_selftest(root):
    # Cross-platform wave (owner directive 2026-12-30): every shipped bash
    # launcher must carry the mcp_chain osvr resolver and the resolver must
    # behave on the Linux/WSL/Git Bash/macOS matrix. Absent at a synthetic
    # fixture root is honest, not a failure (the file gate lives in validate).
    suite = os.path.join(root, "tools", "tests", "mcp_chain_selftest.py")
    if not os.path.isfile(suite):
        return True, "mcp_chain selftest not present at this root — skipped"
    result = run_cmd([sys.executable, "-I", "tools/tests/mcp_chain_selftest.py"], cwd=root, check=False)
    ok = result.returncode == 0
    return ok, f"mcp_chain selftest rc={result.returncode}"


# ---------------------------------------------------------------------------
# GitHub side (apply mode)
# ---------------------------------------------------------------------------

GIT_BOT_NAME = "github-actions[bot]"
GIT_BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"


def github_repo(root):
    env = os.environ.get("GITHUB_REPOSITORY")
    if env:
        return env
    result = run_git(root, "remote", "get-url", "origin")
    match = re.search(r"[:/]([\w.\-]+/[\w.\-]+?)(?:\.git)?$", result.stdout.strip())
    if not match:
        raise TrainError(f"cannot parse origin URL: {result.stdout.strip()}")
    return match.group(1)


def find_drift_issue(root, plugin):
    result = run_gh("api", f"repos/{github_repo(root)}/issues?state=open&per_page=100", check=False)
    if result.returncode != 0:
        return None
    for issue in json.loads(result.stdout):
        if "pull_request" in issue:
            continue
        if issue["title"].startswith(f"[currency-drift] {plugin} "):
            return issue["number"]
    return None


def issue_comment(root, number, body):
    run_gh("api", "-X", "POST", f"repos/{github_repo(root)}/issues/{number}/comments",
           "-f", f"body={body}")


def find_open_pr(root, branch):
    result = run_gh("pr", "list", "--head", branch, "--state", "open",
                    "--json", "number,headRefOid", check=False)
    if result.returncode != 0:
        return None
    listed = json.loads(result.stdout)
    return listed[0] if listed else None


def latest_hub_tag(root):
    result = run_git(root, "tag", "--list", "v*")
    tags = []
    for tag in result.stdout.splitlines():
        tag = tag.strip()
        if re.fullmatch(r"v\d+\.\d+\.\d+", tag):
            tags.append(tag)
    if not tags:
        raise TrainError("no vMAJOR.MINOR.PATCH tags found — cannot derive the release version")
    return max(tags, key=lambda t: _version_key(t[1:]))


def next_release_version(latest, wave):
    major, minor, patch = (int(p) for p in latest[1:].split("."))
    if wave == "content":
        return f"v{major}.{minor + 1}.0"
    return f"v{major}.{minor}.{patch + 1}"


def release_body(root, merge_sha, plugin, hub_old, upstream_new, wave, gate_lines, pr_number, rel_tag):
    tree = run_git(root, "rev-parse", f"{merge_sha}^{{tree}}").stdout.strip()
    blob = run_git(root, "rev-parse", f"{merge_sha}:tools/plugin-sync").stdout.strip()
    show = run_cmd(["git", "-C", root, "show", f"{merge_sha}:tools/plugin-sync"], cwd=root)
    digest = hashlib.sha256(show.stdout.encode("utf-8")).hexdigest()
    return "\n".join([
        f"## {rel_tag} — auto-train {wave} wave ({plugin} {hub_old} → {upstream_new})",
        "",
        f"- Merged: PR #{pr_number}, merge commit `{merge_sha}`, tree `{tree}`",
        "- Wave: " + ("label-only (mirrored-surface delta == 0) — version labels actualized only"
                      if wave == "label-only" else
                      "content (mv-only port of upstream mirrored-surface deltas into the payload flavors)"),
        "- Gates at the release commit: " + "; ".join(gate_lines),
        f"- `tools/plugin-sync`: blob `{blob}`, sha256 `{digest}`",
        "- Support matrix: HIM matrix schema as shipped in this tree (ADR-0004 rule 3);",
        "  plugin channel registry {zcode, vscode, pi, hermes, qwen} per tools/validate.py.",
        "- Supply-chain posture: no build artifacts — the git tree is the artifact;",
        "  tooling is stdlib-only Python 3; workflow actions limited to",
        "  actions/checkout@v4 + actions/setup-python@v5; release cut by the auto-train",
        "  pipeline under ADR-0008 (owner directive 2026-12-27).",
        "",
        f"Trigger: upstream release {plugin} {upstream_new} (see the closed [currency-drift] issue).",
    ])


# ---------------------------------------------------------------------------
# The train itself
# ---------------------------------------------------------------------------


def rollback_branch(root, branch, pushed, base_sha=None):
    """Discard the train: detach to the train BASE (the candidate commit
    lives on the branch and must not survive as HEAD), hard-reset tracked
    changes, clean untracked, delete the branch (and the remote branch —
    which closes any open PR)."""
    problems = []
    run_git(root, "checkout", "--detach", base_sha or "HEAD", check=False)
    run_git(root, "reset", "--hard", "HEAD", check=False)
    run_git(root, "clean", "-fd", check=False)
    run_git(root, "branch", "-D", branch, check=False)
    if pushed:
        result = run_git(root, "push", "origin", f":refs/heads/{branch}", check=False)
        if result.returncode != 0:
            problems.append(f"remote branch {branch} could not be deleted (inspect manually)")
    return problems


def wait_mergeable(repo, pr_number, want_head, attempts=20, pause=3):
    """Poll PR status until mergeable+clean FOR the given head sha.

    GitHub computes mergeability asynchronously; a clean verdict may still
    describe the head at creation time (the driver pushes a state commit
    right after opening the PR). Callers must match head sha (CI-proven
    405-after-clean race, 2026-12-28).
    """
    for _attempt in range(attempts):
        status = json.loads(run_gh("api", f"repos/{repo}/pulls/{pr_number}").stdout)
        if (status.get("mergeable") and status.get("mergeable_state") == "clean"
                and status.get("head", {}).get("sha") == want_head):
            return True
        time.sleep(pause)
    return False


def check_pin_coverage(plugin, cfg, root):
    """An engine-pin train must sync EVERY launcher copy in the plugin
    footprint (instance trees + the vscode wrapper): a missed copy desyncs
    mirror parity, adds a third WARN and burns the validate gate mid-wave
    (jtm v0.11.0 failure, 2026-12-29)."""
    import glob as _glob
    pinned = set()
    for pat in (f"plugins/{plugin}/*/mcp/*.sh", f"vscode/plugins/{plugin}/mcp/*.sh"):
        for rel in _glob.glob(os.path.join(root, pat)):
            relp = os.path.relpath(rel, root)
            try:
                if "PIN=" in read_text(rel):
                    pinned.add(relp)
            except OSError:
                continue
    missing = sorted(pinned - set(cfg.get("pin_files", ())))
    if missing:
        raise TrainError(
            "engine-pin coverage: launcher copies carrying PIN= are missing "
            f"from PLUGINS[{plugin!r}]['pin_files']: {missing} — add them to the catalog")


def train(plugin, upstream_tag_arg, apply_mode, root, force):
    report = []
    plan_only = not apply_mode

    # ---- catalog declaration (ADR-0010 policy) ------------------------------
    if plugin not in PLUGINS:
        raise TrainError(
            f"plugin {plugin!r} has NO enrollment declaration in the PLUGINS "
            f"catalog (known: {sorted(PLUGINS)}) — a hub plugin is added to the "
            f"catalog with its class first (ADR-0010), never trained ad hoc"
        )
    cfg = cfg_for(plugin)
    klass = cfg["class"]
    if klass == "unmapped":
        raise TrainError(
            f"plugin {plugin!r} is declared UNMAPPED (ADR-0010 — closed decision): "
            f"{cfg.get('reason')}\n  to automate: {cfg.get('to_automate')}"
        )
    wave_class = klass
    build_class = cfg.get("delta") == "build"
    engine_pin = cfg.get("label_mode") == "engine-pin"

    # ---- Step A: versions -------------------------------------------------
    state = load_state(root)
    state_row = plugin_state(state, plugin)
    label = hub_label(root, plugin)
    guard_blocks = daily_guard(state_row, force)
    if guard_blocks:
        if plan_only:
            print(f"  guard: a train for {plugin} already ran <24h ago ({state_row.get('last_train_utc')}) — dry-run continues")
        else:
            # Hook-first freshness (owner directive 2026-12-30): a guard-blocked
            # apply is a GREEN deferral with an issue trail, never a red run —
            # the next release event or the daily sweep re-trains on its own.
            until = "unknown (see state file)"
            try:
                when = datetime.datetime.fromisoformat(str(state_row.get("last_train_utc")))
                if when.tzinfo is None:
                    when = when.replace(tzinfo=datetime.timezone.utc)
                until = (when + datetime.timedelta(hours=24)).strftime("%Y-%m-%d %H:%M UTC")
            except ValueError:
                pass
            deferred = (
                f"daily guard: {plugin} already trained at {state_row.get('last_train_utc')} — "
                f"max 1 train per plugin per 24h; DEFERRED, retry after {until}. The next "
                "upstream release event (or the daily sweep) re-trains automatically — "
                "no manual action needed; --force overrides for operators."
            )
            try:
                number = find_drift_issue(root, plugin)
                if number:
                    issue_comment(root, number, "[auto-train] " + deferred)
            except Exception:
                pass  # the comment is best-effort visibility, never a second failure
            raise TrainDeferred(deferred)

    if upstream_tag_arg:
        # the CI workflow passes the TAG shape (v-prefixed); normalize to a
        # version here so bump/compare never writes "v" into manifest labels
        upstream, source = version_from_tag(upstream_tag_arg.strip()), "--upstream-tag argument"
    else:
        upstream, source = upstream_from_audit(root, plugin)
    if not upstream:
        raise TrainError("no upstream version resolved")
    report.append(f"plugin {plugin} | hub label {label} | upstream {upstream} ({source}) | class {wave_class}")

    sys.path.insert(0, os.path.join(root, "tools"))
    import upstream_currency as uc  # local import: version comparison only

    state_class = state_row.get("class")
    if state_class and state_class != klass:
        raise TrainError(
            f"state row class {state_class!r} != PLUGINS catalog class {klass!r} "
            f"— catalog and committed state drifted (ADR-0010); resolve manually"
        )

    pin_now = None
    if engine_pin:
        # label/pin decoupling (jira hotfix precedent): currency is judged on
        # the launcher PIN vs the registry, NOT on the hub label (which may
        # legitimately sit ahead of upstream between trains); when a train
        # runs it syncs the PIN and re-locks the label to the upstream
        # version. Upstream releases inside (pin, label] do not auto-signal —
        # documented collision band (ADR-0010 §5).
        check_pin_coverage(plugin, cfg, root)
        pin_now = read_engine_pin(root, cfg)
        if upstream == pin_now:
            raise TrainUncertain(f"engine pin already at {pin_now} — nothing to sync (no train)")
        if not uc.is_newer(upstream, pin_now):
            raise TrainUncertain(f"no engine drift: pin {pin_now} vs upstream {upstream} — no train")
        report.append(f"engine-pin: launcher PIN {pin_now} → {upstream}; hub label {label} re-locks to {upstream}")
    else:
        if version_from_tag(tag_for(upstream)) == label:
            raise TrainUncertain(f"hub label already at {label} — nothing to do (no train)")
        if not uc.is_newer(upstream, label):
            raise TrainUncertain(f"no drift: hub {label} vs upstream {upstream} — no train")

    # ---- anchor + delta audit (Step B) ------------------------------------
    clone = resolve_clone(plugin) if klass == "surface-mapped" else None
    bundles = None
    slash_stems = set()
    curated_notes = []
    advisory_rows = []
    if wave_class == "label-only":
        delta_rows, anchor, basis = [], None, (
            f"label-only class ({plugin}: engine from "
            + ("launcher PIN + registry" if engine_pin else "registry/tag")
            + "; no hub-mirrored content surfaces)")
    else:
        anchor, basis = resolve_anchor(root, plugin, state_row, clone)
        if cfg.get("marker_re") is None and anchor is None:
            raise TrainError(
                f"{plugin} train needs the state-file anchor "
                f"(tools/auto_train_state.json) — this class has no payload "
                f"markers, so no marker/tree fallback exists (ADR-0010)")
        if anchor == tag_for(upstream) or (anchor and version_from_tag(anchor) == upstream):
            delta_rows = []
            basis = f"{basis} — anchor == upstream tag, delta empty by definition"
        elif anchor is None:
            suspects = tree_compare_conflicts(root, plugin, clone, tag_for(upstream))
            delta_rows = [
                {"status": "M", "path": p} for p in suspects
            ]
            report.append(f"anchor: NONE — tree-vs-payload compare, {len(suspects)} divergent file(s) (adaptation-sensitive)")
        elif build_class:
            workdir = tempfile.mkdtemp(prefix="auto-train-bundle-")
            try:
                delta_rows, bundles, slash_stems, curated_notes = gcw_delta_audit(
                    root, plugin, clone, anchor, tag_for(upstream), workdir)
            finally:
                shutil.rmtree(workdir, ignore_errors=True)
            bundles["tag_new"] = tag_for(upstream)
            bundle_rows = sum(1 for r in delta_rows if r["path"].startswith("bundle/"))
            report.append(
                f"delta audit {anchor}..{tag_for(upstream)}: GCW bundle diff {bundle_rows} row(s) "
                f"+ rules carriers {len(delta_rows) - bundle_rows} row(s); builds ran on git-archive "
                f"materializations, the clone stayed read-only (ADR-0010 §2)")
            advisory_rows = [f"{r['status']} {r['path']}" for r in delta_audit(
                clone, anchor, tag_for(upstream), plugin, roots=cfg["advisory_roots"])]
        else:
            delta_rows = delta_audit(clone, anchor, tag_for(upstream), plugin)
            skipped = cfg.get("not_shipped", frozenset())
            if skipped:
                curated_notes = [f"{r['status']} {r['path']} (hub-curated not-shipped — skipped)"
                                 for r in delta_rows if r["path"] in skipped]
                delta_rows = [r for r in delta_rows if r["path"] not in skipped]
            report.append(
                f"delta audit {anchor}..{tag_for(upstream)} over {', '.join(cfg['surface_roots'])}: "
                f"{len(delta_rows)} file(s)"
            )
            if cfg.get("zcode_boundary"):
                advisory_rows = [f"{r['status']} {r['path']}" for r in delta_rows
                                 if r["path"].startswith("agents/")
                                 and "/skills/" not in r["path"]]
        for note in curated_notes:
            report.append(f"  curated skip: {note}")
        report.append(f"anchor: {anchor or 'NONE'} (basis: {basis})")

    # ---- Step C: wave + port plan -----------------------------------------
    if wave_class == "label-only":
        wave = "label-only"
        port_ops, conflicts, deletions = [], [], []
    else:
        wave = "content" if delta_rows else "label-only"
        if delta_rows:
            port_ops, conflicts, deletions = build_port_plan(
                root, plugin, clone, delta_rows, anchor, tag_for(upstream),
                make_mapper(plugin, root, slash_stems),
                make_fetcher(plugin, clone, bundles),
            )
        else:
            port_ops, conflicts, deletions = [], [], []
    if deletions:
        report.append(f"upstream deletions NOT propagated (mv-only): {', '.join(deletions)}")
    if conflicts:
        raise TrainError(
            "manual port required — auto-train refuses to overwrite adapted mirrors; conflicts:\n  - "
            + "\n  - ".join(conflicts)
        )
    if advisory_rows and wave == "content":
        report.append(f"{cfg['advisory_note'].format(n=len(advisory_rows))}")
        for line in advisory_rows[:20]:
            report.append(f"  manual port: {line}")
        if len(advisory_rows) > 20:
            report.append(f"  ... +{len(advisory_rows) - 20} more (full list in the PR body)")
    report.append(f"wave: {wave.upper()}" + (f" ({len(port_ops)} port op(s))" if port_ops else " (delta == 0)"))
    for op in port_ops:
        report.append(f"  port {op['kind']}: {op['rel']}")

    latest = latest_hub_tag(root)
    rel_tag = next_release_version(latest, wave)
    branch = f"auto-train/{plugin}-{upstream}"
    pr_title = f"[auto-train] {plugin} {label} → {upstream} ({wave})"
    report.append(f"branch: {branch} | PR: {pr_title}")
    report.append(f"release: {rel_tag} ({'minor' if wave == 'content' else 'patch'} policy; latest hub tag {latest})")
    report.append("gates: validate (0 ERROR / <=2 known WARN) | plugin-sync selftest rc=0 | "
                  "lifecycle_vscode rc=0" + (" | scope check (M/A in surfaces + label rows)" if wave == "content"
                                             else " | scope check (label rows only)"))

    if plan_only:
        report.append("verdict: DRY-RUN plan above — nothing written; pass --apply to execute")
        return report, None

    # ---- apply mode: worktree must be clean --------------------------------
    if worktree_delta(root):
        raise TrainError(f"worktree not clean — commit or stash first: {worktree_delta(root)[:8]}")
    metadata_before = read_metadata_version(root)

    base_sha = run_git(root, "rev-parse", "HEAD").stdout.strip()
    run_git(root, "config", "user.name", GIT_BOT_NAME)
    run_git(root, "config", "user.email", GIT_BOT_EMAIL)
    run_git(root, "checkout", "-B", branch, base_sha)
    pushed = False
    pr_number = None
    try:
        # content port (Step C apply)
        for op in port_ops:
            write_text(os.path.join(root, op["rel"]), op["content"])

        # label bump
        bump = run_cmd(
            [sys.executable, "tools/version_bump.py", plugin, upstream, "--root", root],
            cwd=root, check=False,
        )
        print(bump.stdout)
        if bump.returncode != 0:
            raise RedGate(f"version_bump failed (rc={bump.returncode}): {bump.stderr[-500:]}")
        if cfg.get("lockstep_metadata"):
            # ADR-0010 §3: metadata.version is this plugin's label (the
            # validate.py provenance gate errors on drift) — move it WITH
            # the bump. Every other class keeps the never-touch guard.
            if metadata_before != label:
                raise RedGate(
                    f"metadata.version {metadata_before!r} != hub label {label!r} before the "
                    f"train — gcw lockstep already drifted, resolve manually (ADR-0010 §3)")
            sync_metadata_lockstep(root, upstream)
            if read_metadata_version(root) != upstream:
                raise RedGate("metadata lockstep sync did not land")
            report.append(f"metadata.version synced {metadata_before} → {upstream} (lockstep)")
        else:
            metadata_guard(root, metadata_before)
        if engine_pin:
            # ADR-0010 §5: the launcher PIN is the engine contract — sync it
            # (PIN= line + `package==<old>` install refs) alongside the label.
            hits = sync_engine_pin(root, cfg, pin_now, upstream)
            report.append(f"engine pin {pin_now} -> {upstream}: {hits} occurrence(s) synced "
                          f"in {len(cfg['pin_files'])} launcher file(s)")

        # commit the candidate BEFORE the gates: the lifecycle fixture clones
        # the hub repo (committed state only) and refreshes to the remote HEAD
        # = this branch tip; an uncommitted bump would make clone/worktree
        # parity diverge by construction on every label train (2026-12-28).
        run_git(root, "add", "-A")
        run_git(root, "commit", "-m",
                f"chore(auto-train): {wave} train {plugin} {label} -> {upstream}")

        # Step D: gates
        gate_legs = [
            ("validate", run_validate(root)),
            ("plugin-sync selftest", run_sync_selftest(root)),
            ("lifecycle_vscode", run_lifecycle(root)),
            ("mcp_chain selftest", run_chain_selftest(root)),
        ]
        if wave == "content" or engine_pin:
            problems = scope_check(root, plugin, wave)
            gate_legs.append(("scope check", (not problems, "; ".join(problems))))
        gate_lines = []
        for name, (ok, detail) in gate_legs:
            gate_lines.append(f"{name}: {detail}")
            if not ok:
                raise RedGate(f"gate {name} RED — {detail}")
        report.append("gates: ALL GREEN — " + " | ".join(gate_lines))

        # commit + state (pr filled after creation, second commit)
        state.setdefault("plugins", {})[plugin] = {
            "class": klass,
            "anchor_tag": tag_for(upstream),
            "last_train_utc": now_utc(),
            "last_wave": wave,
            "last_upstream": upstream,
            "last_pr": None,
            "note": "auto-train state (ADR-0008); anchor_tag = last synced upstream tag",
        }
        save_state(root, state)
        run_git(root, "add", "-A")
        run_git(root, "commit", "-m",
                f"chore(auto-train): record train state for {plugin}")
        run_git(root, "push", "origin", branch)
        pushed = True

        # PR — adopt an existing open PR when present (sweep's currency-auto
        # label PR or a retry of this train), else create.
        adopted = find_open_pr(root, f"currency-auto/{plugin}-{upstream}") \
            or find_open_pr(root, branch)
        if adopted:
            pr_number = adopted["number"]
            report.append(f"PR: adopted existing open PR #{pr_number} on the same change")
        else:
            body = "\n".join([
                f"Automated {wave} train for `{plugin}` (ADR-0008; owner directive 2026-12-27).",
                "",
                f"| plugin | hub (old) | upstream (new) | wave |",
                f"|---|---|---|---|",
                f"| {plugin} | {label} | {upstream} | {wave} |",
                "",
                "## Upstream delta",
                "",
            ] + [
                f"- {row['status']} `{row['path']}`" for row in delta_rows[:60]
            ] + ([f"- … +{len(delta_rows) - 60} more rows (bundle + rules carriers)"]
                 if len(delta_rows) > 60 else []) + ([
                "",
                "## Port plan (mv-only; upstream deletions never propagated)",
                "",
            ] + [f"- {op['kind']} `{op['rel']}`" for op in port_ops[:120]]
              + ([f"- … +{len(port_ops) - 120} more ops"] if len(port_ops) > 120 else [])
              if port_ops else []) + ([
                "",
                "## Hub-curated skips (rules never shipped — ADR-0010)",
                "",
            ] + [f"- {n}" for n in curated_notes] if curated_notes else []) + ([
                "",
                "## Manual-port advisory (catalog boundary — ADR-0010)",
                "",
                cfg["advisory_note"].format(n=len(advisory_rows)) + ":",
                "",
            ] + [f"- {line}" for line in advisory_rows[:60]]
              + ([f"- … +{len(advisory_rows) - 60} more"] if len(advisory_rows) > 60 else [])
              if advisory_rows and wave == "content" else []) + [
                "",
                "## Gates",
                "",
            ] + [f"- {line}" for line in gate_lines] + [
                "",
                f"Release plan: {rel_tag} ({'minor' if wave == 'content' else 'patch'}; merge closes this PR and",
                "publishes the release in the same act per ADR-0004).",
            ])
            created = run_gh("pr", "create", "--title", pr_title, "--body", body,
                             "--base", "main", "--head", branch).stdout.strip()
            match = re.search(r"(\d+)", created.split("/")[-1] if created else "")
            pr_number = int(match.group(1)) if match else None
            report.append(f"PR: opened {created}")

        state["plugins"][plugin]["last_pr"] = pr_number
        save_state(root, state)
        run_git(root, "add", "-A")
        if worktree_delta(root):
            run_git(root, "commit", "-m", f"chore(auto-train): record PR number in state for {plugin}")
            run_git(root, "push", "origin", branch)

        # merge (head-sha guard); mergeability is computed ASYNC by GitHub —
        # an immediate PUT can 405 (race proven in CI 2026-12-28), poll first.
        # A dirty state means main moved under us (parallel train merged) —
        # rebase the candidate and push again, then re-poll (2026-12-28).
        repo = github_repo(root)
        head_sha = run_git(root, "rev-parse", "HEAD").stdout.strip()
        mergeable = False
        rebases = 0
        while rebases < 3:
            if wait_mergeable(repo, pr_number, head_sha):
                mergeable = True
                break
            run_git(root, "fetch", "origin", "main")
            rb = run_git(root, "rebase", "origin/main", check=False)
            if rb.returncode != 0:
                run_git(root, "rebase", "--abort", check=False)
                raise RedGate(f"PR #{pr_number} conflicts with moved main; rebase not "
                              f"automatic — resolve manually (train rolled back)")
            rebases += 1
            run_git(root, "push", "--force-with-lease", "origin", branch)
            head_sha = run_git(root, "rev-parse", "HEAD").stdout.strip()
            report.append(f"rebased onto moved main (attempt {rebases})")
        if not mergeable:
            raise RedGate(f"PR #{pr_number} not mergeable after polling+{rebases} rebase(s)")

        merged = run_gh("api", "-X", "PUT", f"repos/{repo}/pulls/{pr_number}/merge",
                        "-f", f"sha={head_sha}", "-f", "merge_method=merge")
        merge_sha = json.loads(merged.stdout)["sha"].strip()
        report.append(f"merged PR #{pr_number} → {merge_sha}")

        # release (ADR-0004 ritual: annotated tag + release object, same act)
        run_git(root, "fetch", "origin", merge_sha)
        body = release_body(root, merge_sha, plugin, label, upstream, wave, gate_lines, pr_number, rel_tag)
        tag_msg = f"{rel_tag} — auto-train {wave} ({plugin} {label} -> {upstream})\n\n{body}"
        run_cmd(["git", "-C", root, "tag", "-a", rel_tag, "-m", tag_msg, merge_sha])
        run_git(root, "push", "origin", rel_tag)
        notes = write_temp_notes(body)
        try:
            run_gh("release", "create", rel_tag, "--verify-tag", "--notes-file", notes,
                   "--repo", repo)
        finally:
            os.unlink(notes)
        report.append(f"release: {rel_tag} published (tag pushed + release object)")

        # close the drift issue with evidence
        number = find_drift_issue(root, plugin)
        if number:
            issue_comment(root, number, "\n".join([
                f"auto-train closed the drift: {wave} wave merged via PR #{pr_number},",
                f"release {rel_tag} (hub label {label} → {upstream}).",
                "",
                "Evidence:",
            ] + [f"- {line}" for line in gate_lines] + [
                f"- merge commit `{merge_sha}`",
                f"- state anchor now {tag_for(upstream)} (tools/auto_train_state.json)",
            ]))
            run_gh("api", "-X", "PATCH", f"repos/{repo}/issues/{number}", "-f", "state=closed")
            report.append(f"issue: closed #{number} with evidence comment")
        else:
            report.append("issue: no open [currency-drift] issue found (already closed or manual run)")

        report.append("verdict: TRAIN COMPLETE")
        return report, {"branch": branch, "pr": pr_number, "release": rel_tag,
                        "merge_sha": merge_sha, "wave": wave}
    except RedGate as exc:
        problems = rollback_branch(root, branch, pushed, base_sha)
        notify_failure(root, plugin, str(exc), problems)
        exc.reported = True  # main() must not double-comment
        raise
    except TrainError as exc:
        problems = rollback_branch(root, branch, pushed, base_sha)
        notify_failure(root, plugin, str(exc), problems)
        exc.reported = True  # main() must not double-comment
        raise
    except (subprocess.CalledProcessError, OSError) as exc:
        problems = rollback_branch(root, branch, pushed, base_sha)
        wrapped = TrainError(f"infrastructure failure: {exc}")
        notify_failure(root, plugin, str(wrapped), problems)
        wrapped.reported = True  # main() must not double-comment
        raise wrapped from exc


def resolve_clone(plugin="vesma"):
    cfg = cfg_for(plugin)
    return os.environ.get(cfg["clone_env"]) or cfg["clone_default"]


def write_temp_notes(body):
    handle = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
    handle.write(body)
    handle.close()
    return handle.name


AUTO_TRAIN_FAILURE_MARK = "::error::auto-train failed:"

PRE_BRANCH_FAILURE_NOTE = (
    "No train branch was created (the failure hit before branch creation); "
    "no merge, no tag, no release. The drift issue stays open.")


def notify_failure(root, plugin, reason, rollback_problems, note=None):
    """Loud failure notice on the drift issue; never silent. ``note`` replaces
    the default rollback tail — the pre-branch path (failure before the branch
    existed, nothing to roll back) passes PRE_BRANCH_FAILURE_NOTE so the
    comment stays truthful."""
    print(f"{AUTO_TRAIN_FAILURE_MARK} {reason}", file=sys.stderr)
    if rollback_problems:
        print(f"::error::rollback problems: {rollback_problems}", file=sys.stderr)
    if rollback_problems:
        tail = "\n\nRollback problems: " + "; ".join(rollback_problems)
    else:
        tail = note or ("\n\nTrain branch deleted; no merge, no tag, no release. "
                        "The drift issue stays open.")
    try:
        number = find_drift_issue(root, plugin)
        if number:
            issue_comment(root, number, f"{AUTO_TRAIN_FAILURE_MARK} {reason}" + tail)
    except Exception as exc:  # noqa: BLE001 — the failure must still exit non-zero
        print(f"::warning::could not comment the drift issue: {exc}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Workflow early-failure support (ADR-0008 §7 visibility, card 6686bf1b)
#
# .github/workflows/auto-train.yml ids every pre-branch step of the train job
# and, under `if: failure()`, resolves THE failed gate with
# resolve_failed_gate() and comments the [currency-drift] issue with
# build_early_failure_body() — the machine trail lands on the issue even when
# the failure hit BEFORE auto_train.py could report anything (checkout, pip
# install, a tag clone whose ref does not exist). should_comment_early_failure()
# suppresses the duplicate when the tool's own notify_failure already posted
# for this run. The step never closes the issue and never masks the red run.
# ---------------------------------------------------------------------------

# Step ids in auto-train.yml (job `train`) in execution order -> gate label.
TRAIN_STEP_GATES = (
    ("checkout", "checkout"),
    ("setup_python", "setup-python"),
    ("install_deps", "install_deps"),
    ("clone_vesma", "clone_vesma"),
    ("fetch_vesma_tags", "fetch_vesma_tags"),
    ("clone_gcw", "clone_gcw"),
    ("fetch_gcw_tags", "fetch_gcw_tags"),
    ("clone_bathys", "clone_bathys"),
    ("fetch_bathys_tags", "fetch_bathys_tags"),
    ("run_train", "run_train"),
)


def resolve_failed_gate(step_conclusions):
    """First step (execution order) whose conclusion == 'failure', as its
    gate label; None when nothing failed — a green run must stay
    comment-free. 'skipped' (conditional clones for other plugins) and any
    other non-failure conclusion never match."""
    for step_id, gate in TRAIN_STEP_GATES:
        if str(step_conclusions.get(step_id, "")).lower() == "failure":
            return gate
    return None


def build_early_failure_body(gate, plugin, version, mode, run_url):
    """The machine comment left on the [currency-drift] issue when the train
    failed before/without the tool's own notify_failure. Pure visibility: the
    issue stays open (ADR-0008 §7) — this is never a state change."""
    return (f"[auto-train] failed before branch creation: {gate} "
            f"(plugin={plugin}, version={version or '-'}, mode={mode or '-'}, "
            f"run={run_url or '-'}). Issue remains open per ADR-0008 §7.")


def should_comment_early_failure(comments, gate):
    """False when the tool itself already reported this failure on the issue
    (notify_failure posts `::error::auto-train failed: ...`; under the
    auto-train concurrency group the newest comment is this run's trail) —
    posting again would be duplicate spam. Pre-train step failures
    (gate != 'run_train') always comment: auto_train.py never ran, so nothing
    can have reported. A green run never reaches this (resolve_failed_gate()
    returned None and the workflow step is a no-op)."""
    if gate != "run_train":
        return True
    if not comments:
        return True
    newest = comments[-1]
    body = newest.get("body", "") if isinstance(newest, dict) else ""
    return AUTO_TRAIN_FAILURE_MARK not in body


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="auto-train: detection→sync→release pipeline for one hub plugin (ADR-0008)")
    parser.add_argument("plugin",
                        help="hub plugin name — every class of the ADR-0010 catalog "
                             f"answers: {sorted(PLUGINS)}")
    parser.add_argument("--upstream-tag", default=None,
                        help="explicit upstream version (skips the registry audit)")
    parser.add_argument("--apply", action="store_true",
                        help="execute the train (default is DRY-RUN: plan only, no writes)")
    parser.add_argument("--root", default=".", help="hub repo root (default: cwd)")
    parser.add_argument("--force", action="store_true",
                        help="override the 24h daily guard (operator escape hatch)")
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root)
    try:
        report, _result = train(args.plugin, args.upstream_tag, args.apply, root, args.force)
    except TrainUncertain as exc:
        print(f"== auto-train: {exc}")
        print("verdict: NO-OP (honest) — exit 0")
        return EXIT_OK
    except TrainError as exc:
        if not getattr(exc, "reported", False):
            # Escaped train() without its own issue notice — a pre-branch
            # failure (dirty worktree, delta conflict, missing anchor/tag...)
            # or any dry-run failure. ADR-0008 §7: every apply-mode failure
            # leaves the machine trail on the drift issue; dry-run keeps its
            # no-GitHub-writes contract (stderr only). Nothing to roll back —
            # the worktree is untouched by construction.
            if args.apply:
                notify_failure(root, args.plugin, str(exc), [],
                               note=PRE_BRANCH_FAILURE_NOTE)
            else:
                print(f"{AUTO_TRAIN_FAILURE_MARK} {exc}", file=sys.stderr)
        return EXIT_FAILURE
    print("== auto-train " + ("APPLY" if args.apply else "DRY-RUN") + f" — {args.plugin} ==")
    for line in report:
        print(line)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
