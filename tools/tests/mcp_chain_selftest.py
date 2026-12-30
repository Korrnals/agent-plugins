#!/usr/bin/env python3
"""mcp_chain_selftest.py — fixture scenarios for the OS-aware launcher chains.

Zero network, zero writes outside a temp dir: every scenario materializes a
stub PATH (fake uname / wsl.exe / wslpath / cygpath) and a marker launcher
script, runs the generated chain via bash -c and asserts which branch executed
(or which OSV-* error fired). Mirrors the Windows/WSL/Git Bash/macOS matrix of
tools/mcp_chain.py. Run: python3 -I tools/tests/mcp_chain_selftest.py
"""

import os
import shutil
import stat
import subprocess
import sys
import tempfile

TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOOLS)
import mcp_chain  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name} :: {detail}")


def make_env(base, name, uname, bins):
    """base dir gets mcp/probe.sh marker; bins = {name: script-body} stubs.
    Each scenario owns an isolated stub dir so presence/absence is per-scenario."""
    mcp = os.path.join(base, "mcp")
    os.makedirs(mcp, exist_ok=True)
    probe = os.path.join(mcp, "probe.sh")
    with open(probe, "w") as fh:
        fh.write('#!/usr/bin/env bash\necho "RAN $0 $*" >> "$MARKER"\n')
    os.chmod(probe, 0o755)
    stub = os.path.join(base, "stub-" + name)
    os.makedirs(stub, exist_ok=True)
    with open(os.path.join(stub, "uname"), "w") as fh:
        fh.write(f'#!/bin/sh\necho {uname}\n')
    os.chmod(os.path.join(stub, "uname"), 0o755)
    for name, body in bins.items():
        p = os.path.join(stub, name)
        with open(p, "w") as fh:
            fh.write(body)
        os.chmod(p, 0o755)
    return stub


WSL_EXE = ('#!/usr/bin/env bash\n'
           '# wsl.exe --exec CMD args... == run CMD inside the distro\n'
           'echo WSL "$@" >> "$MARKER"\n'
           '[ "$1" = "--exec" ] && shift\n'
           'exec "$@"\n')
WSLPATH = ('#!/usr/bin/env bash\n'
           'if [ "$1" = "-u" ]; then shift; fi\n'
           'case "$1" in [A-Za-z]:*|/c/Users*) echo "$FAKE_WSLP" ;; '
           '*) echo "$1" ;; esac\n')
CYGPATH = ('#!/usr/bin/env bash\nif [ "$1" = "-w" ]; then shift; fi\n'
           'printf %s "$*"\n')


def run(chain, env_extra):
    env = dict(os.environ)
    env.update(env_extra)
    return subprocess.run(["bash", "-c", chain], capture_output=True, text=True, env=env, timeout=30)


def scenario(label, chain, stub, base, expect_rc=0, expect_in_marker=None,
             expect_err=None, extra_env=None):
    marker = os.path.join(base, "marker-" + label[:24].replace(" ", "_"))
    env = {"PATH": stub + ":/usr/bin:/bin", "MARKER": marker}
    if extra_env:
        env.update(extra_env)
    r = run(chain, env)
    out = open(marker).read() if os.path.exists(marker) else ""
    ok = r.returncode == expect_rc
    if ok and expect_in_marker is not None:
        ok = expect_in_marker in out
    if ok and expect_err is not None:
        ok = expect_err in (r.stderr or "")
    check(label, ok, f"rc={r.returncode} stderr={r.stderr[:160]!r} marker={out[:160]!r}")


def main():
    print("== mcp_chain selftest ==")
    for base_c in range(1):
        base = tempfile.mkdtemp(prefix="mcpchain-")
        try:
            stub_linux = make_env(base, "linux", "Linux", {})
            stub_mac = make_env(base, "mac", "Darwin", {})
            stub_wsl = make_env(base, "wsl", "Linux", {"wslpath": WSLPATH})
            stub_gb = make_env(base, "gb", "MINGW64_NT-10.0-19045",
                              {"wsl.exe": WSL_EXE, "wslpath": WSLPATH, "cygpath": CYGPATH})
            stub_gb_nowsl = make_env(base, "gbnowsl", "MINGW64_NT-10.0-19045",
                                     {"cygpath": CYGPATH})
            stub_l_nows = make_env(base, "lnows", "Linux", {})
            probe = os.path.join(base, "mcp", "probe.sh")
            script = "probe.sh"

            # (1) Linux plain path
            ch = mcp_chain.chain_single(base, script, ["a1", "a2"]).replace("mcp/probe.sh", "mcp/probe.sh")
            scenario("linux: plain path execs the launcher with args",
                     ch, stub_linux, base, expect_in_marker=f"RAN {probe} a1 a2")

            # (2) macOS plain path
            scenario("macos: plain path execs the launcher",
                     ch, stub_mac, base, expect_in_marker=f"RAN {probe} a1 a2")

            # (3) WSL bash (uname Linux) receiving a C:\\ plugin root
            ch = mcp_chain.chain_single("C:\\Users\\p\\plugins\\vesma", script)
            scenario("wsl-bash: drive-letter root translated via wslpath",
                     ch, stub_wsl, base, expect_in_marker=f"RAN {probe}",
                     extra_env={"FAKE_WSLP": probe})

            # (4) Git Bash host routes whole interpreter into WSL
            ch = mcp_chain.chain_single("/c/Users/p/plugins/bathys", script, ["gmail"])
            scenario("gitbash: wsl.exe --exec /bin/bash -- <translated path> <args>",
                     ch, stub_gb, base,
                     expect_in_marker=f"WSL --exec /bin/bash -- {probe} gmail\nRAN {probe} gmail",
                     extra_env={"FAKE_WSLP": probe})

            # (5) Windows without WSL → OSV-W1 loud refusal
            ch = mcp_chain.chain_single("/c/Users/x/plugins/vesma", script)
            scenario("gitbash-nowsl: OSV-W1 refusal, exit 1", ch, stub_gb_nowsl, base,
                     expect_rc=1, expect_err="OSV-W1")

            # (6) Linux shell stuck with C:\\ path and no wslpath → OSV-W2
            ch = mcp_chain.chain_single("C:\\Users\\x\\plugins\\vesma", script)
            scenario("linux-wslpath-missing: OSV-W2 refusal, exit 1", ch, stub_l_nows, base,
                     expect_rc=1, expect_err="OSV-W2")

            # (7) candidate chains: second root wins, extras forwarded
            cands = ["/nonexistent-root", base, "/also-missing"]
            ch = mcp_chain.chain_candidates(cands, script, ["x1"])
            scenario("candidates: first existing root wins with extras",
                     ch, stub_linux, base, expect_in_marker=f"RAN {probe} x1")

            # (8) candidate chains: none found → OSV-NF
            ch = mcp_chain.chain_candidates(["/nope-a", "/nope-b"], script)
            scenario("candidates: nothing found → OSV-NF exit 1",
                     ch, stub_linux, base, expect_rc=1, expect_err="OSV-NF")

            # (9) manifest audit: every shipped chain carries the marker
            root = os.path.dirname(TOOLS)
            bad, total = [], 0
            for plugin in ("vesma", "bathys", "a2a-orchestrator", "google-workspace", "jira-tempo-mcp"):
                for rel_m in ("zcode/.zcode-plugin/plugin.json", "zcode/mcp.json",
                              "vscode/mcp.json", "vscode/.mcp.json", "pi/mcp.json",
                              "hermes/mcp.json", "qwen/qwen-extension.json"):
                    p = os.path.join(root, "plugins", plugin, rel_m)
                    if not os.path.isfile(p):
                        continue
                    import json
                    srv = (json.load(open(p)) or {}).get("mcpServers") or {}
                    for name, s in srv.items():
                        if s.get("command") in ("bash", "sh"):
                            total += 1
                            args = s.get("args") or []
                            if not (args and args[0] == "-c" and mcp_chain.MARKER in args[1]):
                                bad.append(f"{plugin}/{rel_m}:{name}")
            check(f"manifests: all {total} bash launchers route through osvr", not bad, str(bad[:6]))
        finally:
            shutil.rmtree(base, ignore_errors=True)
    print(f"\nverdict: {PASS}/{PASS + FAIL} checks {'PASS' if FAIL == 0 else 'FAIL'}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
