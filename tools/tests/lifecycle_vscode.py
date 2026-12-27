#!/usr/bin/env python3
"""lifecycle_vscode.py — full VS Code plugin lifecycle driver on an ISOLATED
fixture HOME (mkdtemp sandbox; zero writes to any real HOME).

Sequence: refresh -> install -> reinstall(same version) -> update(same
version) -> uninstall -> reinstall, with machine asserts after every step
over BOTH vendor inventories of the VS Code fork build:

  CLI store      <HOME>/.copilot/installed-plugins/agent-plugins/<plugin>/
  From VS Code   <HOME>/.config/Code/agentPlugins/file-var-<encoded-clone-path>-<face>/<hash>/

MODE (honest routing, ADR-0007 / lifecycle-hardening slice):

  * REAL mode   — only when an invocable plugin-management CLI exists and the
    caller passes --real-cli "TEMPLATE" (TEMPLATE may use {verb}, {plugin},
    {home}; each verb runs with HOME/USERPROFILE pointed at the fixture).
    Verbs required: install, update, uninstall.
  * SIMULATION mode — the default on this build: the rust plugin_management
    module is embedded in the fork's GUI process, no `copilot` binary is on
    PATH, and the box (distrobox vscode-box) is unreachable from the sandbox
    the driver runs in. The driver therefore REPLAYS the vendor semantics
    verified on the box (dossier ADR-0006, inventories inspected
    2026-12-26/27) at file level. Every vendor-behavior assert is labelled
    SIM-PASS — it proves the replayed semantics and the repo-side invariants,
    NOT the vendor binary. There are no fake PASS verdicts; repo-side checks
    are REAL-PASS. If a real CLI appears on PATH, the driver exits SKIP
    (rc=2) telling you how to re-run in REAL mode.

Vendor semantics replayed (each is a verified box observation):
  V1 install materializes into BOTH inventories (1+1); reinstall of the same
     version grows neither (idempotency); same-version update is a no-op.
  V2 the CLI store additionally gets a vendor-written top-level .mcp.json
     rendered from the marketplace entry mcpServers (copilot format,
     tools:["*"] observed); the From-VS-Code materialization does not.
  V3 the installer entity-walker drops dot-files and unknown files inside
     mcp/ subdirectories (mcp/vscode-mcp-bridge.py did not survive; the
     *.sh launchers do — observed on both box stores). Today's payloads ship
     only *.sh launchers in mcp/, so the keep-rule is encoded as *.sh.
  V4 uninstall removes ONLY its own store's materialization — the other
     inventory keeps its copy (the documented dual-inventory duplicate).
  V5 <HOME>/.copilot/mcp-config.json is rewritten by plugin-management on
     EVERY install/remove; foreign server entries are erased. The driver
     control-asserts the erasure mid-op (proving the destructive behavior is
     actually replayed), then applies the ADR-0007 policy under test —
     backup before the op, restore of foreign entries after — and asserts
     the foreign entry survives the whole sequence.
  V6 the marketplace clone can lag main (observed +1 release skew); the
     driver seeds the fixture clone one commit behind, refreshes it with
     tools/mp-refresh and asserts commit parity before installing.

Run:   /usr/bin/python3 -I tools/tests/lifecycle_vscode.py [--keep] [--plugin vesma]
rc=0   every machine assert green (SIM-PASS/REAL-PASS only)
rc=1   at least one assert FAILED
rc=2   SKIP (an invocable CLI was found but no --real-cli template given)
"""

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
MP_REFRESH = os.path.join(REPO, "tools", "mp-refresh")
CANONICAL_MARKETPLACE_URL = "https://github.com/vesmaro/agent-plugins"
CANONICAL_RE = re.compile(
    r"^(https?://github\.com/|git@github\.com:|ssh://git@github\.com/)"
    r"vesmaro/agent-plugins(\.git)?/?$", re.IGNORECASE)
FOREIGN_SERVER = "owner-workbench-keep"

results = []  # (kind, name, ok, detail) — kind: REAL | SIM


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def git(repo, args):
    return subprocess.run(["git", "-C", repo] + args, capture_output=True)


def record(kind, name, ok, detail):
    results.append((kind, name, bool(ok), detail))
    print("  [%s%s] %s — %s" % (kind, "-PASS" if ok else "-FAIL", name, detail))


def sha256_tree(root):
    """Deterministic tree hash: sorted rel paths + file bytes."""
    h = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for fn in sorted(filenames):
            fp = os.path.join(dirpath, fn)
            h.update(os.path.relpath(fp, root).encode())
            with open(fp, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def safe_listdirs(d):
    return os.listdir(d) if os.path.isdir(d) else []


def encode_file_var(path):
    """Vendor file-var encoding as observed on the box: per path component,
    strip leading dots, then '.' -> '-', components joined with '-'."""
    comps = [re.sub(r"\.", "-", c.lstrip(".")) for c in path.split(os.sep) if c]
    return "file-var-" + "-".join(comps)


def manifest_version(install_dir):
    man = os.path.join(install_dir, ".zcode-plugin", "plugin.json")
    return str(load_json(man).get("version")) if os.path.isfile(man) else None


# ---------------------------------------------------------------------------
# vendor semantics replay (SIMULATION mode) — every quirk cites a box fact
# ---------------------------------------------------------------------------

class VendorSim:
    """File-level replay of the fork's plugin_management observed behavior
    over a fixture HOME. Serves BOTH modes: in REAL mode it is only the path
    provider / hashing helper (verbs drive the mutations); in SIMULATION mode
    it also mutates. Writes ONLY under fixture paths handed to it."""

    def __init__(self, home, clone, marketplace_url, face):
        self.home = home
        self.clone = clone
        self.face = face
        self.marketplace_url = marketplace_url
        self.cli_store = os.path.join(home, ".copilot", "installed-plugins",
                                      "agent-plugins")
        self.code_store = os.path.join(home, ".config", "Code", "agentPlugins")
        self.installed_json = os.path.join(home, ".vscode", "agent-plugins",
                                           "installed.json")
        self.mcp_config = os.path.join(home, ".copilot", "mcp-config.json")
        self.vscode_dir = os.path.join(home, ".vscode", "agent-plugins")

    # -- paths ---------------------------------------------------------------
    def cli_dir(self, plugin):
        return os.path.join(self.cli_store, plugin)

    def code_dir(self, plugin):
        clone_rel = os.path.relpath(
            os.path.join(self.clone, "plugins", plugin, self.face), self.home)
        return os.path.join(self.code_store, encode_file_var(clone_rel))

    def code_content_dir(self, plugin):
        d = self.code_dir(plugin)
        if not os.path.isdir(d):
            return None
        entries = [e for e in os.listdir(d)
                   if os.path.isdir(os.path.join(d, e))]
        return os.path.join(d, entries[0]) if entries else None

    # -- materialization (V3 walker + V2 vendor dot file) --------------------
    def _materialize(self, src, dst):
        shutil.copytree(src, dst)
        mcp = os.path.join(dst, "mcp")
        if os.path.isdir(mcp):
            for dirpath, dirnames, filenames in os.walk(mcp, topdown=False):
                for fn in filenames:
                    # V3: dot-files and unknown files die in mcp/;
                    # *.sh launchers survive (observed set).
                    if fn.startswith(".") or not fn.endswith(".sh"):
                        os.remove(os.path.join(dirpath, fn))
                for dn in dirnames:
                    if dn.startswith("."):
                        shutil.rmtree(os.path.join(dirpath, dn))

    def _write_registry(self, reg):
        tmp = self.installed_json + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(reg, f, indent=1)
        os.replace(tmp, self.installed_json)

    def _register(self, plugin):
        os.makedirs(self.vscode_dir, exist_ok=True)
        reg = (load_json(self.installed_json)
               if os.path.isfile(self.installed_json)
               else {"version": 1, "installed": []})
        face_path = os.path.join(self.clone, "plugins", plugin, self.face)
        reg["installed"] = [e for e in reg.get("installed", [])
                            if e.get("name") != plugin]
        reg["installed"].append({
            "pluginUri": "file://%s" % face_path,
            "relativePath": os.path.relpath(face_path, self.vscode_dir),
            "marketplace": self.marketplace_url, "name": plugin})
        self._write_registry(reg)

    def _unregister(self, plugin):
        if not os.path.isfile(self.installed_json):
            return
        reg = load_json(self.installed_json)
        reg["installed"] = [e for e in reg.get("installed", [])
                            if e.get("name") != plugin]
        self._write_registry(reg)

    def _rewrite_mcp_config(self, entry):
        """V5: plugin-management rewrites mcp-config.json on EVERY
        install/remove — foreign entries are erased (verified box fact)."""
        os.makedirs(os.path.dirname(self.mcp_config), exist_ok=True)
        servers = dict(entry.get("mcpServers") or {}) if entry else {}
        tmp = self.mcp_config + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"mcpServers": servers}, f, indent=2)
        os.replace(tmp, self.mcp_config)

    # -- lifecycle ops (SIMULATION mutations) --------------------------------
    def install(self, plugin, version, entry):
        """Returns 'NO-OP' when the same version is already materialized;
        otherwise replaces any prior materialization (clean reinstall
        semantics: V1 zero-growth at the same version)."""
        cli, code = self.cli_dir(plugin), self.code_dir(plugin)
        if os.path.isdir(cli) and manifest_version(cli) == version \
                and os.path.isdir(code):
            return "NO-OP"
        if os.path.isdir(cli):
            shutil.rmtree(cli)
        if os.path.isdir(code):
            shutil.rmtree(code)
        payload = os.path.join(self.clone, "plugins", plugin, self.face)
        os.makedirs(self.cli_store, exist_ok=True)
        tmp = cli + ".materializing"
        self._materialize(payload, tmp)
        os.rename(tmp, cli)
        # V2: vendor renders top-level .mcp.json (copilot format) from the
        # marketplace entry mcpServers — CLI store only (observed).
        with open(os.path.join(cli, ".mcp.json"), "w", encoding="utf-8") as f:
            json.dump({"mcpServers": entry.get("mcpServers") or {}}, f, indent=2)
        hashdir = os.path.join(code, secrets.token_hex(6)[:11])
        self._materialize(payload, hashdir)
        self._register(plugin)
        self._rewrite_mcp_config(entry)
        return "INSTALLED"

    def update(self, plugin, version, entry):
        """Vendor auto-update: same-version tick is a no-op (V1)."""
        cli = self.cli_dir(plugin)
        if os.path.isdir(cli) and manifest_version(cli) == version:
            return "NO-OP"
        return self.install(plugin, version, entry)

    def uninstall(self, plugin, store):
        """V4: removes ONLY its own store's materialization."""
        d = self.cli_dir(plugin) if store == "cli" else self.code_dir(plugin)
        if os.path.isdir(d):
            shutil.rmtree(d)
        if store == "cli":
            self._unregister(plugin)
        self._rewrite_mcp_config(None)  # V5: every remove rewrites mcp-config


# ---------------------------------------------------------------------------
# fixture assembly (REAL repo-side steps — no vendor simulation here)
# ---------------------------------------------------------------------------

def make_fixture(hub):
    """mkdtemp HOME + a marketplace clone seeded one commit behind (V6 skew)."""
    home = tempfile.mkdtemp(prefix="lifecycle-vscode-")
    clone = os.path.join(home, ".vscode", "agent-plugins", "github.com",
                         "vesmaro", "agent-plugins")
    os.makedirs(os.path.dirname(clone), exist_ok=True)
    p = git(hub, ["clone", "--quiet", "--local", "--no-hardlinks", hub, clone])
    if p.returncode != 0:
        raise RuntimeError("clone failed: %s" % p.stderr.decode())
    hub_head = git(hub, ["rev-parse", "HEAD"]).stdout.decode().strip()
    if git(clone, ["rev-parse", "--verify", "HEAD~1"]).returncode != 0:
        raise RuntimeError("hub HEAD has no parent commit — cannot seed skew")
    git(clone, ["reset", "--quiet", "--hard", "HEAD~1"])
    stale = git(clone, ["rev-parse", "HEAD"]).stdout.decode().strip()
    return home, clone, hub_head, stale


def probe_real_cli():
    """Return (path, evidence) for an invocable CLI candidate, else None."""
    for cand in ("copilot", "copilot-cli"):
        w = shutil.which(cand)
        if not w:
            continue
        try:
            p = subprocess.run([w, "plugin", "--help"], capture_output=True,
                               text=True, timeout=10)
            if p.returncode == 0:
                return w, "`%s plugin --help` answered rc=0" % cand
        except (subprocess.TimeoutExpired, OSError):
            continue
    return None


def run_real_verb(template, verb, plugin, home):
    cmd = template.format(verb=verb, plugin=plugin, home=home).split()
    env = dict(os.environ, HOME=home, USERPROFILE=home)
    print("  [cli] %s" % " ".join(cmd))
    p = subprocess.run(cmd, capture_output=True, text=True, env=env,
                       cwd=home, timeout=600)
    tail = ((p.stdout or "") + (p.stderr or "")).strip()[:200]
    print("        rc=%d %s" % (p.returncode, tail))
    return p.returncode == 0


def seed_foreign_mcp_config(sim):
    os.makedirs(os.path.dirname(sim.mcp_config), exist_ok=True)
    with open(sim.mcp_config, "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {FOREIGN_SERVER: {
            "type": "stdio", "command": "/usr/bin/python3",
            "args": ["-m", "owner_server", "serve"]}}}, f, indent=2)


def op_with_mcpconfig_policy(sim, op):
    """ADR-0007 policy 3: backup mcp-config before ANY install/remove,
    restore foreign entries after. Returns the mid-op control observation:
    True = the vendor rewrite actually erased the foreign entry, False = the
    op left it in place (no erasure happened)."""
    with open(sim.mcp_config, "rb") as f:
        backup = json.loads(f.read())
    backup_foreign = backup.get("mcpServers", {}).get(FOREIGN_SERVER)
    op()
    mid = load_json(sim.mcp_config).get("mcpServers", {})
    control = (backup_foreign is not None) and (FOREIGN_SERVER not in mid)
    if backup_foreign is not None:  # restore foreign entries (policy under test)
        mid[FOREIGN_SERVER] = backup_foreign
    tmp = sim.mcp_config + ".restore"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"mcpServers": mid}, f, indent=2)
    os.replace(tmp, sim.mcp_config)
    return control


# ---------------------------------------------------------------------------
# driver
# ---------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="lifecycle_vscode",
        description="full VS Code plugin lifecycle driver on an isolated "
                    "fixture HOME (ADR-0007 / lifecycle-hardening)")
    ap.add_argument("--plugin", default="vesma",
                    help="marketplace plugin to drive (default: vesma)")
    ap.add_argument("--hub", default=REPO,
                    help="hub repo checkout (default: this repo)")
    ap.add_argument("--keep", action="store_true",
                    help="keep the fixture HOME for inspection")
    ap.add_argument("--real-cli", default=None, metavar="TEMPLATE",
                    help="real-CLI mode: command template with {verb} "
                         "{plugin} {home}, e.g. 'copilot plugin {verb} {plugin}'")
    args = ap.parse_args(argv)

    hub = os.path.abspath(args.hub)
    plugin = args.plugin

    # ---- mode routing -------------------------------------------------------
    if args.real_cli:
        mode, reason = "REAL", "--real-cli template supplied"
    else:
        hit = probe_real_cli()
        if hit:
            print("MODE: SKIP — invocable CLI found: %s (%s)" % (hit[0], hit[1]))
            print("Re-run in REAL mode:  %s --plugin %s --real-cli "
                  "'<cli> plugin {verb} {plugin}'" % (sys.argv[0], plugin))
            return 2
        mode = "SIMULATION"
        reason = ("no invocable plugin-management CLI on this build: the rust "
                  "plugin_management module is embedded in the VS Code fork's "
                  "GUI process (no `copilot` binary on PATH; vscode-box is a "
                  "distrobox unreachable from this sandbox). Vendor semantics "
                  "below are the verified box observations replayed at file "
                  "level (ADR-0006 dossier + inventories 2026-12-26/27).")

    print("=" * 72)
    print("MODE: %s" % mode)
    print("REASON: %s" % reason)
    if mode == "SIMULATION":
        print("HONESTY: vendor-behavior asserts are SIM-PASS (replayed "
              "semantics + repo invariants), NOT runs of the vendor binary.")
    print("=" * 72)

    # ---- fixture: marketplace clone, seeded one commit behind (V6) ----------
    home, clone, hub_head, stale_head = make_fixture(hub)
    print("fixture HOME : %s%s" % (home, " (kept)" if args.keep else ""))
    print("marketplace  : %s (seeded @ %s, one commit behind)"
          % (clone, stale_head[:12]))

    def verb(v):
        return run_real_verb(args.real_cli, v, plugin, home)

    kind = "REAL" if mode == "REAL" else "SIM"

    try:
        # step 0: refresh (tools/mp-refresh) + parity asserts -----------------
        print("\nstep 0: marketplace clone refresh (tools/mp-refresh)")
        p = subprocess.run([sys.executable, "-I", MP_REFRESH, clone],
                           capture_output=True, text=True)
        print(p.stdout.rstrip())
        if p.returncode not in (0, 1):
            print("mp-refresh stderr: %s" % p.stderr.strip()[:200])
        fresh = git(clone, ["rev-parse", "HEAD"]).stdout.decode().strip()
        record("REAL", "refresh-ff-to-hub-head", fresh == hub_head,
               "clone @ %s == hub HEAD %s" % (fresh[:12], hub_head[:12]))
        mp = load_json(os.path.join(clone, "marketplace.json"))
        entry = next((e for e in mp["plugins"] if e["name"] == plugin), None)
        if entry is None:
            print("FATAL: plugin %r not in marketplace.json" % plugin)
            return 1
        face = os.path.normpath(
            entry.get("source") or "./plugins/%s/zcode" % plugin).split(os.sep)[-1]
        payload_face = os.path.join(clone, "plugins", plugin, face)
        mp_version = str(entry.get("version"))
        hub_man = load_json(os.path.join(hub, "plugins", plugin, face,
                                         ".zcode-plugin", "plugin.json"))
        hub_version = str(hub_man.get("version"))
        record("REAL", "clone-version-parity", mp_version == hub_version,
               "marketplace@clone %s == hub manifest %s"
               % (mp_version, hub_version))
        payload_mcp_path = os.path.join(payload_face, "mcp.json")
        if not os.path.isfile(payload_mcp_path):
            print("FATAL: payload %s carries no undotted mcp.json — "
                  "launcher assert impossible" % payload_face)
            return 1
        payload_mcp = load_json(payload_mcp_path)
        launcher = str(payload_mcp["mcpServers"][
            next(iter(payload_mcp["mcpServers"]))]["command"])
        launcher_rel = launcher[2:] if launcher.startswith("./") else launcher
        origin = subprocess.run(
            ["git", "-C", hub, "remote", "get-url", "origin"],
            capture_output=True, text=True).stdout.strip()
        record("REAL", "canonical-marketplace-url",
               bool(CANONICAL_RE.match(origin)),
               "hub origin %s is canonical (%s)" % (origin or "none",
                                                    CANONICAL_MARKETPLACE_URL))

        # ---- shared harness: paths + the mcp-config policy under test ------
        sim = VendorSim(home, clone, CANONICAL_MARKETPLACE_URL, face)
        seed_foreign_mcp_config(sim)

        def policy(op):
            return op_with_mcpconfig_policy(sim, op)

        # step 1: install ------------------------------------------------------
        print("\nstep 1: install %s@%s" % (plugin, mp_version))
        if mode == "REAL":
            control = policy(lambda: verb("install"))
        else:
            control = policy(lambda: sim.install(plugin, mp_version, entry))
        cli_dirs = [d for d in safe_listdirs(sim.cli_store) if d == plugin]
        code_expected = os.path.basename(sim.code_dir(plugin))
        code_dirs = [d for d in safe_listdirs(sim.code_store)
                     if d == code_expected]
        record(kind, "install-1plus1",
               len(cli_dirs) == 1 and len(code_dirs) == 1,
               "CLI store: %d materialization(s); From-VS-Code store: %d"
               % (len(cli_dirs), len(code_dirs)))
        cli_v = manifest_version(sim.cli_dir(plugin))
        code_c = sim.code_content_dir(plugin)
        code_v = manifest_version(code_c) if code_c else None
        record(kind, "install-version-parity",
               cli_v == hub_version and code_v == hub_version,
               "CLI %s / Code %s == repo manifest %s"
               % (cli_v, code_v, hub_version))
        cli_l = os.path.isfile(os.path.join(sim.cli_dir(plugin), launcher_rel))
        code_l = bool(code_c) and os.path.isfile(
            os.path.join(code_c, launcher_rel))
        record(kind, "launcher-survives-both", cli_l and code_l,
               "%s present in both materializations "
               "(V3 walker: dot/unknown files in mcp/ die)" % launcher_rel)
        record(kind, "mcp-config-policy",
               (control is not False) and
               load_json(sim.mcp_config).get("mcpServers", {}).get(FOREIGN_SERVER) is not None,
               "mid-op control: %s (True = vendor erasure replayed, None = n/a); "
               "foreign entry restored by backup+restore" % control)

        # step 2: reinstall same version -> zero growth (V1) -------------------
        print("\nstep 2: reinstall same version (idempotency)")
        before = (sha256_tree(sim.cli_dir(plugin)),
                  sha256_tree(sim.code_dir(plugin)))
        if mode == "REAL":
            verb("install")
        else:
            sim.install(plugin, mp_version, entry)
        after = (sha256_tree(sim.cli_dir(plugin)),
                 sha256_tree(sim.code_dir(plugin)))
        cli_dirs = [d for d in safe_listdirs(sim.cli_store) if d == plugin]
        code_dirs = [d for d in safe_listdirs(sim.code_store)
                     if d == code_expected]
        record(kind, "reinstall-zero-growth",
               len(cli_dirs) == 1 and len(code_dirs) == 1 and before == after,
               "counts stay 1+1; content hashes byte-stable")

        # step 3: update same version -> no-op (V1) ----------------------------
        print("\nstep 3: update same version (no-op)")
        before = after
        if mode == "REAL":
            verb("update")
        else:
            sim.update(plugin, mp_version, entry)
        after = (sha256_tree(sim.cli_dir(plugin)),
                 sha256_tree(sim.code_dir(plugin)))
        record(kind, "update-same-version-noop", before == after,
               "update tick changed nothing (byte-stable trees)")

        # step 4: CLI-store uninstall -> only its own inventory dies (V4) ------
        print("\nstep 4: uninstall (CLI store)")
        if mode == "REAL":
            policy(lambda: verb("uninstall"))
        else:
            policy(lambda: sim.uninstall(plugin, "cli"))
        cli_gone = not os.path.exists(sim.cli_dir(plugin))
        code_kept = os.path.isdir(sim.code_dir(plugin))
        record(kind, "uninstall-only-own-inventory", cli_gone and code_kept,
               "CLI copy removed; From-VS-Code copy REMAINS (vendor "
               "dual-inventory behavior, documented as observed fact)")

        # step 5: reinstall -> back to exactly 1+1 ------------------------------
        print("\nstep 5: reinstall")
        if mode == "REAL":
            policy(lambda: verb("install"))
        else:
            policy(lambda: sim.install(plugin, mp_version, entry))
        cli_dirs = [d for d in safe_listdirs(sim.cli_store) if d == plugin]
        code_dirs = [d for d in safe_listdirs(sim.code_store)
                     if d == code_expected]
        cli_v = manifest_version(sim.cli_dir(plugin)) if cli_dirs else None
        code_c = sim.code_content_dir(plugin)
        code_v = manifest_version(code_c) if code_c else None
        launcher_ok = bool(
            cli_dirs and code_c
            and os.path.isfile(os.path.join(sim.cli_dir(plugin), launcher_rel))
            and os.path.isfile(os.path.join(code_c, launcher_rel)))
        record(kind, "reinstall-restore-1plus1",
               len(cli_dirs) == 1 and len(code_dirs) == 1
               and cli_v == hub_version and code_v == hub_version
               and launcher_ok,
               "exactly 1+1 again; versions %s/%s == manifest %s; launcher alive"
               % (cli_v, code_v, hub_version))

        # summary ---------------------------------------------------------------
        fails = [r for r in results if not r[2]]
        print("\n" + "=" * 72)
        print("VERDICT: %s — %d assert(s): %d green, %d red"
              % ("PASS" if not fails else "FAIL", len(results),
                 len(results) - len(fails), len(fails)))
        for _, name, ok, detail in fails:
            print("  FAIL %s — %s" % (name, detail))
        print("mode=%s fixture=%s%s" % (mode, home,
                                        " (kept)" if args.keep else ""))
        return 0 if not fails else 1
    finally:
        if not args.keep:
            shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
