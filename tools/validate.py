#!/usr/bin/env python3
"""Hub marketplace validator.

Fails closed on the defect classes that broke real installs (2026-12-11):

  1. JSON manifests (marketplace.json, plugin.json, mcp.json) must parse.
  2. Every markdown frontmatter block under plugins/ and vscode/plugins/ must
     parse as strict YAML — an unquoted `key: value: with: colon` description
     makes VS Code silently drop the skill ("mapping values are not allowed").
  3. Version parity: marketplace.json entry == vscode wrapper plugin.json ==
     zcode pack .zcode-plugin/plugin.json.
  4. VS Code wrappers must not carry GCW-internal agent keys
     (model_tier / tool_profile / tier) — VS Code ignores them and the
     specialist loses its tool profile silently.
  5. Manifest and marketplace descriptions are harness-neutral: no "ZCode"
     binding (the hub serves multiple harnesses; a binding in the card text
     misleads users on every other harness).
  6. Sources declared in marketplace.json must exist on disk.

Usage: python3 tools/validate.py
Requires PyYAML for check 2.
"""
import json
import os
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

ROOT = Path(__file__).resolve().parent.parent
GCW_INTERNAL_KEYS = {"model_tier", "tool_profile", "tier"}
FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---", re.S)

errors: list[str] = []
warnings: list[str] = []


def err(msg: str) -> None:
    errors.append(msg)


def warn(msg: str) -> None:
    warnings.append(msg)


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        err(f"{path.relative_to(ROOT)}: JSON parse failed: {exc}")
        return None


def check_frontmatter(path: Path) -> None:
    text = path.read_text(encoding="utf-8", errors="replace")
    m = FRONTMATTER_RE.match(text)
    if not m:
        return  # no frontmatter — nothing to parse
    if yaml is None:
        warn("PyYAML unavailable — skipping strict frontmatter parse")
        return
    try:
        yaml.safe_load(m.group(1))
    except Exception as exc:
        err(f"{path.relative_to(ROOT)}: frontmatter YAML parse failed: {exc}")


def check_neutral(obj, label: str) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "description_i18n":
                check_neutral(v, label)
            elif isinstance(v, str) and k in ("description", "title"):
                if "ZCode" in v:
                    err(f"{label}: description binds a harness ('ZCode'): {v[:80]}...")
            else:
                check_neutral(v, label)
    elif isinstance(obj, list):
        for v in obj:
            check_neutral(v, label)


PLUGIN_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
MCP_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
ROOT_ALLOWED = {"$schema", "name", "version", "description", "author", "homepage", "repository", "license", "keywords", "extensions"}
KEBAB_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def check_root_manifest(path: Path) -> None:
    d = load_json(path)
    if not d:
        return
    if d.get("$schema") != PLUGIN_SCHEMA:
        err(f"{path.relative_to(ROOT)}: $schema must be the Agent Plugins 1.0 plugin schema (format auto-detection depends on it)")
    extra = set(d) - ROOT_ALLOWED
    if extra:
        err(f"{path.relative_to(ROOT)}: fields outside the 1.0 schema (additionalProperties=false): {sorted(extra)}")
    if d.get("name") and not KEBAB_RE.match(d["name"]):
        err(f"{path.relative_to(ROOT)}: name not kebab-case: {d['name']}")


def check_skill_names(pack: Path) -> None:
    skills = pack / "skills"
    if not skills.is_dir():
        return
    try:
        import yaml as _y
    except ImportError:
        return
    for d in sorted(skills.iterdir()):
        sf = d / "SKILL.md"
        if not d.is_dir() or not sf.exists():
            continue
        m = FRONTMATTER_RE.match(sf.read_text(encoding="utf-8", errors="replace"))
        if not m:
            continue
        try:
            fm = _y.safe_load(m.group(1)) or {}
        except Exception:
            continue
        name = fm.get("name")
        if name != d.name:
            err(f"{sf.relative_to(ROOT)}: SKILL.md name '{name}' != directory '{d.name}' (VS Code silently skips the skill)")
        elif not KEBAB_RE.match(str(name)):
            err(f"{sf.relative_to(ROOT)}: skill name not kebab-case: {name}")


def check_mcp_manifest(path: Path) -> None:
    if not path.exists():
        return  # mcp.json is optional
    d = load_json(path)
    if d and d.get("$schema") != MCP_SCHEMA:
        err(f"{path.relative_to(ROOT)}: $schema should be the Agent Plugins 1.0 mcp schema")
    for sname, srv in (d.get("mcpServers", {}) or {}).items() if d else []:
        cmd = srv.get("command", "")
        # VS Code loader: bare executable name or "./" plugin-relative path;
        # ${PLUGIN_ROOT} in `command` is NOT substituted ("not a bare executable
        # name or ./ plugin-relative path; leaving it unchanged" -> launch fails)
        if cmd.startswith("${") or cmd.startswith("/"):
            err(f"{path.relative_to(ROOT)}: server '{sname}' command '{cmd}' must be a bare executable name or a './' plugin-relative path")
        if (path.parent / "commands").is_dir():
            err(f"{path.parent.relative_to(ROOT)}: root commands/ exists — with the 1.0 $schema VS Code reads commands only from com.github.copilot/commands")


def check_agent_keys(path: Path, section: str) -> None:
    text = path.read_text(encoding="utf-8", errors="replace")
    m = FRONTMATTER_RE.match(text)
    if not m:
        return
    for line in m.group(1).splitlines():
        key = line.split(":", 1)[0].strip()
        if section == "vscode" and key in GCW_INTERNAL_KEYS:
            err(f"{path.relative_to(ROOT)}: GCW-internal key '{key}' in VS Code wrapper agent")


def pack_version(pack_dir: Path) -> str | None:
    for rel in (".zcode-plugin/plugin.json", "plugin.json"):
        p = pack_dir / rel
        if p.exists():
            d = load_json(p)
            if d:
                return d.get("version")
    return None


def main() -> int:
    if yaml is None:
        warn("PyYAML not installed — strict frontmatter checks are skipped")

    marketplace = load_json(ROOT / "marketplace.json")
    if marketplace is None:
        print("\n".join(errors))
        return 1
    if not marketplace.get("owner"):
        err("marketplace.json: 'owner' missing (VS Code root-probe requires it)")

    for entry in marketplace.get("plugins", []):
        name = entry.get("name")
        source = ROOT / entry.get("source", "").lstrip("./")
        if not source.is_dir():
            err(f"marketplace.json: {name}: source '{entry.get('source')}' does not exist")
            continue
        # marketplace description neutrality + declared version vs wrapper
        check_neutral({k: v for k, v in entry.items() if k != "plugins"}, f"marketplace.json[{name}]")
        # version parity: marketplace entry vs the pack at source (any manifest convention)
        pv = pack_version(source)
        if pv and pv != entry.get("version"):
            err(f"{name}: marketplace.json version {entry.get('version')} != source pack version {pv}")
        # vscode/ wrapper parity when the wrapper exists
        wrap = ROOT / "vscode" / "plugins" / name
        if wrap.is_dir():
            wv = pack_version(wrap)
            if wv and wv != entry.get("version"):
                err(f"{name}: vscode wrapper version {wv} != marketplace.json {entry.get('version')}")

    # walk both sections
    for section in ("plugins", "vscode/plugins"):
        base = ROOT / section
        if not base.is_dir():
            continue
        for pack in sorted(base.iterdir()):
            if not pack.is_dir():
                continue
            for md in pack.rglob("*.md"):
                check_frontmatter(md)
            for manifest in list(pack.glob("plugin.json")) + list(pack.glob(".zcode-plugin/plugin.json")):
                d = load_json(manifest)
                if d:
                    check_neutral(d, f"{section}/{pack.name}")
            if section == "plugins":
                check_root_manifest(pack / "plugin.json")
                na = pack / "com.github.copilot" / "agents"
                if na.is_dir():
                    bad_names = [f for f in os.listdir(na) if f.endswith(".md") and not f.endswith(".agent.md")]
                    if bad_names:
                        err(f"{pack.relative_to(ROOT)}: agents without the .agent.md suffix are not registered by VS Code: {bad_names[:4]}")
                check_skill_names(pack)
                check_mcp_manifest(pack / "mcp.json")
                wc = pack / "com.github.copilot" / "agents"
                wrap_a = ROOT / "vscode/plugins" / pack.name / "agents"
                if wrap_a.is_dir() and any(wrap_a.glob("*.md")) and not (wc.is_dir() and any(wc.glob("*.md"))):
                    err(f"{pack.relative_to(ROOT)}: wrapper declares agents but com.github.copilot/agents is missing/empty")
            for agent in list((pack / "agents").glob("*.md")) if (pack / "agents").is_dir() else []:
                check_agent_keys(agent, section)
            mcp = pack / "mcp.json"
            if mcp.exists():
                load_json(mcp)

    for w in warnings:
        print(f"WARN: {w}")
    if errors:
        print(f"\nFAIL: {len(errors)} error(s)")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("OK: marketplace manifest, manifests, frontmatter, parity, neutrality — all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
