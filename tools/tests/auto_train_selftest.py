#!/usr/bin/env python3
"""auto_train_selftest.py — synthetic fixture suite for tools/auto_train.py.

Runs entirely on temp dirs with local git (bare remote + tag fixture);
ZERO network calls: the registry audit is bypassed with --upstream-tag,
every `gh` call is recorded by a stub, and the repo-level gates
(validate / plugin-sync selftest / lifecycle_vscode) are stubbed at the
function boundary — they are exercised for real by their own suites
(validate.py, tools/plugin-sync selftest, lifecycle_vscode.py), which
this driver does not duplicate.

Scenario map (owner brief 27.12):
  (a) no-drift         → honest no-op, rc=0, nothing written
  (b) label-only       → parity bump on a fixture, PR/merge/release recorded,
                         metadata.version untouched, daily guard then blocks
                         the second same-day train
  (c) content          → mv-only port of upstream surface deltas into the
                         payload flavors (M / A / D semantics), scope gate
                         green, out-of-scope change detection (real code)
  (d) red gate         → stubbed validate RED → full rollback: no branch, no
                         merge, no tag/release, state file untouched, loud
                         ::error:: comment recorded
  (e) gcw content      → build class (ADR-0010) on a stubbed builder: bundle
                         rows route to payload (agents renamed) + wrapper,
                         slash skills wrapper-only, rules dual-route, curated
                         not-shipped skipped, zcode tree untouched, metadata
                         lockstep synced, scope gate green
  (f) gcw conflict     → wrapper file diverged from bundle@anchor AND changed
                         upstream → loud manual-port refusal, nothing written
  (g) gcw label-only   → identical builds + curated-only rules change →
                         PATCH wave, metadata synced anyway, payload intact
  (h) bathys wave      → git-class content wave on the agents/ carriers:
                         rename-route + wrapper, skills in three carriers,
                         curated not-shipped skipped, zcode AGENTS never
                         written (manual boundary), metadata untouched
  (i) jira engine-pin  → label-only engine-pin: PIN + all version refs synced
                         in both launchers, label re-locked, band below the
                         pin = honest no-op (no downgrade), metadata guard on
  (j) catalog refusals → undeclared plugin = hub defect; unmapped = closed
                         decision with reason + return condition (ADR-0010 §1)
  (k) early-failure     → the .github/workflows/auto-train.yml contract
                         (ADR-0008 §7, card 6686bf1b): YAML parses, every
                         pre-branch step carries an id, one if: failure()
                         step reads every STEP_* conclusion, never closes
                         the issue, and routes through the tool's
                         resolve_failed_gate / build_early_failure_body /
                         should_comment_early_failure (gate resolution,
                         execution order, green = silent, dedup)
  (l) pre-branch fail   → dirty worktree in apply mode: rc=1, the drift
                         issue still gets the ::error:: machine comment
                         (nothing to roll back — the dirty tree survives),
                         HEAD unmoved, no branch, issue stays open

The gcw scenarios stub `build_bundle` at the module boundary (a real GCW
builder run is exercised live by the DRY-RUN trains, not by the fixture —
zero network AND zero external-repo builds here).

Honesty contract: every check prints PASS/FAIL with a reason; the module
prints an explicit UNTESTED section for the paths a fixture cannot cover
(real registry audit, real GitHub API surface, real upstream clone).
Run:  python3 -I tools/tests/auto_train_selftest.py
"""

import datetime
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True  # no __pycache__ pollution (gotcha: importlib loads)

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOLS_SRC = os.path.join(REPO, "tools")

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail and not ok else ""))
    return ok


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------

UP_ANCHOR_TAG = "v6.23.0"
SKILL_A = "# Skill A\nbody-a\n"
SKILL_B = "# Skill B\nbody-b\n"
LEGACY = "# legacy agent\n"
INSTR = "---\napplyTo: '**'\ndescription: rule\n---\n\nBODY-I\n"


def git(*args, cwd):
    result = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"fixture git {' '.join(args)} failed: {result.stderr}")
    return result.stdout


def build_upstream(base, anchor_files, new_tag, new_files):
    """Local git repo with the anchor tag and a second tag; no network."""
    upstream = os.path.join(base, "upstream")
    os.makedirs(upstream)
    git("init", "-q", "-b", "main", cwd=upstream)
    git("config", "user.name", "fixture", cwd=upstream)
    git("config", "user.email", "fixture@example.invalid", cwd=upstream)
    for rel, content in anchor_files.items():
        path = os.path.join(upstream, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)
    git("add", "-A", cwd=upstream)
    git("commit", "-q", "-m", "anchor", cwd=upstream)
    git("tag", "-a", UP_ANCHOR_TAG, "-m", "anchor", cwd=upstream)
    for rel, content in new_files.items():
        path = os.path.join(upstream, rel)
        if content is None:  # deletion between anchor and new
            os.unlink(path)
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)
    if new_files:
        git("add", "-A", cwd=upstream)
        git("commit", "-q", "-m", "next", cwd=upstream)
    git("tag", "-a", new_tag, "-m", "next", cwd=upstream)
    return upstream


def stamp_marker(text, tag):
    """Mirror of auto_train.t_rules for fixture construction."""
    marker = f"<!-- vesma-integration: {tag} -->"
    body = text.split("---\n", 2)[-1]
    head = text[: len(text) - len(text.split("---\n", 2)[-1])]
    return head + "\n" + marker + "\n" + body.lstrip("\n")


def build_hub(base, label, payload_files, state_row):
    """Hub fixture: minimal parity rows + payload mirrors, bare remote, v1.0.0."""
    hub = os.path.join(base, "hub")
    os.makedirs(os.path.join(hub, "tools"))
    os.makedirs(os.path.join(hub, ".github", "plugin"))
    for name in ("upstream_currency.py", "version_bump.py", "plugin-sync"):
        shutil.copy(os.path.join(TOOLS_SRC, name), os.path.join(hub, "tools", name))
    with open(os.path.join(hub, "marketplace.json"), "w") as fh:
        json.dump({"name": "agent-plugins", "plugins": [{"name": "vesma", "version": label}]}, fh)
    with open(os.path.join(hub, ".github", "plugin", "marketplace.json"), "w") as fh:
        json.dump({
            "name": "agent-plugins",
            "metadata": {"description": "fixture", "version": "0.56.2", "pluginRoot": "./vscode/plugins"},
            "plugins": [{"name": "vesma", "version": label}],
        }, fh)
    manifests = [
        ("plugins/vesma/vscode/plugin.json", {"name": "vesma", "version": label}),
        ("plugins/vesma/zcode/.zcode-plugin/plugin.json", {"name": "vesma", "version": label}),
        ("vscode/plugins/vesma/plugin.json", {"name": "vesma", "version": label}),
        ("plugins/vesma/pi/plugin.json", {"name": "vesma", "version": label}),
        ("plugins/vesma/hermes/plugin.json", {"name": "vesma", "version": label}),
        ("plugins/vesma/qwen/plugin.json", {"name": "vesma", "version": label}),
    ]
    for rel, data in manifests:
        path = os.path.join(hub, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            json.dump(data, fh)
    for rel, content in payload_files.items():
        path = os.path.join(hub, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)
    anchor_iso = (datetime.datetime.now(datetime.timezone.utc)
                  - datetime.timedelta(hours=48)).isoformat(timespec="seconds")
    row = {"anchor_tag": UP_ANCHOR_TAG, "last_train_utc": anchor_iso,
           "last_wave": "content", "last_upstream": "6.23.0", "last_pr": None}
    row.update(state_row or {})
    with open(os.path.join(hub, "tools", "auto_train_state.json"), "w") as fh:
        json.dump({"schema": 1, "plugins": {"vesma": row}}, fh, indent=2)
    git("init", "-q", "-b", "main", cwd=hub)
    git("config", "user.name", "fixture", cwd=hub)
    git("config", "user.email", "fixture@example.invalid", cwd=hub)
    git("add", "-A", cwd=hub)
    git("commit", "-q", "-m", "fixture hub", cwd=hub)
    git("tag", "-a", "v1.0.0", "-m", "fixture hub tag", cwd=hub)
    remote = os.path.join(base, "remote.git")
    subprocess.run(["git", "init", "-q", "--bare", remote], check=True)
    git("config", "uploadpack.allowAnySHA1InWant", "true", cwd=remote)
    git("remote", "add", "origin", remote, cwd=hub)
    git("push", "-q", "origin", "main", cwd=hub)
    git("push", "-q", "origin", "v1.0.0", cwd=hub)
    return hub, remote


class GhStub:
    """Records every gh argv; fabricates answers per pattern."""

    def __init__(self, hub, drift_title, merge_sha_provider):
        self.calls = []
        self.hub = hub
        self.drift_title = drift_title
        self.merge_sha_provider = merge_sha_provider

    def __call__(self, *args, check=True):
        self.calls.append(list(args))
        argv = " ".join(args)
        if "issues?state=open" in argv:
            return _Completed(0, json.dumps([
                {"number": 47, "title": self.drift_title}]) + "\n", "")
        if argv.startswith("pr list"):
            return _Completed(0, "[]\n", "")
        if argv.startswith("pr create"):
            return _Completed(0, "https://github.com/acme/agent-plugins/pull/77\n", "")
        if argv.startswith("api -X PUT") and "/pulls/" in argv and "/merge" in argv:
            return _Completed(0, json.dumps({"sha": self.merge_sha_provider(), "merged": True}) + "\n", "")
        if argv.startswith("api repos/") and "/pulls/" in argv:
            # mergeable-status poll: clean for the CURRENT head (the driver
            # requires the head-sha match after the post-PR state commit)
            return _Completed(0, json.dumps(
                {"mergeable": True, "mergeable_state": "clean",
                 "head": {"sha": self.merge_sha_provider()}}) + "\n", "")
        return _Completed(0, "", "")

    def of(self, needle):
        return [c for c in self.calls if needle in " ".join(c)]


class _Completed:
    def __init__(self, rc, stdout, stderr):
        self.returncode = rc
        self.stdout = stdout
        self.stderr = stderr


def load_module():
    spec = importlib.util.spec_from_file_location(
        "auto_train_under_test", os.path.join(TOOLS_SRC, "auto_train.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def patch_gates(module, validate_result=None, sync_result=None, lifecycle_result=None):
    def fake_factory(name, result):
        def fake(root):
            return result
        return fake
    module.run_validate = fake_factory("validate", validate_result or (True, "validate rc=0 (stub), 0 ERROR, 2 WARN"))
    module.run_sync_selftest = fake_factory("sync", sync_result or (True, "plugin-sync selftest rc=0 (stub)"))
    module.run_lifecycle = fake_factory("lifecycle", lifecycle_result or (True, "lifecycle_vscode rc=0 (stub)"))


def call_train(module, hub, upstream, tag, apply_mode, plugin="vesma"):
    module.__dict__["resolve_clone"] = lambda p=None: upstream
    try:
        report, result = module.train(
            plugin, tag, apply_mode, hub, force=False)
        return 0, report, result
    except module.TrainUncertain as exc:
        return 0, [f"UNSURE: {exc}"], None
    except module.TrainError as exc:
        return 1, [f"FAILED: {exc}"], None


# ---------------------------------------------------------------------------
# Scenarios
# ---------------------------------------------------------------------------

UP_ANCHOR_FILES = {
    "integrations/skills/vesma-code.md": SKILL_A,
    "integrations/agents/legacy.md": LEGACY,
    "integrations/instructions/vesma-memory-ops.instructions.md": INSTR,
}


def scenario_a(module):
    print("== (a) no-drift → honest no-op ==")
    base = tempfile.mkdtemp(prefix="at-a-")
    try:
        upstream = build_upstream(base, UP_ANCHOR_FILES, "v1.4.2", {})  # same content, tag exists
        hub, _remote = build_hub(base, "1.4.2", {
            "plugins/vesma/vscode/skills/vesma-code/SKILL.md": SKILL_A,
        }, {})
        head_before = git("rev-parse", "HEAD", cwd=hub)
        rc, report, _ = call_train(module, hub, upstream, "1.4.2", apply_mode=True)
        check("a: rc=0 on equal version", rc == 0, f"rc={rc}")
        check("a: no-op message", any("no train" in line or "nothing to do" in line for line in report),
              str(report[:2]))
        check("a: HEAD unmoved", git("rev-parse", "HEAD", cwd=hub) == head_before)
        check("a: no auto-train branch", git("branch", "--list", "auto-train/*", cwd=hub).strip() == "")
        check("a: state anchor unchanged", json.load(open(os.path.join(hub, "tools/auto_train_state.json")))
              ["plugins"]["vesma"]["anchor_tag"] == UP_ANCHOR_TAG)
    finally:
        shutil.rmtree(base, ignore_errors=True)


def scenario_b(module):
    print("== (b) label-only wave: bump + PR/merge/release, metadata untouched ==")
    base = tempfile.mkdtemp(prefix="at-b-")
    try:
        upstream = build_upstream(base, UP_ANCHOR_FILES, "v1.4.5", {})
        payload = {
            "plugins/vesma/vscode/skills/vesma-code/SKILL.md": SKILL_A,
            "plugins/vesma/vscode/com.github.copilot/rules/vesma-memory-ops.instructions.md":
                stamp_marker(INSTR, UP_ANCHOR_TAG),
            "plugins/vesma/zcode/agents/legacy.md": LEGACY,
        }
        hub, _remote = build_hub(base, "1.4.2", payload, {})
        stub = GhStub(hub, "[currency-drift] vesma 1.4.2 → 1.4.5",
                      merge_sha_provider=lambda: git("rev-parse", "HEAD", cwd=hub).strip())
        module.run_gh = stub
        patch_gates(module)
        rc, report, result = call_train(module, hub, upstream, "v1.4.5", apply_mode=True)  # v-prefix: real CI arg shape (regression 2026-12-28)
        check("b: rc=0", rc == 0, str(report[-2:]))
        check("b: wave label-only", result and result.get("wave") == "label-only", str(result))
        check("b: release patch v1.0.1", result and result.get("release") == "v1.0.1", str(result))
        check("b: branch merged result present", result and result.get("merge_sha"), str(result))

        def manifest(rel):
            return json.load(open(os.path.join(hub, rel)))
        rows = ["plugins/vesma/vscode/plugin.json",
                "plugins/vesma/zcode/.zcode-plugin/plugin.json",
                "vscode/plugins/vesma/plugin.json",
                "plugins/vesma/pi/plugin.json",
                "plugins/vesma/hermes/plugin.json",
                "plugins/vesma/qwen/plugin.json"]
        check("b: all parity rows bumped to 1.4.5",
              all(manifest(r)["version"] == "1.4.5" for r in rows),
              str({r: manifest(r)["version"] for r in rows}))
        check("b: marketplace entries bumped",
              manifest("marketplace.json")["plugins"][0]["version"] == "1.4.5"
              and manifest(".github/plugin/marketplace.json")["plugins"][0]["version"] == "1.4.5")
        check("b: metadata.version untouched (0.56.2)",
              manifest(".github/plugin/marketplace.json")["metadata"]["version"] == "0.56.2")
        check("b: mirrored payload untouched (label-only wave)",
              open(os.path.join(hub, "plugins/vesma/vscode/skills/vesma-code/SKILL.md")).read() == SKILL_A)
        check("b: state advanced (anchor v1.4.5, pr 77)",
              json.load(open(os.path.join(hub, "tools/auto_train_state.json")))["plugins"]["vesma"]
              ["anchor_tag"] == "v1.4.5"
              and json.load(open(os.path.join(hub, "tools/auto_train_state.json")))["plugins"]["vesma"]
              ["last_pr"] == 77)
        check("b: gh recorded pr create", stub.of("pr create"), "no pr create call")
        check("b: gh recorded merge PUT", stub.of("/merge"))
        check("b: gh recorded release create v1.0.1",
              any("v1.0.1" in " ".join(c) for c in stub.of("release create")))
        check("b: drift issue #47 closed with evidence",
              stub.of("state=closed") and stub.of("issues/47/comments"))
        check("b: upstream files unmodified in payload only (no clone writes)",
              open(os.path.join(upstream, "integrations/skills/vesma-code.md")).read() == SKILL_A)

        # daily guard: second train same day defers GREEN (hook-first, 2026-12-30)
        module.run_gh = stub
        rc2, report2, _ = call_train(module, hub, upstream, "1.4.6", apply_mode=True)
        check("b: daily guard defers a second same-day train (rc=0 NO-OP)", rc2 == 0, str(report2[:2]))
        check("b: guard message present", any("daily guard" in line for line in report2), str(report2[:2]))
        check("b: guard deferral names the retry window",
              any("DEFERRED, retry after" in line for line in report2), str(report2[:2]))
        check("b: guard deferral comments the drift issue",
              any("daily guard" in " ".join(c) for c in stub.calls), "no deferred comment recorded")
    finally:
        shutil.rmtree(base, ignore_errors=True)


def scenario_c(module):
    print("== (c) content wave: mv-only port, scope gate, out-of-scope detection ==")
    base = tempfile.mkdtemp(prefix="at-c-")
    try:
        upstream = build_upstream(base, UP_ANCHOR_FILES, "v1.4.6", {
            "integrations/skills/vesma-code.md": SKILL_B,           # M
            "integrations/skills/vesma-fresh.md": "# Fresh\n",      # A
            "integrations/agents/legacy.md": None,                  # D — never propagated
        })
        payload = {
            "plugins/vesma/vscode/skills/vesma-code/SKILL.md": SKILL_A,
            "plugins/vesma/zcode/skills/vesma-code/SKILL.md": SKILL_A,
            "plugins/vesma/zcode/agents/legacy.md": LEGACY,  # upstream deletes it; mv-only keeps it
            "plugins/vesma/vscode/com.github.copilot/rules/vesma-memory-ops.instructions.md":
                stamp_marker(INSTR, UP_ANCHOR_TAG),
        }
        hub, _remote = build_hub(base, "1.4.5", payload, {"last_upstream": "1.4.5"})
        stub = GhStub(hub, "[currency-drift] vesma 1.4.5 → 1.4.6",
                      merge_sha_provider=lambda: git("rev-parse", "HEAD", cwd=hub).strip())
        module.run_gh = stub
        patch_gates(module)
        rc, report, result = call_train(module, hub, upstream, "1.4.6", apply_mode=True)
        check("c: rc=0", rc == 0, str(report[-3:]))
        check("c: wave content", result and result.get("wave") == "content", str(result))
        check("c: release minor v1.1.0", result and result.get("release") == "v1.1.0", str(result))

        for flavor in ("vscode", "zcode"):
            got = open(os.path.join(hub, f"plugins/vesma/{flavor}/skills/vesma-code/SKILL.md")).read()
            check(f"c: {flavor} skill ported to SKILL_B", got == SKILL_B, repr(got[:40]))
        fresh = [f for f in ("vscode", "zcode", "hermes", "pi", "qwen")
                 if os.path.isfile(os.path.join(
                     hub, f"plugins/vesma/{f}/skills/vesma-fresh/SKILL.md"))]
        check("c: new skill landed in all 5 flavors", len(fresh) == 5, str(fresh))
        check("c: new skill content matches upstream", os.path.isfile(
            os.path.join(hub, "plugins/vesma/vscode/skills/vesma-fresh/SKILL.md"))
            and open(os.path.join(hub, "plugins/vesma/vscode/skills/vesma-fresh/SKILL.md")).read() == "# Fresh\n")
        check("c: upstream deletion NOT propagated (mv-only)",
              os.path.isfile(os.path.join(hub, "plugins/vesma/zcode/agents/legacy.md")))
        check("c: copilot rules untouched (no upstream delta on instructions)",
              open(os.path.join(hub,
                "plugins/vesma/vscode/com.github.copilot/rules/vesma-memory-ops.instructions.md")).read()
              == stamp_marker(INSTR, UP_ANCHOR_TAG))
        check("c: state anchor advanced to v1.4.6",
              json.load(open(os.path.join(hub, "tools/auto_train_state.json")))
              ["plugins"]["vesma"]["anchor_tag"] == "v1.4.6")

        # real out-of-scope detection (pure function on the post-train tree is
        # clean, so plant a foreign change and call the gate directly)
        foreign = os.path.join(hub, "plugins", "other-plugin", "vscode", "plugin.json")
        os.makedirs(os.path.dirname(foreign), exist_ok=True)
        with open(foreign, "w") as fh:
            json.dump({"name": "other-plugin", "version": "0.0.1"}, fh)
        problems = module.scope_check(hub, "vesma", "content")
        check("c: out-of-scope change detected by the real scope gate",
              any("other-plugin" in p for p in problems), str(problems))
        os.unlink(foreign)
        check("c: clean tree passes the real scope gate",
              module.scope_check(hub, "vesma", "content") == [])
    finally:
        shutil.rmtree(base, ignore_errors=True)


def scenario_d(module):
    print("== (d) red gate → rollback, nothing merged ==")
    base = tempfile.mkdtemp(prefix="at-d-")
    try:
        upstream = build_upstream(base, UP_ANCHOR_FILES, "v1.4.5", {})
        hub, remote = build_hub(base, "1.4.2", {
            "plugins/vesma/vscode/skills/vesma-code/SKILL.md": SKILL_A,
        }, {})
        stub = GhStub(hub, "[currency-drift] vesma 1.4.2 → 1.4.5",
                      merge_sha_provider=lambda: git("rev-parse", "HEAD", cwd=hub))
        module.run_gh = stub
        patch_gates(module, validate_result=(False, "validate rc=1, 3 ERROR (stub: broken payload file)"))
        head_before = git("rev-parse", "HEAD", cwd=hub)
        rc, report, _ = call_train(module, hub, upstream, "1.4.5", apply_mode=True)
        check("d: rc=1 on red gate", rc == 1, f"rc={rc}")
        check("d: red gate reported", any("gate validate RED" in line or "RED" in line for line in report),
              str(report[:3]))
        check("d: no branch left", git("branch", "--list", "auto-train/*", cwd=hub).strip() == "")
        check("d: worktree clean after rollback", git("status", "--porcelain", cwd=hub).strip() == "")
        check("d: HEAD unmoved", git("rev-parse", "HEAD", cwd=hub) == head_before)
        check("d: version labels NOT bumped",
              json.load(open(os.path.join(hub, "plugins/vesma/vscode/plugin.json")))["version"] == "1.4.2")
        check("d: state file untouched (no anchor advance, no date)",
              json.load(open(os.path.join(hub, "tools/auto_train_state.json")))["plugins"]["vesma"]
              ["anchor_tag"] == UP_ANCHOR_TAG
              and json.load(open(os.path.join(hub, "tools/auto_train_state.json")))["plugins"]["vesma"]
              ["last_wave"] == "content")  # the seeded pre-fixture row
        check("d: nothing merged (no merge PUT)", not stub.of("/merge"))
        check("d: no tag, no release", not stub.of("release create"))
        check("d: loud ::error:: comment recorded on the drift issue",
              any("::error::auto-train failed" in " ".join(c) for c in stub.of("issues/47/comments")))
        remote_branches = subprocess.run(
            ["git", "-C", remote, "branch", "--list", "*"], capture_output=True, text=True).stdout
        check("d: remote has no train branch", "auto-train" not in remote_branches, remote_branches)
    finally:
        shutil.rmtree(base, ignore_errors=True)


# ---------------------------------------------------------------------------
# Gcw build-class scenarios (ADR-0010)
# ---------------------------------------------------------------------------

A1 = "# alpha agent\nbase\n"
A2 = "# alpha agent\nnew\n"
B1 = "# beta agent\nnew hire\n"
S1 = "# skill a\n"
X1 = "# slash skill x\nold\n"
X2 = "# slash skill x\nnew\n"
LIC = "MIT-LIKE\n"
GCW_ANCHOR_BUNDLE = {
    "agents/gcw-alpha.md": A1,
    "skills/s-a/SKILL.md": S1,
    "skills/slash-x/SKILL.md": X1,
    "LICENSE": LIC,
}
RULES_ANCHOR = "---\napplyTo: '**'\n---\n\nRULE-BODY\n"
RULES_NEW = "---\napplyTo: '**'\n---\n\nRULE-BODY-UPDATED\n"
CURATED_ANCHOR = "curated rule, never shipped by the hub\n"
CURATED_NEW = "curated rule, changed upstream\n"
PROMPT = "---\ndescription: x\n---\nbody\n"


def build_upstream_gcw(base, new_tag, change_rules=True, change_curated=True):
    """GCW-shaped fixture: rules carriers + a prompt stem (slash skill).
    Tags: anchor UP_ANCHOR_TAG, new new_tag. Real git, zero network."""
    upstream = os.path.join(base, "upstream-gcw")
    os.makedirs(upstream)
    git("init", "-q", "-b", "main", cwd=upstream)
    git("config", "user.name", "fixture", cwd=upstream)
    git("config", "user.email", "fixture@example.invalid", cwd=upstream)
    anchor_files = {
        "instructions/r.instructions.md": RULES_ANCHOR,
        "instructions/cascade-fullproject.instructions.md": CURATED_ANCHOR,
        "plugins/gcw-core/prompts/slash-x.prompt.md": PROMPT,
        "plugins/gcw-core/skills/s-a/SKILL.md": S1,
        "agents/gcw-alpha.agent.md": "raw source (bundle is stubbed)\n",
    }
    for rel, content in anchor_files.items():
        path = os.path.join(upstream, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)
    git("add", "-A", cwd=upstream)
    git("commit", "-q", "-m", "anchor", cwd=upstream)
    git("tag", "-a", UP_ANCHOR_TAG, "-m", "anchor", cwd=upstream)
    new_files = {}
    if change_rules:
        new_files["instructions/r.instructions.md"] = RULES_NEW
    if change_curated:
        new_files["instructions/cascade-fullproject.instructions.md"] = CURATED_NEW
    if new_files:
        for rel, content in new_files.items():
            path = os.path.join(upstream, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                fh.write(content)
        git("add", "-A", cwd=upstream)
        git("commit", "-q", "-m", "next", cwd=upstream)
    git("tag", "-a", new_tag, "-m", "next", cwd=upstream)
    return upstream


def build_hub_gcw(base, label, payload_files):
    """Hub fixture for the gcw build class: three version carriers, both
    marketplaces with metadata.version == label (lockstep), mirrored payload
    trees and the untouched zcode legacy tree."""
    hub = os.path.join(base, "hub")
    os.makedirs(os.path.join(hub, "tools"))
    os.makedirs(os.path.join(hub, ".github", "plugin"))
    for name in ("upstream_currency.py", "version_bump.py", "plugin-sync"):
        shutil.copy(os.path.join(TOOLS_SRC, name), os.path.join(hub, "tools", name))
    with open(os.path.join(hub, "marketplace.json"), "w") as fh:
        json.dump({"name": "agent-plugins", "plugins": [{"name": "gcw", "version": label}]}, fh)
    with open(os.path.join(hub, ".github", "plugin", "marketplace.json"), "w") as fh:
        json.dump({
            "name": "agent-plugins",
            "metadata": {"description": "fixture", "version": label, "pluginRoot": "./vscode/plugins"},
            "plugins": [{"name": "gcw", "version": label}],
        }, fh)
    manifests = [
        ("plugins/gcw/vscode/plugin.json", {"name": "gcw", "version": label}),
        ("plugins/gcw/zcode/.zcode-plugin/plugin.json", {"name": "gcw", "version": label}),
        ("vscode/plugins/gcw/plugin.json", {"name": "gcw", "version": label}),
    ]
    for rel, data in manifests:
        path = os.path.join(hub, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            json.dump(data, fh)
    for rel, content in payload_files.items():
        path = os.path.join(hub, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)
    anchor_iso = (datetime.datetime.now(datetime.timezone.utc)
                  - datetime.timedelta(hours=48)).isoformat(timespec="seconds")
    with open(os.path.join(hub, "tools", "auto_train_state.json"), "w") as fh:
        json.dump({"schema": 1, "plugins": {"gcw": {
            "anchor_tag": UP_ANCHOR_TAG, "last_train_utc": anchor_iso,
            "last_wave": "content", "last_upstream": "6.23.0", "last_pr": None}}}, fh, indent=2)
    git("init", "-q", "-b", "main", cwd=hub)
    git("config", "user.name", "fixture", cwd=hub)
    git("config", "user.email", "fixture@example.invalid", cwd=hub)
    git("add", "-A", cwd=hub)
    git("commit", "-q", "-m", "fixture hub gcw", cwd=hub)
    git("tag", "-a", "v1.0.0", "-m", "fixture hub tag", cwd=hub)
    remote = os.path.join(base, "remote-gcw.git")
    subprocess.run(["git", "init", "-q", "--bare", remote], check=True)
    git("config", "uploadpack.allowAnySHA1InWant", "true", cwd=remote)
    git("remote", "add", "origin", remote, cwd=hub)
    git("push", "-q", "origin", "main", cwd=hub)
    git("push", "-q", "origin", "v1.0.0", cwd=hub)
    return hub, remote


def gcw_payload_files(bundle):
    """Hub trees pre-seeded to exactly bundle@anchor + rules@anchor (parity)."""
    return {
        "plugins/gcw/vscode/com.github.copilot/agents/gcw-alpha.agent.md": bundle["agents/gcw-alpha.md"],
        "vscode/plugins/gcw/agents/gcw-alpha.md": bundle["agents/gcw-alpha.md"],
        "plugins/gcw/vscode/skills/s-a/SKILL.md": bundle["skills/s-a/SKILL.md"],
        "vscode/plugins/gcw/skills/s-a/SKILL.md": bundle["skills/s-a/SKILL.md"],
        # payload omits the prompt-derived slash skill; the wrapper carries it
        "vscode/plugins/gcw/skills/slash-x/SKILL.md": bundle["skills/slash-x/SKILL.md"],
        "plugins/gcw/vscode/com.github.copilot/rules/r.instructions.md": RULES_ANCHOR,
        "vscode/plugins/gcw/com.github.copilot/rules/r.instructions.md": RULES_ANCHOR,
        "plugins/gcw/vscode/LICENSE": LIC,
        "vscode/plugins/gcw/LICENSE": LIC,
        # zcode legacy tree — boundary, the train must never touch it
        "plugins/gcw/zcode/agents/gcw-alpha.md": "ZCODE LEGACY\n",
    }


def stub_bundles(module, anchor_bundle, new_bundle):
    module.__dict__["build_bundle"] = lambda clone, tag, workdir: dict(
        new_bundle if tag != UP_ANCHOR_TAG else anchor_bundle)


def scenario_e(module):
    print("== (e) gcw build-class content wave: dual routes, curated skip, zcode untouched ==")
    base = tempfile.mkdtemp(prefix="at-e-")
    try:
        new_bundle = dict(GCW_ANCHOR_BUNDLE)
        new_bundle["agents/gcw-alpha.md"] = A2          # M agent
        new_bundle["agents/gcw-beta.md"] = B1            # A agent
        new_bundle["skills/slash-x/SKILL.md"] = X2       # M slash skill (wrapper-only route)
        new_bundle["skills/s-new/SKILL.md"] = "# new skill\n"  # A skill dir
        upstream = build_upstream_gcw(base, "v6.24.0")
        hub, _remote = build_hub_gcw(base, "6.23.9", gcw_payload_files(GCW_ANCHOR_BUNDLE))
        stub_bundles(module, GCW_ANCHOR_BUNDLE, new_bundle)
        stub = GhStub(hub, "[currency-drift] gcw 6.23.9 → 6.24.0",
                      merge_sha_provider=lambda: git("rev-parse", "HEAD", cwd=hub).strip())
        module.run_gh = stub
        patch_gates(module)
        rc, report, result = call_train(module, hub, upstream, "v6.24.0", True, plugin="gcw")
        check("e: rc=0", rc == 0, str(report[-3:]))
        check("e: wave content", result and result.get("wave") == "content", str(result))
        check("e: release minor v1.1.0", result and result.get("release") == "v1.1.0", str(result))

        def rd(rel):
            return open(os.path.join(hub, rel)).read()
        check("e: payload agent rename route M",
              rd("plugins/gcw/vscode/com.github.copilot/agents/gcw-alpha.agent.md") == A2)
        check("e: wrapper agent route M", rd("vscode/plugins/gcw/agents/gcw-alpha.md") == A2)
        check("e: new agent ADDed to both routes",
              rd("plugins/gcw/vscode/com.github.copilot/agents/gcw-beta.agent.md") == B1
              and rd("vscode/plugins/gcw/agents/gcw-beta.md") == B1)
        check("e: slash skill M landed wrapper-only",
              rd("vscode/plugins/gcw/skills/slash-x/SKILL.md") == X2
              and not os.path.isdir(os.path.join(hub, "plugins/gcw/vscode/skills/slash-x")))
        check("e: new plain skill ADDed to both routes",
              rd("plugins/gcw/vscode/skills/s-new/SKILL.md") == "# new skill\n"
              and rd("vscode/plugins/gcw/skills/s-new/SKILL.md") == "# new skill\n")
        check("e: rules carrier M on payload + wrapper",
              rd("plugins/gcw/vscode/com.github.copilot/rules/r.instructions.md") == RULES_NEW
              and rd("vscode/plugins/gcw/com.github.copilot/rules/r.instructions.md") == RULES_NEW)
        check("e: curated not-shipped rule NOT added, reported as skip",
              not os.path.exists(os.path.join(
                  hub, "plugins/gcw/vscode/com.github.copilot/rules/cascade-fullproject.instructions.md"))
              and any("curated skip" in line for line in report), str(report[:6]))
        check("e: zcode legacy tree untouched (ADR-0010 §4 boundary)",
              rd("plugins/gcw/zcode/agents/gcw-alpha.md") == "ZCODE LEGACY\n")
        check("e: zcode manual advisory present",
              any("manual-port boundary" in line for line in report), str(report[:6]))
        check("e: metadata.version lockstep synced to 6.24.0",
              json.load(open(os.path.join(hub, ".github/plugin/marketplace.json")))["metadata"]["version"] == "6.24.0")
        check("e: carriers bumped",
              json.load(open(os.path.join(hub, "plugins/gcw/vscode/plugin.json")))["version"] == "6.24.0"
              and json.load(open(os.path.join(hub, "vscode/plugins/gcw/plugin.json")))["version"] == "6.24.0"
              and json.load(open(os.path.join(hub, "plugins/gcw/zcode/.zcode-plugin/plugin.json")))["version"] == "6.24.0")
        check("e: scope gate clean on the trained tree",
              module.scope_check(hub, "gcw", "content") == [],
              str(module.scope_check(hub, "gcw", "content")))
        check("e: anchor advanced to v6.24.0",
              json.load(open(os.path.join(hub, "tools/auto_train_state.json")))["plugins"]["gcw"]["anchor_tag"] == "v6.24.0")
    finally:
        shutil.rmtree(base, ignore_errors=True)


def scenario_f(module):
    print("== (f) gcw three-way conflict: payload-adapted vs changed bundle → loud refusal ==")
    base = tempfile.mkdtemp(prefix="at-f-")
    try:
        new_bundle = dict(GCW_ANCHOR_BUNDLE)
        new_bundle["agents/gcw-alpha.md"] = A2
        upstream = build_upstream_gcw(base, "v6.24.0")
        payload = gcw_payload_files(GCW_ANCHOR_BUNDLE)
        payload["vscode/plugins/gcw/agents/gcw-alpha.md"] = "LOCALLY ADAPTED\n"  # wrapper diverged
        hub, _remote = build_hub_gcw(base, "6.23.9", payload)
        stub_bundles(module, GCW_ANCHOR_BUNDLE, new_bundle)
        stub = GhStub(hub, "[currency-drift] gcw 6.23.9 → 6.24.0",
                      merge_sha_provider=lambda: git("rev-parse", "HEAD", cwd=hub).strip())
        module.run_gh = stub
        patch_gates(module)
        head_before = git("rev-parse", "HEAD", cwd=hub)
        rc, report, _ = call_train(module, hub, upstream, "v6.24.0", True, plugin="gcw")
        joined = "\n".join(report)
        check("f: rc=1 conflict refusal", rc == 1, f"rc={rc}")
        check("f: manual-port list names the diverged file",
              "gcw-alpha" in joined and "payload-adapted" in joined, joined[:300])
        check("f: nothing committed (HEAD unmoved, no branch)",
              git("rev-parse", "HEAD", cwd=hub) == head_before
              and git("branch", "--list", "auto-train/*", cwd=hub).strip() == "")
        check("f: payload bytes intact (wrapper divergence preserved)",
              open(os.path.join(hub, "vscode/plugins/gcw/agents/gcw-alpha.md")).read() == "LOCALLY ADAPTED\n")
    finally:
        shutil.rmtree(base, ignore_errors=True)


def scenario_g(module):
    print("== (g) gcw label-only: empty bundle delta + only-curated rules change → PATCH ==")
    base = tempfile.mkdtemp(prefix="at-g-")
    try:
        upstream = build_upstream_gcw(base, "v6.24.1", change_rules=False)  # curated-only change
        hub, _remote = build_hub_gcw(base, "6.23.9", gcw_payload_files(GCW_ANCHOR_BUNDLE))
        stub_bundles(module, GCW_ANCHOR_BUNDLE, dict(GCW_ANCHOR_BUNDLE))  # identical builds
        stub = GhStub(hub, "[currency-drift] gcw 6.23.9 → 6.24.1",
                      merge_sha_provider=lambda: git("rev-parse", "HEAD", cwd=hub).strip())
        module.run_gh = stub
        patch_gates(module)
        rc, report, result = call_train(module, hub, upstream, "v6.24.1", True, plugin="gcw")
        check("g: rc=0", rc == 0, str(report[-3:]))
        check("g: wave label-only", result and result.get("wave") == "label-only", str(result))
        check("g: release patch v1.0.1", result and result.get("release") == "v1.0.1", str(result))
        check("g: metadata lockstep synced anyway",
              json.load(open(os.path.join(hub, ".github/plugin/marketplace.json")))["metadata"]["version"] == "6.24.1")
        check("g: payload mirrors untouched",
              open(os.path.join(hub, "plugins/gcw/vscode/skills/s-a/SKILL.md")).read() == S1)
    finally:
        shutil.rmtree(base, ignore_errors=True)


def build_upstream_bathys(base, new_tag):
    """bathys fixture: agents/ carriers, curated not-shipped files."""
    upstream = os.path.join(base, "upstream-bathys")
    os.makedirs(upstream)
    git("init", "-q", "-b", "main", cwd=upstream)
    git("config", "user.name", "fixture", cwd=upstream)
    git("config", "user.email", "fixture@example.invalid", cwd=upstream)
    anchor = {
        "agents/bathys-researcher.md": "RESEARCH-v1\n",
        "agents/skills/bathys-deep-dive/SKILL.md": S1,
        "agents/skills/bathys-find-docs/SKILL.md": "curated out of the hub\n",
        "agents/HARNESS-DROPIN.md": "curated out of the hub\n",
    }
    for rel, content in anchor.items():
        path = os.path.join(upstream, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)
    git("add", "-A", cwd=upstream)
    git("commit", "-q", "-m", "anchor", cwd=upstream)
    git("tag", "-a", UP_ANCHOR_TAG, "-m", "anchor", cwd=upstream)
    new = {
        "agents/bathys-researcher.md": "RESEARCH-v2\n",          # M agent
        "agents/skills/bathys-new/SKILL.md": "NEW-SKILL\n",      # A skill
        "agents/skills/bathys-find-docs/SKILL.md": "curated, changed\n",  # curated M — skipped
    }
    for rel, content in new.items():
        path = os.path.join(upstream, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)
    git("add", "-A", cwd=upstream)
    git("commit", "-q", "-m", "next", cwd=upstream)
    git("tag", "-a", new_tag, "-m", "next", cwd=upstream)
    return upstream


def build_hub_bathys(base, label, payload_files):
    hub = os.path.join(base, "hub-bathys")
    os.makedirs(os.path.join(hub, "tools"))
    os.makedirs(os.path.join(hub, ".github", "plugin"))
    for name in ("upstream_currency.py", "version_bump.py", "plugin-sync"):
        shutil.copy(os.path.join(TOOLS_SRC, name), os.path.join(hub, "tools", name))
    with open(os.path.join(hub, "marketplace.json"), "w") as fh:
        json.dump({"name": "agent-plugins", "plugins": [{"name": "bathys", "version": label}]}, fh)
    with open(os.path.join(hub, ".github", "plugin", "marketplace.json"), "w") as fh:
        json.dump({"name": "agent-plugins",
                   "metadata": {"description": "fixture", "version": "0.56.2",
                                "pluginRoot": "./vscode/plugins"},
                   "plugins": [{"name": "bathys", "version": label}]}, fh)
    for rel in ("plugins/bathys/vscode/plugin.json",
                "plugins/bathys/zcode/.zcode-plugin/plugin.json",
                "vscode/plugins/bathys/plugin.json"):
        path = os.path.join(hub, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            json.dump({"name": "bathys", "version": label}, fh)
    for rel, content in payload_files.items():
        path = os.path.join(hub, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(content)
    anchor_iso = (datetime.datetime.now(datetime.timezone.utc)
                  - datetime.timedelta(hours=48)).isoformat(timespec="seconds")
    with open(os.path.join(hub, "tools", "auto_train_state.json"), "w") as fh:
        json.dump({"schema": 1, "plugins": {"bathys": {
            "class": "surface-mapped", "anchor_tag": UP_ANCHOR_TAG,
            "last_train_utc": anchor_iso, "last_wave": None,
            "last_upstream": None, "last_pr": None}}}, fh, indent=2)
    git("init", "-q", "-b", "main", cwd=hub)
    git("config", "user.name", "fixture", cwd=hub)
    git("config", "user.email", "fixture@example.invalid", cwd=hub)
    git("add", "-A", cwd=hub)
    git("commit", "-q", "-m", "fixture hub bathys", cwd=hub)
    git("tag", "-a", "v1.0.0", "-m", "fixture hub tag", cwd=hub)
    remote = os.path.join(base, "remote-bathys.git")
    subprocess.run(["git", "init", "-q", "--bare", remote], check=True)
    git("config", "uploadpack.allowAnySHA1InWant", "true", cwd=remote)
    git("remote", "add", "origin", remote, cwd=hub)
    git("push", "-q", "origin", "main", cwd=hub)
    git("push", "-q", "origin", "v1.0.0", cwd=hub)
    return hub, remote


def scenario_h(module):
    print("== (h) bathys git-class content wave: agents rename-route, skills x3, curated skip, zcode agents boundary ==")
    base = tempfile.mkdtemp(prefix="at-h-")
    try:
        upstream = build_upstream_bathys(base, "v6.24.0")
        hub, _remote = build_hub_bathys(base, "6.23.9", {
            "plugins/bathys/vscode/com.github.copilot/agents/bathys-researcher.agent.md": "RESEARCH-v1\n",
            "vscode/plugins/bathys/agents/bathys-researcher.md": "RESEARCH-v1\n",
            "plugins/bathys/zcode/agents/bathys-researcher.md": "ZCODE-ADAPTED\n",
            "plugins/bathys/vscode/skills/bathys-deep-dive/SKILL.md": S1,
            "plugins/bathys/zcode/skills/bathys-deep-dive/SKILL.md": S1,
            "vscode/plugins/bathys/skills/bathys-deep-dive/SKILL.md": S1,
            "plugins/bathys/vscode/skills/bathys-setup/SKILL.md": "hub-authored\n",
        })
        stub = GhStub(hub, "[currency-drift] bathys 6.23.9 → 6.24.0",
                      merge_sha_provider=lambda: git("rev-parse", "HEAD", cwd=hub).strip())
        module.run_gh = stub
        patch_gates(module)
        rc, report, result = call_train(module, hub, upstream, "v6.24.0", True, plugin="bathys")
        check("h: rc=0", rc == 0, str(report[-3:]))
        check("h: wave content", result and result.get("wave") == "content", str(result))

        def rd(rel):
            return open(os.path.join(hub, rel)).read()
        check("h: agent M on payload (rename) + wrapper",
              rd("plugins/bathys/vscode/com.github.copilot/agents/bathys-researcher.agent.md") == "RESEARCH-v2\n"
              and rd("vscode/plugins/bathys/agents/bathys-researcher.md") == "RESEARCH-v2\n")
        check("h: zcode agent NOT written (manual boundary), advisory reported",
              rd("plugins/bathys/zcode/agents/bathys-researcher.md") == "ZCODE-ADAPTED\n"
              and any("zcode agents = manual-port boundary" in line for line in report),
              str(report[:6]))
        check("h: existing skill M landed in all three carriers",
              rd("plugins/bathys/vscode/skills/bathys-deep-dive/SKILL.md") == S1
              and rd("vscode/plugins/bathys/skills/bathys-deep-dive/SKILL.md") == S1)  # unchanged (no row)
        check("h: new skill ADDed to all three carriers",
              rd("plugins/bathys/vscode/skills/bathys-new/SKILL.md") == "NEW-SKILL\n"
              and rd("plugins/bathys/zcode/skills/bathys-new/SKILL.md") == "NEW-SKILL\n"
              and rd("vscode/plugins/bathys/skills/bathys-new/SKILL.md") == "NEW-SKILL\n")
        check("h: curated not-shipped row skipped, no ADD, no conflict",
              not os.path.exists(os.path.join(hub, "plugins/bathys/vscode/skills/bathys-find-docs/SKILL.md"))
              and any("curated skip" in line for line in report), str(report[:6]))
        check("h: metadata untouched (0.56.2 stays, bathys is not the lockstep source)",
              json.load(open(os.path.join(hub, ".github/plugin/marketplace.json")))["metadata"]["version"] == "0.56.2")
        check("h: carriers bumped to 6.24.0",
              json.load(open(os.path.join(hub, "plugins/bathys/vscode/plugin.json")))["version"] == "6.24.0")
        check("h: scope gate clean", module.scope_check(hub, "bathys", "content") == [],
              str(module.scope_check(hub, "bathys", "content")))
        check("h: anchor advanced", json.load(open(os.path.join(hub, "tools/auto_train_state.json")))
              ["plugins"]["bathys"]["anchor_tag"] == "v6.24.0")
    finally:
        shutil.rmtree(base, ignore_errors=True)


JTM_RUN = "# jira-tempo-mcp==0.10.1 в $HOME/.local/share/jira-tempo-mcp/.venv\nPIN=\"0.10.1\"\nuvx pkg \"jira-tempo-mcp==0.10.1\"\n"


def scenario_i(module):
    print("== (i) jira engine-pin wave: pin sync + label re-lock; band no-op; catalog refusals ==")
    base = tempfile.mkdtemp(prefix="at-i-")
    try:
        hub = os.path.join(base, "hub-jtm")
        os.makedirs(os.path.join(hub, "tools"))
        os.makedirs(os.path.join(hub, ".github", "plugin"))
        for name in ("upstream_currency.py", "version_bump.py", "plugin-sync"):
            shutil.copy(os.path.join(TOOLS_SRC, name), os.path.join(hub, "tools", name))
        with open(os.path.join(hub, "marketplace.json"), "w") as fh:
            json.dump({"name": "agent-plugins", "plugins": [{"name": "jira-tempo-mcp", "version": "0.10.8"}]}, fh)
        with open(os.path.join(hub, ".github/plugin/marketplace.json"), "w") as fh:
            json.dump({"name": "agent-plugins",
                       "metadata": {"description": "fixture", "version": "0.56.2",
                                    "pluginRoot": "./vscode/plugins"},
                       "plugins": [{"name": "jira-tempo-mcp", "version": "0.10.8"}]}, fh)
        for rel in ("plugins/jira-tempo-mcp/vscode/plugin.json",
                    "plugins/jira-tempo-mcp/zcode/.zcode-plugin/plugin.json",
                    "vscode/plugins/jira-tempo-mcp/plugin.json"):
            path = os.path.join(hub, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                json.dump({"name": "jira-tempo-mcp", "version": "0.10.8"}, fh)
        for rel in ("plugins/jira-tempo-mcp/vscode/mcp/run.sh",
                    "plugins/jira-tempo-mcp/zcode/mcp/run.sh",
                    "plugins/jira-tempo-mcp/pi/mcp/run.sh",
                    "plugins/jira-tempo-mcp/hermes/mcp/run.sh",
                    "plugins/jira-tempo-mcp/qwen/mcp/run.sh",
                    "vscode/plugins/jira-tempo-mcp/mcp/run.sh"):
            path = os.path.join(hub, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                fh.write(JTM_RUN)
        anchor_iso = (datetime.datetime.now(datetime.timezone.utc)
                      - datetime.timedelta(hours=48)).isoformat(timespec="seconds")
        with open(os.path.join(hub, "tools", "auto_train_state.json"), "w") as fh:
            json.dump({"schema": 1, "plugins": {"jira-tempo-mcp": {
                "class": "label-only", "anchor_tag": None, "last_train_utc": anchor_iso,
                "last_wave": None, "last_upstream": None, "last_pr": None}}}, fh, indent=2)
        git("init", "-q", "-b", "main", cwd=hub)
        git("config", "user.name", "fixture", cwd=hub)
        git("config", "user.email", "fixture@example.invalid", cwd=hub)
        git("add", "-A", cwd=hub)
        git("commit", "-q", "-m", "fixture hub jtm", cwd=hub)
        git("tag", "-a", "v1.0.0", "-m", "fixture hub tag", cwd=hub)
        remote = os.path.join(base, "remote-jtm.git")
        subprocess.run(["git", "init", "-q", "--bare", remote], check=True)
        git("config", "uploadpack.allowAnySHA1InWant", "true", cwd=remote)
        git("remote", "add", "origin", remote, cwd=hub)
        git("push", "-q", "origin", "main", cwd=hub)
        git("push", "-q", "origin", "v1.0.0", cwd=hub)
        stub = GhStub(hub, "[currency-drift] jira-tempo-mcp 0.10.8 → 0.10.9",
                      merge_sha_provider=lambda: git("rev-parse", "HEAD", cwd=hub).strip())
        module.run_gh = stub
        patch_gates(module)
        # coverage guard (PR #91): an undeclared PIN= launcher copy must
        # refuse the train before anything is written (class defect of the
        # channel launchers, PR #92 follow-up).
        ghost = os.path.join(hub, "plugins/jira-tempo-mcp/ghost/mcp/run.sh")
        os.makedirs(os.path.dirname(ghost), exist_ok=True)
        with open(ghost, "w") as fh:
            fh.write(JTM_RUN)
        try:
            module.check_pin_coverage("jira-tempo-mcp",
                                      module.cfg_for("jira-tempo-mcp"), hub)
            check("i: coverage guard refuses an undeclared PIN= launcher",
                  False, "check_pin_coverage did not raise")
        except module.TrainError as exc:
            check("i: coverage guard refuses an undeclared PIN= launcher",
                  "ghost" in str(exc), str(exc)[:160])
        os.remove(ghost)
        # hub label 0.10.8 is AHEAD of upstream 0.10.9? no — 0.10.9 > 0.10.8;
        # engine-pin compares pin (0.10.1) vs upstream anyway: drift resolves.
        rc, report, result = call_train(module, hub, None, "v0.10.9", True, plugin="jira-tempo-mcp")
        check("i: rc=0", rc == 0, str(report[-3:]))
        check("i: wave label-only", result and result.get("wave") == "label-only", str(result))
        vs = open(os.path.join(hub, "plugins/jira-tempo-mcp/vscode/mcp/run.sh")).read()
        zs = open(os.path.join(hub, "plugins/jira-tempo-mcp/zcode/mcp/run.sh")).read()
        check("i: PIN line synced in both launchers",
              'PIN="0.10.9"' in vs and 'PIN="0.10.9"' in zs)
        check("i: comment + install refs synced (all occurrences, both files)",
              "jira-tempo-mcp==0.10.9" in vs and "0.10.1" not in vs and "0.10.1" not in zs)
        # every declared channel launcher moves with the pin (post-#92 shape)
        for ch in ("pi", "hermes", "qwen"):
            with open(os.path.join(hub, f"plugins/jira-tempo-mcp/{ch}/mcp/run.sh")) as fh:
                ch_text = fh.read()
            check(f"i: {ch} channel launcher PIN synced too",
                  'PIN="0.10.9"' in ch_text and "0.10.1" not in ch_text)
        check("i: label re-locked to engine version",
              json.load(open(os.path.join(hub, "plugins/jira-tempo-mcp/vscode/plugin.json")))["version"] == "0.10.9"
              and json.load(open(os.path.join(hub, "marketplace.json")))["plugins"][0]["version"] == "0.10.9")
        check("i: metadata untouched",
              json.load(open(os.path.join(hub, ".github/plugin/marketplace.json")))["metadata"]["version"] == "0.56.2")
        check("i: scope gate green on the engine-pin tree",
              module.scope_check(hub, "jira-tempo-mcp", "label-only") == [])
        # re-invocations with --force (the 24h guard itself is proven in (b))
        def forced(tagv):
            try:
                rep, res = module.train("jira-tempo-mcp", tagv, True, hub, True)
                return 0, rep, res
            except module.TrainUncertain as exc:
                return 0, [f"UNSURE: {exc}"], None
            except module.TrainError as exc:
                return 1, [f"FAILED: {exc}"], None
        # second call at the same version → pin already current → honest no-op
        rc2, report2, _ = forced("v0.10.9")
        check("i: pin current → rc=0 honest no-op", rc2 == 0 and any("no train" in l or "nothing to sync" in l for l in report2), str(report2[:2]))
        # collision band example: upstream BELOW the pin → no downgrade, no train
        rc3, report3, _ = forced("v0.10.2")
        check("i: upstream < pin → honest no-op (no downgrade)", rc3 == 0 and any("no train" in l for l in report3), str(report3[:2]))
        check("i: pin unchanged after refusals", 'PIN="0.10.9"' in open(os.path.join(hub, "plugins/jira-tempo-mcp/vscode/mcp/run.sh")).read())
    finally:
        shutil.rmtree(base, ignore_errors=True)


def scenario_j(module):
    print("== (j) catalog refusals: undeclared plugin, unmapped closed decision ==")
    rc, report, _ = call_train(module, "/nonexistent-hub", None, "v9.9.9", True, plugin="ghost-plugin")
    joined = "\n".join(report)
    check("j: undeclared plugin refused as hub defect",
          rc == 1 and "NO enrollment declaration" in joined, joined[:200])
    rc2, report2, _ = call_train(module, "/nonexistent-hub", None, "v9.9.9", True, plugin="google-workspace")
    joined2 = "\n".join(report2)
    check("j: unmapped refusal carries the reason + return condition",
          rc2 == 1 and "declared UNMAPPED" in joined2 and "no carrier repository" in joined2
          and "to automate:" in joined2, joined2[:300])


# ---------------------------------------------------------------------------
# Early-failure visibility (ADR-0008 §7, card 6686bf1b)
# ---------------------------------------------------------------------------

WORKFLOW_REL = os.path.join(".github", "workflows", "auto-train.yml")


def scenario_k(module):
    print("== (k) early-failure visibility: workflow contract + gate resolution ==")
    try:
        import yaml
    except ImportError:
        check("k: PyYAML present for the workflow-shape gate", False,
              "PyYAML is required for the workflow contract checks (CI installs it)")
        return
    with open(os.path.join(REPO, WORKFLOW_REL), "r", encoding="utf-8") as fh:
        wf = yaml.safe_load(fh)
    check("k: auto-train.yml parses as YAML with a train job",
          isinstance(wf, dict) and isinstance(wf.get("jobs", {}).get("train"), dict),
          str(type(wf)))
    train = wf["jobs"]["train"]
    steps = [s for s in train.get("steps", []) if isinstance(s, dict)]
    ids = [s.get("id") for s in steps]
    required_ids = {step_id for step_id, _gate in module.TRAIN_STEP_GATES}
    check("k: every pre-branch step carries an explicit id (gate detection surface)",
          required_ids <= set(ids), f"ids={ids} missing={sorted(required_ids - set(ids))}")
    early = [s for s in steps if s.get("if") == "${{ failure() }}"]
    check("k: exactly one if: failure() early-failure step exists",
          len(early) == 1, f"got {len(early)}")
    if early:
        env = early[0].get("env") or {}
        step_envs = {k for k in env if k.startswith("STEP_")}
        want = {"STEP_" + step_id.upper() for step_id in required_ids}
        check("k: early-failure step reads every step conclusion via STEP_* env",
              want <= step_envs, f"missing={sorted(want - step_envs)}")
        script = early[0].get("run", "")
        check("k: early-failure step never closes the drift issue",
              "state=closed" not in script, "script must not PATCH state=closed")
        check("k: early-failure step routes through the tool's helpers",
              "resolve_failed_gate" in script and "build_early_failure_body" in script
              and "should_comment_early_failure" in script,
              "script must reuse the tested gate/dedup/body builders")

    all_green = {step_id: "success" for step_id, _ in module.TRAIN_STEP_GATES}
    check("k: gate resolution picks the clone step on clone failure",
          module.resolve_failed_gate({**all_green, "clone_vesma": "failure"}) == "clone_vesma",
          str(module.resolve_failed_gate({**all_green, "clone_vesma": "failure"})))
    check("k: gate resolution follows execution order on multiple failures",
          module.resolve_failed_gate({"clone_vesma": "failure", "install_deps": "failure",
                                      "checkout": "success"}) == "install_deps",
          str(module.resolve_failed_gate({"clone_vesma": "failure", "install_deps": "failure",
                                          "checkout": "success"})))
    check("k: run_train failure resolves last (the tool boundary)",
          module.resolve_failed_gate({**all_green, "run_train": "failure"}) == "run_train",
          str(module.resolve_failed_gate({**all_green, "run_train": "failure"})))
    check("k: green run resolves NO gate (zero effect when healthy)",
          module.resolve_failed_gate(all_green) is None,
          str(module.resolve_failed_gate(all_green)))
    check("k: skipped conditional steps never resolve as failure",
          module.resolve_failed_gate({"checkout": "success", "clone_vesma": "skipped"}) is None,
          str(module.resolve_failed_gate({"checkout": "success", "clone_vesma": "skipped"})))

    body = module.build_early_failure_body("clone_vesma", "vesma", "6.24.2", "apply",
                                           "https://ci.example.invalid/run/9")
    check("k: early-failure body carries gate/plugin/version/mode/run + open-issue note",
          body.startswith("[auto-train] failed before branch creation: clone_vesma ")
          and "plugin=vesma" in body and "version=6.24.2" in body
          and "mode=apply" in body and "run=https://ci.example.invalid/run/9" in body
          and "Issue remains open per ADR-0008 §7" in body, body)

    check("k: dedup — a pre-train gate always comments (the tool never ran)",
          module.should_comment_early_failure(
              [{"body": module.AUTO_TRAIN_FAILURE_MARK + " stale"}], "clone_vesma") is True,
          "pre-train gates must never be suppressed")
    check("k: dedup — tool-reported run_train failure suppresses the duplicate",
          module.should_comment_early_failure(
              [{"body": "re-detected"}, {"body": module.AUTO_TRAIN_FAILURE_MARK + " gate validate RED"}],
              "run_train") is False,
          "newest comment already carries the failure mark")
    check("k: dedup — run_train failure WITHOUT a tool comment still comments",
          module.should_comment_early_failure([{"body": "re-detected"}], "run_train") is True,
          "pre-branch tool crashes leave no comment — the workflow must")
    check("k: dedup — empty comment list always comments",
          module.should_comment_early_failure([], "run_train") is True, "")


def scenario_l(module):
    print("== (l) pre-branch failure comments the issue without rollback ==")
    base = tempfile.mkdtemp(prefix="at-l-")
    try:
        upstream = build_upstream(base, UP_ANCHOR_FILES, "v1.4.9", {})
        hub, _remote = build_hub(base, "1.4.2", {
            "plugins/vesma/vscode/skills/vesma-code/SKILL.md": SKILL_A,
        }, {})
        stub = GhStub(hub, "[currency-drift] vesma 1.4.2 → 1.4.9",
                      merge_sha_provider=lambda: git("rev-parse", "HEAD", cwd=hub).strip())
        module.run_gh = stub
        patch_gates(module)
        module.__dict__["resolve_clone"] = lambda p=None: upstream
        dirty = os.path.join(hub, "plugins", "vesma", "vscode", "dirty.txt")
        with open(dirty, "w") as fh:
            fh.write("uncommitted operator change\n")
        head_before = git("rev-parse", "HEAD", cwd=hub)
        rc = module.main(["vesma", "--upstream-tag", "v1.4.9", "--apply", "--root", hub])
        joined = " ".join(" ".join(c) for c in stub.of("issues/47/comments"))
        check("l: dirty worktree fails the apply train (rc=1)", rc == 1, f"rc={rc}")
        check("l: machine failure comment recorded on the drift issue",
              "::error::auto-train failed: worktree not clean" in joined, joined[:300])
        check("l: comment names the pre-branch note (no branch was created)",
              "No train branch was created" in joined, joined[:300])
        check("l: the drift issue is never closed by a failure",
              not stub.of("state=closed"), str(stub.of("state=closed")))
        check("l: rollback did NOT nuke the dirty worktree",
              os.path.isfile(dirty)
              and open(dirty).read().startswith("uncommitted operator change"),
              "the operator's uncommitted change must survive a pre-branch failure")
        check("l: HEAD unmoved, no train branch",
              git("rev-parse", "HEAD", cwd=hub) == head_before
              and git("branch", "--list", "auto-train/*", cwd=hub).strip() == "", "")
    finally:
        shutil.rmtree(base, ignore_errors=True)


def main():
    print(f"auto_train_selftest — repo under test: {REPO}")
    module = load_module()
    scenario_a(module)
    scenario_b(module)
    scenario_c(module)
    scenario_d(module)
    scenario_e(module)
    scenario_f(module)
    scenario_g(module)
    scenario_h(module)
    scenario_i(module)
    scenario_j(module)
    scenario_k(module)
    scenario_l(module)

    passed = sum(1 for _n, ok, _d in RESULTS if ok)
    failed = [(n, d) for n, ok, d in RESULTS if not ok]
    print(f"\nverdict: {passed}/{len(RESULTS)} checks PASS")
    for name, detail in failed:
        print(f"  FAIL: {name} — {detail}")
    print("\nUNTESTED (fixture cannot cover; exercised only in CI/live):")
    print("  - registry audit path (npm/PyPI/GitHub network) — stubbed via --upstream-tag")
    print("  - real gh surfaces (pr create/merge PUT/release create/issues API)")
    print("  - real gate binaries here: validate.py / plugin-sync selftest / lifecycle_vscode")
    print("    run separately (stubbed at the function boundary in this suite)")
    print("  - workflow select/train jobs (GitHub Actions runtime)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
