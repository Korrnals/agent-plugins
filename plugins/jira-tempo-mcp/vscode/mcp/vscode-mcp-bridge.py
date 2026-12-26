#!/usr/bin/env python3
"""vscode-mcp-bridge — materialize THIS plugin's MCP servers into the user-level
mcp-config. Self-contained post-install step; no hub clone needed.

Vendor inconsistency (VS Code build 25.12; agent-plugin-reference docs): the
plugin installer's entity-walker copies only known, undotted payload entities
and silently drops the dot-prefixed `.mcp.json` — while VS Code MCP discovery
reads ONLY the dot-prefixed `.mcp.json`. Net effect: a freshly installed
plugin exposes no MCP servers. Non-dot payload files survive installation, so
this script ships inside `<plugin>/mcp/`, self-locates the installed plugin
root, and bridges the canonical sibling `mcp.json` into
`~/.copilot/mcp-config.json` — the surface this build honors reliably.
One command after every plugin install/update:

    python3 ~/.copilot/installed-plugins/agent-plugins/<plugin>/mcp/vscode-mcp-bridge.py sync

Modes: sync (default) | status | remove.  Target: ~/.copilot/mcp-config.json
(override with --target).  Guarantees: idempotent (re-sync = no write); only
entries whose -c program carries `agent-plugins/<this-plugin>/` count as ours,
foreign entries are reported and never modified; `<target>.bak-<UTC>` backup
before the first mutation of a run; writes go through temp file + rename;
unreadable/invalid target JSON = loud error, exit 1, no write; no eval —
payload values pass through untouched and `${input:...}` / `${env:...}`
placeholders (and any secret-looking values) are never printed.

--self-test runs a fixture suite in temp dirs (never touches real files).
"""

import argparse
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

KEY = "mcpServers"
INSTALLED = "$HOME/.copilot/installed-plugins/agent-plugins/"


class BridgeError(Exception):
    """Fatal condition: loud, no write."""


def load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except json.JSONDecodeError as exc:
        # Position info only — never file content (it may hold tokens).
        raise BridgeError(f"invalid JSON in {path}: {exc.msg} (line {exc.lineno})") from exc
    except OSError as exc:
        raise BridgeError(f"cannot read {path}: {exc.strerror}") from exc


def payload_servers(root):
    path = Path(root) / "mcp.json"
    if not path.exists():
        raise BridgeError(f"payload config missing: {path}")
    data = load_json(path)
    if not isinstance(data, dict):
        raise BridgeError(f"{path}: top level must be a JSON object")
    servers = data.get(KEY, {})
    if not isinstance(servers, dict):
        raise BridgeError(f"{path}: '{KEY}' must be a JSON object")
    return servers


def load_target(path):
    if not path.exists():
        return {KEY: {}}  # cold start: first sync creates the file
    data = load_json(path)
    if not isinstance(data, dict):
        raise BridgeError(f"{path}: top level must be a JSON object")
    servers = data.setdefault(KEY, {})
    if not isinstance(servers, dict):
        raise BridgeError(f"{path}: '{KEY}' must be a JSON object")
    return data


def save_target(path, config):
    """Backup (when the target exists), then write via temp file + rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if path.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = Path(f"{path}.bak-{stamp}")
        n = 0
        while backup.exists():
            n += 1
            backup = Path(f"{path}.bak-{stamp}-{n}")
        shutil.copy2(path, backup)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(config, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return backup


def program_of(entry):
    args = entry.get("args") if isinstance(entry, dict) else None
    if isinstance(args, list):
        for i, tok in enumerate(args[:-1]):
            if tok == "-c" and isinstance(args[i + 1], str):
                return args[i + 1]
    return None


def is_ours(entry, plugin, rendered=None):
    """Ours = the -c program references this plugin's installed dir.

    The portable form closes the ${PLUGIN_ROOT:-...} fallback brace right
    after the plugin name (`agent-plugins/<p>}/mcp/...`), so both `/` and
    `}` count as boundaries.  Verbatim passthrough copies (plain commands
    like npx carry no program mark) are recognized by exact equality with
    what this payload renders for the same server name — conservative: a
    foreign entry that differs in any value never matches.
    """
    prog = program_of(entry)
    if prog:
        needle = "agent-plugins/" + plugin
        idx = prog.find(needle)
        while idx != -1:
            end = idx + len(needle)
            if end < len(prog) and prog[end] in "}/":
                return True
            idx = prog.find(needle, idx + 1)
    return rendered is not None and entry == rendered


def render(entry, plugin):
    """The bridged form for one payload entry.

    bash -c portable form (fallback path or the pure ${PLUGIN_ROOT} token)
    -> canonical exec line (launcher extracted from the payload's own
    program, original extra args folded after it); any other shape (plain
    command like npx) -> copied through verbatim.
    """
    prog = program_of(entry)
    launcher = None
    if prog:
        idx = prog.find("agent-plugins/" + plugin)
        if idx != -1:
            rest = prog[idx + len("agent-plugins/" + plugin):].lstrip("}")
            if rest.startswith("/"):
                launcher = rest.split('"', 1)[0].lstrip("/")
        if launcher is None:
            # pure reserved-token form (containment-validator conformant):
            # exec "${PLUGIN_ROOT}/mcp/run.sh" — no host path in the payload.
            idx = prog.find("${PLUGIN_ROOT}")
            if idx != -1 and prog[idx + len("${PLUGIN_ROOT}"):].startswith("/"):
                launcher = prog[idx + len("${PLUGIN_ROOT}"):].split('"', 1)[0].lstrip("/")
    if not launcher:
        return dict(entry)  # plain command form: verbatim passthrough
    folded = ""
    marker = launcher + '"'
    idx = prog.find(marker)
    if idx != -1:
        folded = prog[idx + len(marker):].strip()
    bridged = 'exec "${PLUGIN_ROOT:-' + INSTALLED + plugin + "}/" + launcher + '"'
    if folded:
        bridged += " " + folded
    return {"type": "stdio", "command": "bash", "args": ["-c", bridged], "tools": ["*"]}


def cmd_sync(root, target, out=print):
    plugin = Path(root).name
    payload = payload_servers(root)
    config = load_target(target)
    servers = config[KEY]
    bridged = unchanged = kept_foreign = 0
    changed = False
    for name in sorted(payload):
        entry = render(payload[name], plugin)
        existing = servers.get(name)
        if existing is None:
            servers[name] = entry
            changed = True
            bridged += 1
            out(f"bridged: {name}")
        elif is_ours(existing, plugin, entry):
            if existing == entry:
                unchanged += 1
                out(f"unchanged: {name}")
            else:
                servers[name] = entry
                changed = True
                bridged += 1
                out(f"bridged: {name} (updated in place)")
        else:
            kept_foreign += 1
            out(f"kept foreign: {name} (name collision with a non-plugin entry)")
    for name, entry in servers.items():
        if name in payload:
            continue
        if is_ours(entry, plugin):
            out(f"kept ours: {name} (stale; not in payload, run remove to clean)")
        else:
            kept_foreign += 1
            out(f"kept foreign: {name}")
    if changed:
        backup = save_target(target, config)
        if backup:
            out(f"backup: {backup}")
    out(f"summary: {bridged} bridged, {unchanged} unchanged, {kept_foreign} foreign kept -> {target}")
    return 0


def cmd_remove(root, target, out=print):
    plugin = Path(root).name
    payload = payload_servers(root)
    if not target.exists():
        out(f"nothing to remove: {target} does not exist")
        return 0
    config = load_target(target)
    servers = config[KEY]
    removed = kept_foreign = 0
    changed = False
    for name in sorted(list(servers)):
        rendered = render(payload[name], plugin) if name in payload else None
        if is_ours(servers[name], plugin, rendered):
            del servers[name]
            changed = True
            removed += 1
            out(f"removed: {name}")
        else:
            kept_foreign += 1
            out(f"kept foreign: {name}")
    if changed:
        backup = save_target(target, config)
        if backup:
            out(f"backup: {backup}")
    out(f"summary: {removed} removed, {kept_foreign} foreign kept -> {target}")
    return 0


def cmd_status(root, target, out=print):
    plugin = Path(root).name
    payload = payload_servers(root)
    servers = load_target(target)[KEY]
    for name in sorted(payload):
        existing = servers.get(name)
        if existing is None:
            out(f"not bridged: {name}")
        elif is_ours(existing, plugin, render(payload[name], plugin)):
            prog = program_of(existing)
            out(f"bridged: {name} -> {(prog or existing.get('command', '?')).strip()[:70]}")
        else:
            out(f"name taken by foreign entry: {name}")
    ours = sum(1 for e in servers.values() if is_ours(e, plugin))
    out(f"target: {target} — {len(servers)} servers, {ours} ours ({plugin})")
    return 0


def self_test():
    failures = []

    def check(name, cond):
        print(("PASS: " if cond else "FAIL: ") + name)
        if not cond:
            failures.append(name)

    def capture(fn, *args):
        buf = []
        fn(*args, out=buf.append)
        return buf

    tmp = Path(tempfile.mkdtemp(prefix="vscmb-selftest."))
    try:
        root = tmp / "installed" / "agent-plugins" / "fixt"
        (root / "mcp").mkdir(parents=True)
        (root / "mcp" / "run.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        payload = {KEY: {
            "fixt": {"type": "stdio", "command": "bash", "args": ["-c",
                'exec "${PLUGIN_ROOT:-$HOME/.copilot/installed-plugins/'
                'agent-plugins/fixt}/mcp/run.sh"']},
            "fixtpure": {"type": "stdio", "command": "bash", "args": ["-c",
                'exec "${PLUGIN_ROOT}/mcp/run.sh"']},
            "fixtnpx": {"type": "stdio", "command": "npx", "args": ["-y", "fixt-srv"],
                        "env": {"FIXT_MODE": "stdio"}},
        }}
        (root / "mcp.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        target = tmp / "home" / ".copilot" / "mcp-config.json"
        target.parent.mkdir(parents=True)
        placeholder = "${input:SECRET_PLACEHOLDER}"
        foreign = {KEY: {
            "playwright": {"command": "npx", "args": ["-y", "@playwright/mcp"]},
            "tokened": {"type": "stdio", "command": "npx",
                        "args": ["-y", "svc", "--token", placeholder]},
        }}
        target.write_text(json.dumps(foreign, indent=2) + "\n", encoding="utf-8")

        lines = capture(cmd_sync, root, target)
        cfg = json.loads(target.read_text(encoding="utf-8"))
        servers = cfg[KEY]
        check("sync bridges own servers",
              "fixt" in servers and "fixtnpx" in servers and "fixtpure" in servers)
        check("pure-token payload renders fallback form",
              servers.get("fixtpure", {}).get("args", ["", ""])[1]
              == 'exec "${PLUGIN_ROOT:-$HOME/.copilot/installed-plugins/'
                 'agent-plugins/fixt}/mcp/run.sh"')
        check("command renders with installed-dir name",
              servers.get("fixt", {}).get("args", ["", ""])[1]
              == 'exec "${PLUGIN_ROOT:-$HOME/.copilot/installed-plugins/'
                 'agent-plugins/fixt}/mcp/run.sh"')
        check("plain command copied verbatim", servers.get("fixtnpx") == payload[KEY]["fixtnpx"])
        check("foreign kept", "kept foreign: playwright" in lines and "kept foreign: tokened" in lines)
        check("placeholder passes through untouched", placeholder in json.dumps(servers.get("tokened")))
        check("placeholder never printed", not any(placeholder in ln for ln in lines))
        check("backup exists", len(list(target.parent.glob(target.name + ".bak-*"))) == 1)

        lines2 = capture(cmd_sync, root, target)
        cfg2 = json.loads(target.read_text(encoding="utf-8"))
        check("re-sync idempotent (all unchanged, no bridged)",
              sum(1 for ln in lines2 if ln.startswith("unchanged:")) == 3
              and not any(ln.startswith("bridged:") for ln in lines2))
        check("no dupes", len(cfg2[KEY]) == 5)
        check("no write when unchanged (no new backup)",
              len(list(target.parent.glob(target.name + ".bak-*"))) == 1)

        payload[KEY]["fixt"]["args"] = ["-c",
            'exec "${PLUGIN_ROOT:-$HOME/.copilot/installed-plugins/'
            'agent-plugins/fixt}/mcp/run.sh" "--pin 2"']
        (root / "mcp.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        lines3 = capture(cmd_sync, root, target)
        cfg3 = json.loads(target.read_text(encoding="utf-8"))
        check("payload change updates entry",
              cfg3[KEY]["fixt"]["args"][1].endswith('" "--pin 2"')
              and any(ln.startswith("bridged: fixt") for ln in lines3))
        check("update writes a new backup",
              len(list(target.parent.glob(target.name + ".bak-*"))) == 2)

        lines4 = capture(cmd_remove, root, target)
        cfg4 = json.loads(target.read_text(encoding="utf-8"))
        check("remove drops only ours",
              "fixt" not in cfg4[KEY] and "fixtnpx" not in cfg4[KEY]
              and "fixtpure" not in cfg4[KEY] and "playwright" in cfg4[KEY])
        check("remove keeps foreign", "kept foreign: playwright" in lines4)

        bad = tmp / "home" / "broken.json"
        bad.write_text("{ broken", encoding="utf-8")
        raised = False
        try:
            capture(cmd_sync, root, bad)
        except BridgeError:
            raised = True
        check("invalid target fails loud", raised)
        check("invalid target not written", bad.read_text(encoding="utf-8") == "{ broken")
        check("invalid target leaves no backup", not list(bad.parent.glob(bad.name + ".bak-*")))

        fresh = tmp / "home" / "fresh-config.json"
        capture(cmd_sync, root, fresh)
        cfg5 = json.loads(fresh.read_text(encoding="utf-8"))
        check("sync creates missing target", "fixt" in cfg5.get(KEY, {}))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if failures:
        print(f"SELF-TEST: {len(failures)} FAIL")
        return 1
    print("SELF-TEST: all PASS")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="vscode-mcp-bridge.py",
        description="Materialize this plugin's MCP servers into ~/.copilot/mcp-config.json"
                    " (the VS Code installer drops .mcp.json; discovery reads only .mcp.json).")
    ap.add_argument("mode", nargs="?", default="sync", choices=["sync", "status", "remove"])
    ap.add_argument("--target", default=None,
                    help="target config path (default ~/.copilot/mcp-config.json)")
    ap.add_argument("--self-test", dest="self_test", action="store_true",
                    help="run the fixture self-test suite in temp dirs and exit")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    root = Path(__file__).resolve().parents[1]
    target = Path(args.target).expanduser() if args.target else Path.home() / ".copilot" / "mcp-config.json"
    return {"sync": cmd_sync, "status": cmd_status, "remove": cmd_remove}[args.mode](root, target)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BridgeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
