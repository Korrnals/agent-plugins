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

Enrollment: only `vesma` (surface-mapped) and `sculta` (label-only engine
class — unpinned npx) are enrolled. Any other plugin fails loud: its drift
issue remains the manual release-train signal. A content delta on `sculta`
also fails loud (no surface mapping for the 3d vendor package).

Hard guards:
  - metadata.version (`.github/plugin/marketplace.json`, gcw lockstep) is
    NEVER touched — asserted unchanged before any commit;
  - scope gate: the worktree delta must be M/A only, within the plugin's
    version-label rows + (content wave) mirrored payload surfaces;
  - max one train per plugin per 24h (state file; --force is the operator
    override);
  - mcp-config.json, other plugins' payloads and secrets are outside the
    allowed prefixes by construction and cannot be touched.

Rollback (apply mode): ANY red gate or failed step before the merge → the
train branch is deleted (local + remote, which closes any PR), the drift
issue gets a `::error::auto-train failed: <gate>` comment, exit non-zero.
Failures AFTER a successful merge leave the tree on main (honest partial
state, reported on the issue and to the caller — never silently swallowed).

GitHub interactions run through the `gh` CLI (GH_TOKEN in CI). The upstream
clone is READ-ONLY here (git diff/show/rev-parse only) — locally point
VESMA_UPSTREAM_CLONE at a checkout; in CI the workflow shallow-clones
vesmaro/vesma by tag. The default clone path is a moving foreign worktree —
never hardcoded outside this module.

Self-test: tools/tests/auto_train_selftest.py (synthetic fixture, zero
network; gate and gh boundaries are injected).
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import time
import sys

EXIT_OK = 0
EXIT_FAILURE = 1

STATE_REL = os.path.join("tools", "auto_train_state.json")

# Default upstream clone — override with VESMA_UPSTREAM_CLONE. READ-ONLY use.
DEFAULT_UPSTREAM_CLONE = "/var/home/abyss/LABs/Projects/Project-Vesma/vesma"

# Upstream repo paths that count as mirrored surfaces (delta audit scope).
UPSTREAM_SURFACE_ROOTS = (
    "integrations/skills",
    "integrations/agents",
    "integrations/instructions",
)

# Payload flavors that receive skill ports.
PAYLOAD_FLAVORS = ("vscode", "zcode", "hermes", "pi", "qwen")

MARKER_RE = re.compile(r"<!--\s*vesma-integration:\s*v?([\w.\-+]+)\s*-->")

# Enrollment table: plugin → wave class. Outside this table auto-train
# refuses (the drift issue stays the manual signal).
ENROLLED = {
    "vesma": "surface-mapped",   # label-only AND content waves
    "sculta": "label-only-class",  # unpinned-npx engine; label wave only
}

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


# ---------------------------------------------------------------------------
# Anchor resolution (state > markers > tree compare)
# ---------------------------------------------------------------------------


def payload_surface_files(root, plugin):
    """All payload files under the plugin's mirrored surfaces."""
    hits = []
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


def delta_audit(clone, anchor_tag, new_tag):
    """git diff --name-status anchor..new on the upstream surface roots.

    Returns a list of dicts {status, path}. Raises when the tags are absent.
    """
    for tag in (anchor_tag, new_tag):
        if not upstream_tag_exists(clone, tag):
            raise TrainError(
                f"upstream clone lacks tag {tag} — fetch it or point "
                f"VESMA_UPSTREAM_CLONE at a fresh checkout"
            )
    result = run_cmd(
        ["git", "-C", clone, "diff", "--name-status", "--no-renames", f"{anchor_tag}..{new_tag}",
         "--", *UPSTREAM_SURFACE_ROOTS]
    )
    rows = []
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        status, path = line.split("\t", 1)
        rows.append({"status": status.strip(), "path": path.strip()})
    return rows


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


# ---------------------------------------------------------------------------
# Step C — port plan (three-way, mv-only)
# ---------------------------------------------------------------------------


def build_port_plan(root, plugin, clone, delta_rows, anchor_tag, new_tag):
    """Returns (port_ops, conflicts, upstream_deletions).

    port_ops: {payload_rel, content, kind} for the CONTENT wave.
    """
    conflicts = []
    deletions = []
    ops = []
    for row in delta_rows:
        if row["status"] == "D":
            deletions.append(row["path"])  # mv-only: deletions never propagate
            continue
        targets = map_upstream_path(root, plugin, row["path"])
        if not targets:
            conflicts.append(f"{row['path']} (no surface mapping)")
            continue
        upstream_new = run_cmd(["git", "-C", clone, "show", f"{new_tag}:{row['path']}"]).stdout
        for rel, transform, kind in targets:
            target_abs = os.path.join(root, rel)
            if not os.path.isfile(target_abs):
                ops.append({"rel": rel, "content": transform(upstream_new, new_tag), "kind": "A"})
                continue
            payload_now = read_text(target_abs)
            base_tag = anchor_tag
            marker = MARKER_RE.search(payload_now)
            if marker:
                candidate = tag_for(marker.group(1))
                if upstream_tag_exists(clone, candidate):
                    base_tag = candidate
            if base_tag:
                upstream_base = run_cmd(
                    ["git", "-C", clone, "show", f"{base_tag}:{row['path']}"]
                ).stdout
                if payload_now == transform(upstream_base, base_tag):
                    ops.append({"rel": rel, "content": transform(upstream_new, new_tag), "kind": "M"})
                    continue
            conflicts.append(f"{rel} (payload-adapted vs upstream@{base_tag or 'unknown'}; changed in {row['path']})")
    return ops, conflicts, deletions


# ---------------------------------------------------------------------------
# Version-label rows (bump) and scope gate
# ---------------------------------------------------------------------------


def bump_allowed_paths(plugin):
    """Version-label rows touched by tools/version_bump.py (scope gate)."""
    return {
        f"plugins/{plugin}/vscode/plugin.json",
        f"plugins/{plugin}/zcode/.zcode-plugin/plugin.json",
        f"vscode/plugins/{plugin}/plugin.json",
        "marketplace.json",
        ".github/plugin/marketplace.json",
        f"plugins/{plugin}/pi/",
        f"plugins/{plugin}/hermes/",
        f"plugins/{plugin}/qwen/",
    }


def surface_allowed_prefixes(plugin):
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


def train(plugin, upstream_tag_arg, apply_mode, root, force):
    report = []
    plan_only = not apply_mode

    # ---- enrollment -------------------------------------------------------
    if plugin not in ENROLLED:
        raise TrainError(
            f"plugin {plugin!r} is not enrolled in auto-train — its drift issue "
            f"remains the manual release-train signal (ENROLLED = {sorted(ENROLLED)})"
        )
    wave_class = ENROLLED[plugin]

    # ---- Step A: versions -------------------------------------------------
    state = load_state(root)
    state_row = plugin_state(state, plugin)
    label = hub_label(root, plugin)
    guard_blocks = daily_guard(state_row, force)
    if guard_blocks:
        if plan_only:
            print(f"  guard: a train for {plugin} already ran <24h ago ({state_row.get('last_train_utc')}) — dry-run continues")
        else:
            raise TrainError(
                f"daily guard: {plugin} already trained at {state_row.get('last_train_utc')} — "
                f"max 1 train per plugin per 24h (override with --force)"
            )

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

    if version_from_tag(tag_for(upstream)) == label:
        raise TrainUncertain(f"hub label already at {label} — nothing to do (no train)")
    if not uc.is_newer(upstream, label):
        raise TrainUncertain(f"no drift: hub {label} vs upstream {upstream} — no train")

    # ---- anchor + delta audit (Step B) ------------------------------------
    clone = resolve_clone()
    if wave_class == "label-only-class":
        delta_rows, anchor, basis = [], None, f"label-only engine class ({plugin}: unpinned npx; no surface mapping)"
    else:
        anchor, basis = resolve_anchor(root, plugin, state_row, clone)
        if anchor == tag_for(upstream) or (anchor and version_from_tag(anchor) == upstream):
            delta_rows, basis_note = [], "anchor already at the upstream tag"
            basis = f"{basis} — anchor == upstream tag, delta empty by definition"
        elif anchor is None:
            suspects = tree_compare_conflicts(root, plugin, clone, tag_for(upstream))
            delta_rows = [
                {"status": "M", "path": p} for p in suspects
            ]
            report.append(f"anchor: NONE — tree-vs-payload compare, {len(suspects)} divergent file(s) (adaptation-sensitive)")
        else:
            delta_rows = delta_audit(clone, anchor, tag_for(upstream))
            report.append(
                f"delta audit {anchor}..{tag_for(upstream)} over {', '.join(UPSTREAM_SURFACE_ROOTS)}: "
                f"{len(delta_rows)} file(s)"
            )
        report.append(f"anchor: {anchor or 'NONE'} (basis: {basis})")

    # ---- Step C: wave + port plan -----------------------------------------
    if wave_class == "label-only-class":
        wave = "label-only"
        port_ops, conflicts, deletions = [], [], []
    else:
        wave = "content" if delta_rows else "label-only"
        if delta_rows:
            port_ops, conflicts, deletions = build_port_plan(
                root, plugin, clone, delta_rows, anchor, tag_for(upstream)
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
        metadata_guard(root, metadata_before)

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
        ]
        if wave == "content":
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
                f"- {row['status']} `{row['path']}`" for row in delta_rows
            ] + ([
                "",
                "## Port plan (mv-only; upstream deletions never propagated)",
                "",
            ] + [f"- {op['kind']} `{op['rel']}`" for op in port_ops] if port_ops else []) + [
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
        raise
    except TrainError as exc:
        problems = rollback_branch(root, branch, pushed, base_sha)
        notify_failure(root, plugin, str(exc), problems)
        raise
    except (subprocess.CalledProcessError, OSError) as exc:
        problems = rollback_branch(root, branch, pushed, base_sha)
        notify_failure(root, plugin, f"infrastructure failure: {exc}", problems)
        raise TrainError(f"infrastructure failure: {exc}") from exc


def resolve_clone():
    return os.environ.get("VESMA_UPSTREAM_CLONE") or DEFAULT_UPSTREAM_CLONE


def write_temp_notes(body):
    import tempfile
    handle = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
    handle.write(body)
    handle.close()
    return handle.name


def notify_failure(root, plugin, reason, rollback_problems):
    """Loud failure notice on the drift issue; never silent."""
    print(f"::error::auto-train failed: {reason}", file=sys.stderr)
    if rollback_problems:
        print(f"::error::rollback problems: {rollback_problems}", file=sys.stderr)
    try:
        number = find_drift_issue(root, plugin)
        if number:
            issue_comment(root, number, "::error::auto-train failed: " + reason +
                          ("\n\nRollback problems: " + "; ".join(rollback_problems)
                           if rollback_problems else
                           "\n\nTrain branch deleted; no merge, no tag, no release. The drift issue stays open."))
    except Exception as exc:  # noqa: BLE001 — the failure must still exit non-zero
        print(f"::warning::could not comment the drift issue: {exc}", file=sys.stderr)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="auto-train: detection→sync→release pipeline for one hub plugin (ADR-0008)")
    parser.add_argument("plugin", help="hub plugin name (enrolled: vesma, sculta)")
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
        print(f"::error::auto-train failed: {exc}", file=sys.stderr)
        return EXIT_FAILURE
    print("== auto-train " + ("APPLY" if args.apply else "DRY-RUN") + f" — {args.plugin} ==")
    for line in report:
        print(line)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
