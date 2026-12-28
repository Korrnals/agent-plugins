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


def call_train(module, hub, upstream, tag, apply_mode):
    module.__dict__["resolve_clone"] = lambda: upstream
    try:
        report, result = module.train(
            "vesma", tag, apply_mode, hub, force=False)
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

        # daily guard: second train same day must refuse
        module.run_gh = stub
        rc2, report2, _ = call_train(module, hub, upstream, "1.4.6", apply_mode=True)
        check("b: daily guard blocks second same-day train (rc=1)", rc2 == 1, str(report2[:2]))
        check("b: guard message present", any("daily guard" in line for line in report2), str(report2[:2]))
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


def main():
    print(f"auto_train_selftest — repo under test: {REPO}")
    module = load_module()
    scenario_a(module)
    scenario_b(module)
    scenario_c(module)
    scenario_d(module)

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
