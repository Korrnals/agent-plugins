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
