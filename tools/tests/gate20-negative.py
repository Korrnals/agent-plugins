#!/usr/bin/env python3
"""Negative tests for validate.py gate 20 (zcode composition integrity).
Run: /usr/bin/python3 tools/tests/gate20-negative.py
Exits 0 when every case behaves as contracted in ADR-0003 §1 / gate 20."""
import importlib.util, json, sys, tempfile, pathlib

HERE = pathlib.Path(__file__).resolve().parent
VALIDATE = HERE.parent / "validate.py"
if not VALIDATE.is_file():  # allow running from /tmp copies against a worktree
    VALIDATE = pathlib.Path("/var/home/abyss/LABs/MCP/agent-plugins/wt/entity-binding/tools/validate.py")
spec = importlib.util.spec_from_file_location("validate", str(VALIDATE))
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)

results = []

def run_case(name, mutate, expect_substrs, write_manifest=True):
    v.errors.clear()
    root = pathlib.Path(tempfile.mkdtemp(prefix="gate20-"))
    zdir = root / "plugins" / "p" / "zcode"
    (zdir / ".zcode-plugin").mkdir(parents=True)
    mut = {"name": "p", "version": "1.0.0", "skills": "./skills"}
    mutate(zdir, mut)
    if write_manifest:
        (zdir / ".zcode-plugin" / "plugin.json").write_text(json.dumps(mut))
    v.ROOT = root
    v.check_zcode_composition(zdir)
    got = "\n".join(v.errors)
    ok = (not v.errors) if not expect_substrs else all(s in got for s in expect_substrs)
    results.append((name, ok, got))

def mk_skill(z, n="s1"):
    d = z / "skills" / n
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text("---\nname: %s\ndescription: d\n---\nbody\n" % n)

def mk_agents(z):
    d = z / "agents"
    d.mkdir(parents=True, exist_ok=True)
    (d / "a.md").write_text("---\nname: a\ndescription: d\n---\nbody\n")

def mk_cmds(z):
    d = z / "commands"
    d.mkdir(parents=True, exist_ok=True)
    (d / "c.md").write_text("hello $ARGUMENTS\n")

# 1. clean baseline: declared skills + content
run_case("clean", lambda z, m: mk_skill(z), [])
# 2. present but undeclared agents dir
run_case("undeclared-agents", lambda z, m: (mk_skill(z), mk_agents(z)),
         ["'agents/' directory present but not declared"])
# 3. declared skills, directory missing
run_case("dead-declaration", lambda z, m: None,
         ["declared but the path does not exist"])
# 4. declared skills, directory present but no SKILL.md-shaped content
run_case("empty-declaration", lambda z, m: ((z / "skills").mkdir(), (z / "skills" / "x.txt").write_text("x")),
         ["carries no loadable content"])
# 5. escape form declaration
run_case("escape-path", lambda z, m: m.update({"skills": "../outside"}),
         ["must be a relative path inside the instance"])
# 6. absolute form declaration
run_case("absolute-path", lambda z, m: m.update({"skills": "/etc"}),
         ["must be a relative path inside the instance"])
# 7. dot-only declaration refused (F-6)
run_case("dot-declaration", lambda z, m: m.update({"skills": "."}),
         ["must be a relative path inside the instance"])
# 8. redundant "././" normalizes — no false positive (F-6)
run_case("dotdot-slash-normalizes", lambda z, m: (mk_skill(z), m.update({"skills": "././skills"})), [])
# 9. nested declaration resolves and is populated (google-workspace form)
def nested(z, m):
    d = z / ".zcode-plugin" / "commands"
    d.mkdir(parents=True, exist_ok=True)
    (d / "c.md").write_text("---\nname: c\ndescription: d\n---\n")
    m["commands"] = "./.zcode-plugin/commands"
    mk_skill(z)
run_case("nested-ok", nested, [])
# 10. nested commands declaration + stray top-level commands/ -> exactly one
#     undeclared error fires (reviewer F-4 negative scenario)
def nested_stray(z, m):
    nested(z, m)
    mk_cmds(z)
run_case("nested-plus-stray", nested_stray,
         ["'commands/' directory present but not declared"])
# 11. array declaration form (documented zcode field form)
def arr(z, m):
    mk_skill(z, "s1"); mk_skill(z, "s2")
    (z / "extra-skills" ).mkdir(exist_ok=True)
    m["skills"] = ["./skills"]
run_case("array-ok", arr, [])
# 12. hooks declared at the standard file -> clean (redundant per docs, passes)
def hooks_ok(z, m):
    mk_skill(z)
    d = z / "hooks"; d.mkdir()
    (d / "hooks.json").write_text(json.dumps({"hooks": {"Stop": []}}))
    m["hooks"] = "./hooks/hooks.json"
run_case("hooks-declared-standard", hooks_ok, [])
# 12b. hooks auto-discovery: undeclared hooks/ with valid standard payload -> clean
def hooks_auto(z, m):
    mk_skill(z)
    d = z / "hooks"; d.mkdir()
    (d / "hooks.json").write_text(json.dumps({"hooks": {}}))
run_case("hooks-auto-discovery-ok", hooks_auto, [])
# 12c. undeclared hooks/ without the standard payload -> content error
def hooks_dead_dir(z, m):
    mk_skill(z)
    d = z / "hooks"; d.mkdir()
    (d / "run.sh").write_text("#!/bin/sh\n")
run_case("hooks-no-standard-payload", hooks_dead_dir,
         ["hooks/hooks.json is missing"])
# 12d. declaration to a missing hooks file -> dead declaration
def hooks_dead(z, m):
    mk_skill(z)
    m["hooks"] = "./hooks/hooks.json"
run_case("hooks-dead", hooks_dead, ["does not exist"])
# 12e. custom hooks declaration covers the dir (scripts-only hooks/ is legal)
def hooks_custom(z, m):
    mk_skill(z)
    (z / "hooks").mkdir()
    (z / "hooks" / "run.sh").write_text("#!/bin/sh\n")
    (z / "other-hooks.json").write_text(json.dumps({"hooks": {}}))
    m["hooks"] = "./other-hooks.json"
run_case("hooks-custom-covers-dir", hooks_custom, [])
# 12f. N-1 cross-key suppression: skills declared at './agents' must NOT
#      license an undeclared agents/ directory
def crosskey(z, m):
    mk_skill(z); mk_agents(z)
    m["skills"] = "./agents"
run_case("cross-key-suppression", crosskey,
         ["'agents/' directory present but not declared"])
# 12g. N-4 child coverage: ./agents/sub declared, stray agents/other -> error
def partial_children(z, m):
    mk_skill(z)
    (z / "agents" / "sub").mkdir(parents=True)
    (z / "agents" / "sub" / "a.md").write_text("x\n")
    (z / "agents" / "other").mkdir()
    (z / "agents" / "other" / "b.md").write_text("y\n")
    m["agents"] = "./agents/sub"
run_case("partial-children-drift", partial_children,
         ["children not covered"])
# 13. agents declared + populated -> clean
def both(z, m):
    m["agents"] = "./agents"
    mk_skill(z); mk_agents(z)
run_case("declared-agents-ok", both, [])
# 14. missing manifest -> silent (no double-report class, F-5)
run_case("missing-manifest-silent", lambda z, m: mk_skill(z), [],
         write_manifest=False)

fails = [r for r in results if not r[1]]
for name, ok, got in results:
    print(("PASS" if ok else "FAIL"), name, ("| " + got[:200] if not ok else ""))
sys.exit(1 if fails else 0)
