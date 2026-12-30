#!/usr/bin/env python3
"""Hub marketplace validator (instance-layout edition).

Fails closed on the defect classes that broke real installs (2026-12-11,
2026-12-15) per spec v2 (drafts/hub-channel-isolation-spec-2026-12-14.md):

  1. JSON manifests (marketplace.json, plugin.json, mcp.json) must parse.
  2. Every markdown frontmatter block under plugins/ and vscode/plugins/ must
     parse as strict YAML.
  3. Version parity: marketplace.json entry == zcode instance manifest ==
     vscode instance manifest == vscode/ wrapper (when present).
  4. VS Code agents must not carry GCW-internal agent keys
     (model_tier / tool_profile / tier).
  5. Manifest and marketplace descriptions are harness-neutral.
  6. Sources declared in marketplace.json must exist on disk.
  7. Instance layout (per spec v2 as implemented): each plugins/<p>/ holds
     ONLY registered channel instances — the registry is {zcode, vscode,
     pi, hermes} (gate 15; the spec §2 canon/ catalog is DEFERRED, docs
     live per-instance); zcode/ must carry .zcode-plugin/plugin.json,
     vscode/ must carry a 1.0 plugin.json at its root, pi/ a package.json
     with the `pi` key, hermes/ a 1.0 plugin.json at its root.
  8. zcode grammar purity: every zcode/agents/*.md has a tools: line with
     zcode-native builtins and plugin-namespaced MCP tools only — no
     Copilot names (codebase/runCommands/...), no bare mcp__<server>__.
  9. vscode grammar purity: com.github.copilot/agents/*.agent.md only, no
     zcode MCP names; no commands/ in the vscode instance.
 10. Role parity: the agent name set must match between the zcode and vscode
     instances of the same plugin.
 11. PyYAML availability: locally the strict frontmatter/parity checks degrade
     to a warning; in a CI environment (env CI=true) the gate fails closed.
 12. Launch paths: mcpServers[*].command/args in every manifest flavor must
     resolve to a real file inside its instance root (tokens ${ZCODE_PLUGIN_ROOT}
     / ${PLUGIN_ROOT} per flavor; no tokens in instance mcp.json).
 13. Wrapper mirror parity: vscode/plugins/<p>/ must mirror the plugin's
     vscode instance — the agent name set (error on mismatch) and the
     mcp/** + skills/** sha256 trees (WARN-only: the deliberate pre-D2
     mirror registry; structural wrapper sync is a deferred owner decision).
 14. vscode tools grammar: every *.agent.md tools: line in
     the vscode instances and wrapper mirrors must fit the current VS Code
     grammar (built-in aliases execute/read/edit/search/agent/web/todo,
     '*', qualified browser|notebook|vscode/<tool>, <extensionId>/<tool>,
     MCP <server>/<tool> and <server>/*). Legacy-era .chatmode.md-era
     names, the 'todos' misspelling and a bare 'vscode' are the vintage
     defect classes — VS Code silently ignores unknown names, so this gate
     is the missing signal; main still carries vintage content until the
     GCW converter line resyncs, hence WARN (rc stays 0).
 15. Channel registry (isolation directive, owner 15.12): plugins/<p>/ may
     hold ONLY the known channels {zcode, vscode, pi, hermes} — any other
     directory is an error. Every channel keeps its own isolated directory
     tree: real file copies, byte-identical content allowed, shared paths
     never; the symlink ban (check_symlinks) already spans plugins/**.
 16. pi package gate: plugins/<p>/pi/package.json — name @korrnals/<p>
     (npm-publishable form, owner revision 15.12), keywords carry
     'pi-package', `files` covers exactly the instance contents, the `pi`
     key holds only documented resource keys (pi declares no MCP —
     mcp.json stays a reference artifact), and the pi.subagents.agents /
     pi-subagents.agents declaration agrees with the shipped agents/ tree
     (declared without a tree, or a tree without the declaration, both
     fail). pi agents grammar (for the wave that adds pi agents — none
     exist today): lowercase builtins read/grep/find/ls/bash/edit/write
     and mcp:<server>[/<tool>] only, anything else fails; frontmatter
     without name or description fails too (pi-subagents silently skips
     such files).
 17. hermes honesty gate: agents/ or commands/ inside a hermes instance is
     an error — the portable Agent Plugins adapter has no channel
     equivalent for either, so shipping them would silently never load.
     hermes+pi mcp.json secrets gate: credentials in portable MCP env are
     forbidden by the Hermes docs (CR-055-class) — secret-shaped keys with
     literal values and credential-shaped literals under any key fail
     closed; whole-value ${NAME} passthrough and pi's !command refs are
     the sanctioned forms.
 18. Cross-channel isolation of manifests: no instance manifest may carry
     ${ZCODE_PLUGIN_ROOT} outside the zcode channel or a path reference
     into a sibling channel's tree (../zcode/..., plugins/<x>/<channel>/).
 19. qwen channel (native qwen-extension, phase 2 2026-12-15): the instance
     must carry qwen-extension.json at its root; the manifest keeps the
     documented field set (name+version required, name == plugin name,
     unknown keys fail) and every declared skills/commands/agents/workflows
     directory must exist with content (dead-declaration honesty — qwen
     loads resource dirs from the manifest declarations). mcpServers
     entries follow the settings.json schema: launch paths resolve inside
     the instance root (${extensionPath} is the documented install-path
     token), env values are whole-value $NAME passthroughs, literal
     credentials fail. agents/*.md grammar: v0.29+ snake_case builtins and
     mcp__<server>[__<tool>] only — anything else fails (unknown-name
     runtime behavior is undocumented); agents without name or description
     fail too (skip semantics undocumented — strict by design).
 20. zcode composition integrity (ADR-0003 §1, gate 20; loader model per the
     official docs zcode.z.ai/en/docs/plugin + /docs/hooks, verified
     2026-12-23: the standard layout auto-loads, manifest keys add/redirect
     paths). House-style rule: the entity composition ships as one whole,
     explicit in .zcode-plugin/plugin.json — every skills/agents/commands
     directory (and every child of a partially declared one) must be intent-
     declared (undeclared payload is composition drift: shipped content the
     review never saw declared), and every declaration (string or array of
     paths) must resolve to loadable content (skills: SKILL.md subdirectories
     at the documented depth; agents/commands: markdown files; hooks:
     hooks.json payload) — the layout-gate's exists-only check sharpened with
     content evidence. hooks is auto-discovered at hooks/hooks.json (docs):
     undeclared hooks/ passes iff the standard payload parses; an explicit
     declaration covers the dir outright. Inline-object declarations (a
     documented third form) fail closed here — deferred board item.
     'instructions' has no documented zcode loader form: it stays outside the
     instance whitelist until the vendor answers VG-4 (ADR-0003 §4).

Usage: python3 tools/validate.py
Requires PyYAML for check 2.
"""
import hashlib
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


def read_text_normalized(path: Path) -> str:
    """Read markdown as text with CRLF normalized to LF, so frontmatter
    detection and line parsing do not depend on the authoring platform."""
    return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")

# Copilot-harness tool names that zcode cannot resolve (defect class 1,
# hotfix fa308d5; regressed in 0.52.0). Forbidden in zcode instances.
COPILOT_NAMES = {
    "codebase", "runCommands", "editFiles", "findFiles", "usages", "fetch",
    "problems", "openSimpleBrowser", "changes", "terminalLastCommand", "runTasks",
    "search", "execute", "todo",
}
# Bare MCP references (defect class 2, hotfix 249d8a9): zcode resolves only
# plugin-namespaced names. Forbidden prefix in zcode instances.
BARE_MCP_RE = re.compile(r"mcp__(?!plugin_)[A-Za-z0-9_-]+__")
ZCODE_BUILTIN_OK = {
    "Read", "Grep", "Glob", "TodoWrite", "WebFetch", "WebSearch",
    "Bash", "Edit", "Write", "ApplyPatch", "Agent",
}
# Current VS Code agent tools grammar (custom agent file reference,
# code.visualstudio.com, verified 2026-12): built-in aliases + '*' +
# qualified references (browser/<tool>, notebook/<tool>, vscode/<tool>,
# <extensionId>/<tool>) + MCP tools (<server>/<tool>, <server>/*). Unknown
# names are silently ignored by VS Code — vintage content degrades without
# any signal, which is exactly what defect class 14 restores.
VSCODE_BUILTIN_OK = {"execute", "read", "edit", "search", "agent", "web", "todo"}
# The .chatmode.md-era name set the vintage gcw vscode agents carried until
# the converter resync (GCW d26f1b30 + d03fbe74, release v0.56.0); packs whose
# converter is fixed (HARD_GRAMMAR_PACKS) fail the build on any of these, the
# rest stay WARN until their own converter line is fixed (jtm — card 7dfbbe63).
VSCODE_LEGACY_NAMES = {
    "codebase", "findFiles", "editFiles", "runCommands", "runTasks",
    "openSimpleBrowser", "changes", "terminalLastCommand", "problems",
    "usages", "fetch",
}

# Packs whose vscode payload is produced by a CONVERTER FIXED to the current
# grammar (GCW: installer/vscode_plugin_build.py d26f1b30+d03fbe74, v0.56.0;
# jira-tempo-mcp: copilot-integration source of truth + make sync-integration
# regeneration, release 0.10.2 / 09fbd64, card 7dfbbe63): a grammar finding
# there is a regression, not a backlog item — it fails the build. Packs still
# on a vintage converter stay WARN (their converter card names the fix line;
# flip them here when it lands).
HARD_GRAMMAR_PACKS = {"gcw", "jira-tempo-mcp"}

errors: list[str] = []
warnings: list[str] = []


def err(msg: str) -> None:
    errors.append(msg)


def warn(msg: str) -> None:
    warnings.append(msg)


def cap(items, n: int) -> str:
    """Report-list formatter: the first n items, then '… +N more' so a
    truncated list never hides how much was cut. An empty list renders as
    '[]' so composed messages never show a bare empty slot."""
    if not items:
        return "[]"
    shown = ", ".join(str(x) for x in items[:n])
    extra = len(items) - n
    return f"{shown} … +{extra} more" if extra > 0 else shown


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        err(f"{path.relative_to(ROOT)}: JSON parse failed: {exc}")
        return None


def check_frontmatter(path: Path) -> None:
    text = read_text_normalized(path)
    m = FRONTMATTER_RE.match(text)
    if not m:
        # an unclosed '---' is only a defect where frontmatter is mandatory
        # (agents/*.md, SKILL.md); anywhere else it is a thematic break — skip
        if text.startswith("---\n") and (path.name == "SKILL.md" or path.parent.name == "agents"):
            err(f"{path.relative_to(ROOT)}: frontmatter opened but never closed")
        return  # no frontmatter — nothing to parse
    if yaml is None:
        return  # degraded mode — the global notice in main() already covers it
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
                if "zcode" in v.lower():
                    err(f"{label}: description binds a harness ('zcode'): {v[:80]}...")
            else:
                check_neutral(v, label)
    elif isinstance(obj, list):
        for v in obj:
            check_neutral(v, label)


PLUGIN_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
MCP_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
ROOT_ALLOWED = {"$schema", "name", "version", "description", "author", "homepage", "repository", "license", "keywords", "extensions"}
# always via .fullmatch(): '$' also matches before a trailing newline, so the
# anchored 'gcw\n' would slip past a search/match-with-^...$ form
KEBAB_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


def entry_name_valid(name) -> bool:
    """A marketplace entry name participates in parity checks only as a
    kebab-case string. A malformed name is reported by the entry gate alone
    and excluded from every downstream name/version comparison, so its
    fallout never piles a misleading second error onto the same root cause."""
    return isinstance(name, str) and KEBAB_RE.fullmatch(name) is not None


def check_root_manifest(path: Path) -> None:
    d = load_json(path)
    if not d:
        return
    if d.get("$schema") != PLUGIN_SCHEMA:
        err(f"{path.relative_to(ROOT)}: $schema must be the Agent Plugins 1.0 plugin schema (format auto-detection depends on it)")
    extra = set(d) - ROOT_ALLOWED
    if extra:
        err(f"{path.relative_to(ROOT)}: fields outside the 1.0 schema (additionalProperties=false): {sorted(extra)}")
    name = d.get("name")
    if name and not entry_name_valid(name):
        # entry_name_valid's isinstance gate keeps truthy non-string names
        # (42, {...}) on the clean-error path — fullmatch on them is a
        # validator crash, not a diagnosis
        err(f"{path.relative_to(ROOT)}: entry name must be kebab-case (got {name!r})")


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
        m = FRONTMATTER_RE.match(read_text_normalized(sf))
        if not m:
            continue
        try:
            fm = _y.safe_load(m.group(1)) or {}
        except Exception:
            continue
        name = fm.get("name")
        if name != d.name:
            err(f"{sf.relative_to(ROOT)}: SKILL.md name {name!r} != directory '{d.name}' (VS Code silently skips the skill)")
        elif not KEBAB_RE.fullmatch(str(name)):
            err(f"{sf.relative_to(ROOT)}: skill name not kebab-case: {name!r}")


# Launch-path tokens per manifest flavor (spec v2; cascade wave 2 gate B):
# a zcode instance manifest may anchor paths at the zcode instance root, the
# vscode instance manifest and the vscode/plugins/* wrapper manifests at
# their own instance root. Instance mcp.json files allow no tokens at all.
TOKEN_ZCODE_INSTANCE = "${ZCODE_PLUGIN_ROOT}"
TOKEN_PLUGIN_ROOT = "${PLUGIN_ROOT}"
# env is a config-interpolation channel only (spec v2): a value passes when
# the WHOLE value is one ${user_config.*} placeholder — anything else
# (launch-root tokens, embedded or partial interpolations, literals with
# path semantics) is rejected by the allowlist in check_launch_paths.
ENV_USER_CONFIG_RE = re.compile(r"\$\{user_config\.[A-Za-z0-9_]+\}")


def check_launch_value(rel: str, sname: str, what: str, val: str, root: Path, token: str | None) -> None:
    """One command/args launch value. Bare executable names (bash, node, ...)
    resolve on PATH and pass; EVERY path-like value — anything containing '/'
    or starting with '.', with or without a './' / '<TOKEN>' prefix — must
    resolve to an existing regular file inside ``root``: no '..', no
    symlinks (checked on the raw path BEFORE resolve, since resolve() erases
    them), no absolute paths, no foreign ${...} tokens."""
    if not val:
        return  # absence of a value is not a path defect (empty args stay legal)
    if val.startswith("~/"):
        err(f"{rel}: server '{sname}' {what} '{val}': '~/' home-relative launch path is forbidden")
        return
    if "${" in val:
        if token is None:
            err(f"{rel}: server '{sname}' {what} '{val}': ${{...}} tokens are not allowed in this manifest")
            return
        # the known token alone is acceptable — any other ${...} left in the
        # value after it stays unexpanded at runtime and is not a path defect
        # to be misreported as "not an existing file"
        if token not in val or "${" in val.replace(token, ""):
            err(f"{rel}: server '{sname}' {what} '{val}': unknown ${{...}} token — allowed: {token}")
            return
        raw = Path(val.replace(token, str(root)))
    elif val.startswith("/"):
        err(f"{rel}: server '{sname}' {what} '{val}': absolute launch path is forbidden")
        return
    elif "/" in val or val.startswith("."):
        raw = root / val  # path-like relative to the instance root, prefix or not
    else:
        return  # bare name — PATH resolution, not a packaging path
    if ".." in raw.parts:
        err(f"{rel}: server '{sname}' {what} '{val}': path must not contain '..'")
        return
    if raw.is_symlink():
        err(f"{rel}: server '{sname}' {what} '{val}': resolves through a symlink (raw path before resolve)")
        return
    try:
        resolved = raw.resolve()
        resolved.relative_to(root.resolve())
    except (OSError, ValueError):
        err(f"{rel}: server '{sname}' {what} '{val}': escapes the root '{root}'")
        return
    if not resolved.is_file():
        err(f"{rel}: server '{sname}' {what} '{val}': is not an existing file inside the root")


# Shell-program launch form (MCP command portability doctrine): a server may
# declare command="bash" with args=["-c", <program>] so a naive host that does
# not resolve relative command paths from the plugin root still launches the
# plugin's own launcher at runtime. The -c program is a shell program, NOT a
# packaging path: its launcher path is variable-rooted by doctrine
# (${PLUGIN_ROOT:-fallback} / $HOME/...), so the static file-existence check
# does not apply; what is policed statically: no '..' traversal, and every
# ${...} token must be PLUGIN_ROOT-rooted (bare token, bash :-default, or the
# D9 :?tripwire whose message names the missing host injection).
# The runtime gate for this form is the naive-host spawn probe.
SHELL_PROGRAM_TOKEN_RE = re.compile(r"\$\{((?:ZCODE_)?PLUGIN_ROOT(?::[-?][^}]*)?)\}")


def check_bash_c_program(rel: str, sname: str, cmd: str, args: list, token: str | None) -> bool:
    """True (and validated) when this server is the bash -c shell-program form:
    command == "bash", args == ["-c", <program string>]. Any other shape
    returns False and the ordinary per-arg launch-path gate applies."""
    if cmd.strip() != "bash" or len(args) != 2 or args[0] != "-c" or not isinstance(args[1], str):
        return False
    program = args[1]
    if ".." in program:
        err(f"{rel}: server '{sname}': '..' traversal in bash -c program is forbidden")
    for tok in re.findall(r"\$\{[^}]*\}", program):
        if SHELL_PROGRAM_TOKEN_RE.fullmatch(tok) is None:
            err(f"{rel}: server '{sname}': foreign ${{...}} token '{tok}' in bash -c program — "
                f"allowed: ${{[ZCODE_]PLUGIN_ROOT}} / ${{...:-default}} / ${{...:?tripwire message}}")
    return True


def check_launch_paths(manifest: Path, root: Path, token: str | None) -> None:
    """Launch-path gate over mcpServers[*].command and args[] of one manifest."""
    if not manifest.exists():
        return  # missing manifests are reported by the layout checks
    d = load_json(manifest)
    if not d:
        return
    rel = str(manifest.relative_to(ROOT))
    servers = d.get("mcpServers")
    if servers is None:
        return
    if not isinstance(servers, dict):
        err(f"{rel}: mcpServers must be an object")
        return
    for sname, srv in servers.items():
        if not isinstance(srv, dict):
            err(f"{rel}: server '{sname}' must be an object")
            continue
        cmd = srv.get("command")
        if cmd is not None and not isinstance(cmd, str):
            err(f"{rel}: server '{sname}': command must be a string (got {type(cmd).__name__})")
            cmd = None
        if isinstance(cmd, str):
            if not cmd.strip():
                err(f"{rel}: server '{sname}': command is empty or whitespace-only — the server cannot launch")
            else:
                check_launch_value(rel, sname, "command", cmd, root, token)
        args = srv.get("args")
        if args is not None and not isinstance(args, list):
            err(f"{rel}: server '{sname}': args must be an array")
        elif args is not None and isinstance(cmd, str) and check_bash_c_program(rel, sname, cmd, args, token):
            pass  # bash -c shell-program form — validated above, not as packaging paths
        elif args is not None:
            for i, arg in enumerate(args):
                if isinstance(arg, str):
                    check_launch_value(rel, sname, f"args[{i}]", arg, root, token)
                else:
                    err(f"{rel}: server '{sname}': args[{i}] must be a string (got {type(arg).__name__})")
        env = srv.get("env")
        if env is None:
            continue
        if not isinstance(env, dict):
            err(f"{rel}: server '{sname}': env must be an object")
            continue
        for key, val in env.items():
            if not isinstance(val, str):
                err(f"{rel}: server '{sname}': env['{key}'] must be a string (got {type(val).__name__})")
            elif val.startswith("/"):
                err(f"{rel}: server '{sname}': env['{key}'] must not start with '/' — absolute values reach the child process env (LD_PRELOAD/PATH channel)")
            elif val.startswith("~/"):
                err(f"{rel}: server '{sname}': env['{key}'] must not start with '~/' — home-relative values reach the child process env")
            elif ".." in val:
                err(f"{rel}: server '{sname}': env['{key}'] must not contain '..' — traversal in env values is forbidden")
            elif ENV_USER_CONFIG_RE.fullmatch(val) is None:
                err(f"{rel}: server '{sname}': env['{key}'] '{val}': only full ${{user_config.*}} placeholders belong in env (the whole value must be one placeholder)")


def check_mcp_manifest(path: Path, forbid_commands_dir: bool, token: str | None) -> None:
    if not path.exists():
        return  # mcp.json is optional
    d = load_json(path)
    if d and d.get("$schema") != MCP_SCHEMA:
        err(f"{path.relative_to(ROOT)}: $schema should be the Agent Plugins 1.0 mcp schema")
    if d:
        check_launch_paths(path, path.parent, token)
    if forbid_commands_dir and (path.parent / "commands").is_dir():
        err(f"{path.parent.relative_to(ROOT)}: commands/ exists in the vscode instance — VS Code reads commands only from com.github.copilot/commands")


def check_agent_keys(path: Path, section: str) -> None:
    """GCW-internal keys must not leak into VS Code agents. The old line scan
    split on ':' and missed flow-style frontmatter ({"model_tier": ...} on a
    single line); parse the block as YAML and inspect the mapping keys. A
    frontmatter block that parses but is not a mapping is itself an error.
    YAML parse failures are reported by check_frontmatter, which always runs
    first; here we stay silent on them to avoid double-reporting."""
    if yaml is None:
        return  # degraded mode — the DEGRADED banner covers the skipped scope
    text = read_text_normalized(path)
    m = FRONTMATTER_RE.match(text)
    if not m:
        return
    try:
        fm = yaml.safe_load(m.group(1))
    except Exception:
        return  # already reported by check_frontmatter
    if not isinstance(fm, dict):
        err(f"{path.relative_to(ROOT)}: agent frontmatter is not a key mapping (got {type(fm).__name__})")
        return
    if section == "vscode":
        for key in fm:
            if key in GCW_INTERNAL_KEYS:
                err(f"{path.relative_to(ROOT)}: GCW-internal key '{key}' in VS Code agent")


def agent_names(agents_dir: Path) -> set:
    """Agent names from frontmatter; falls back to the file stem when the
    frontmatter carries no name or PyYAML is unavailable. VS Code's
    ``<name>.agent.md`` double suffix is stripped so the stem fallback
    compares equal across channels."""
    names = set()
    if not agents_dir.is_dir():
        return names
    for md in agents_dir.glob("*.md"):
        m = FRONTMATTER_RE.match(read_text_normalized(md))
        if m and yaml is not None:
            try:
                fm = yaml.safe_load(m.group(1)) or {}
                nm = fm.get("name")
                if nm:
                    names.add(str(nm))
                    continue
            except Exception:
                pass
        stem = md.stem
        if stem.endswith(".agent"):
            stem = stem[: -len(".agent")]
        names.add(stem)
    return names


def extract_tools(fm: str, key: str = "tools") -> list[str] | None:
    """Extract a frontmatter list (default key ``tools:``; qwen agents also
    carry ``disallowedTools:`` with the same grammar). Handles flow style on
    a single line, flow style spanning several lines, and YAML block
    sequences. Returns None when the key is not present."""
    lines = fm.splitlines()
    for i, ln in enumerate(lines):
        if not re.match(rf"^{re.escape(key)}:", ln):
            continue
        val = ln[len(key) + 1:].strip()
        if val.startswith("["):  # flow style, possibly across lines
            buf, j = val, i
            while "]" not in buf and j + 1 < len(lines):
                j += 1
                buf += " " + lines[j].strip()
            body = buf[1:buf.index("]")] if "]" in buf else buf[1:]
            return [t.strip(" '\"") for t in body.split(",") if t.strip(" '\"")]
        if not val:  # block sequence (or an empty value)
            items = []
            for cont in lines[i + 1:]:
                if not cont.strip() or cont.lstrip().startswith("#"):
                    continue  # blank / comment lines never end the block
                item = re.match(r"^\s*-\s*(.+?)\s*$", cont)
                if not item:
                    break  # the block ends at the first non-item line (a new key, EOF)
                items.append(item.group(1).strip(" '\""))
            return items
        return [t.strip(" '\"") for t in val.split(",") if t.strip(" '\"")]
    return None


def check_tools_whitelist(rel: str, tools: list[str], where: str) -> None:
    """zcode grammar purity for one tools: list — zcode-native builtins and
    plugin-namespaced MCP tools only ('*' included in the unknown branch:
    spec v2 forbids wildcards, a wildcard tools line resolves nothing)."""
    for t in tools:
        base = t.strip(" '\"")
        if base.lower() in COPILOT_NAMES:
            err(f"{rel}: copilot tool name '{base}' in {where} (defect class 1)")
        elif base.startswith("mcp__"):
            if BARE_MCP_RE.match(base):
                err(f"{rel}: bare MCP name '{base}' (defect class 2) — must be mcp__plugin_<server>__<tool>")
        elif base not in ZCODE_BUILTIN_OK:
            err(f"{rel}: unknown builtin '{base}' in {where} — silently dropped by zcode")


def check_zcode_purity(zdir: Path) -> None:
    agents = zdir / "agents"
    if not agents.is_dir():
        return
    for md in sorted(agents.glob("*.md")):
        rel = str(md.relative_to(ROOT))
        text = read_text_normalized(md)
        m = FRONTMATTER_RE.match(text)
        if not m:
            err(f"{rel}: no frontmatter")
            continue
        tools = extract_tools(m.group(1))
        if tools is None:
            err(f"{rel}: no tools: line — zcode resolves nothing without it (defect class 1)")
            continue
        if not tools:
            err(f"{rel}: empty tools: list — zcode resolves nothing without it (defect class 1)")
            continue
        check_tools_whitelist(rel, tools, "zcode instance")


def check_zcode_commands(zdir: Path) -> None:
    """commands/*.md in the zcode instance: when a tools: line is present it
    must pass the same grammar whitelist as agents — Copilot-grammar names
    there currently pass the gate. A command without tools: is legitimate
    (commands are not tool-restricted), so absence is not an error."""
    cdir = zdir / "commands"
    if not cdir.is_dir():
        return
    for md in sorted(cdir.glob("*.md")):
        rel = str(md.relative_to(ROOT))
        m = FRONTMATTER_RE.match(read_text_normalized(md))
        if not m:
            continue  # no frontmatter — nothing to check (unclosed fences: check_frontmatter)
        tools = extract_tools(m.group(1))
        if tools is None:
            continue
        if not tools:
            err(f"{rel}: empty tools: list in zcode commands — drop the key entirely")
            continue
        check_tools_whitelist(rel, tools, "zcode commands")


# zcode component model per the official docs (zcode.z.ai/en/docs/plugin and
# /docs/hooks, verified 2026-12-23): the STANDARD layout (commands/, skills/,
# agents/, hooks/hooks.json) is the discovery form — a minimal manifest needs
# only 'name'; the commands/skills/agents/hooks/mcpServers keys accept a
# directory path string, an array of paths, or an inline object and are used
# to ADD custom paths (e.g. ["skills", "extra-skills"]) or redirect them.
# Skills load at the documented depth (skills/<name>/SKILL.md), so the content
# evidence below is the documented shape, not a heuristic. Gate 20's
# present->declared side is therefore HUB HOUSE STYLE (ADR-0003 §1: the shipped
# composition must be explicit in the manifest — every payload dir intent-
# declared), not a loader-quirk claim. 'mcpServers' is launch-path-gated
# (gate 12); 'instructions' has no documented zcode form and stays outside the
# instance whitelist (VG-4, ADR-0003 §4).
ZCODE_ENTITY_KEYS = ("skills", "agents", "commands", "hooks")


def _zcode_paths_of(val) -> tuple[list[str], bool]:
    """Normalize a zcode component declaration value (string | array of
    strings) to relative path strings. Returns (paths, had_defect) — the
    defect is reported by the caller with the raw value in evidence. Inline
    objects (a documented third form) are DEFERRED: board item, until an
    instance uses them (fail-closed here, declared paths are all we route)."""
    items = val if isinstance(val, list) else [val]
    out = []
    for it in items:
        if not isinstance(it, str) or not it.strip():
            return out, True
        raw = it.strip().removeprefix("./").rstrip("/")
        norm = str(Path(raw)) if raw else ""
        if not norm or norm == "." or ".." in Path(norm).parts or Path(raw).is_absolute() \
                or it.strip().startswith("/"):
            return out, True
        out.append(norm)
    return out, False


def _zcode_hooks_payload(path: Path) -> bool:
    """hooks.json evidence: a JSON object/array under the 'hooks' key."""
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(data, dict) and isinstance(data.get("hooks"), (dict, list))


def _zcode_entity_populated(key: str, rpath: Path) -> bool:
    """Loadable-content evidence for a declared zcode entity path: skills are
    subdirectories carrying SKILL.md at the documented depth; commands/agents
    as markdown files; hooks as a hooks.json (file target, or hooks/hooks.json
    under a directory target)."""
    if key == "skills":
        if not rpath.is_dir():
            return False
        return any(p.is_dir() and (p / "SKILL.md").is_file() for p in rpath.iterdir())
    if key in ("commands", "agents"):
        return rpath.is_dir() and any(rpath.glob("**/*.md"))
    if key == "hooks":
        cand = rpath if rpath.suffix == ".json" else rpath / "hooks.json"
        return _zcode_hooks_payload(cand)
    return False


def check_zcode_composition(zdir: Path) -> None:
    """Gate 20 (ADR-0003 §1): the zcode instance ships its entity composition
    as one whole, explicit in the manifest.
    declared->populated: every declared path resolves to loadable content
    (the layout gate's exists-only check sharpened with content evidence).
    present->declared (house style, see the loader-model note above): a
    standard entity directory — or any of its children — that the manifest
    does not intent-declare is composition drift: the instance ships payload
    the hub review never saw declared (the 23.12 shadowing defect family,
    bug-pattern 6df91ce3, caught at build time). hooks is special-cased to
    the documented auto-discovery (hooks/hooks.json loads from the standard
    location without a declaration); there the rule degrades to content
    evidence instead of a declaration demand. 'instructions' cannot land at
    all — outside the instance whitelist (VG-4)."""
    mpath = zdir / ".zcode-plugin" / "plugin.json"
    if not mpath.is_file():
        return  # missing manifest is reported once, by check_instance_layout
    d = load_json(mpath)
    if d is None:
        return  # unparseable manifest is reported by the JSON gate
    rel = str(mpath.relative_to(ROOT))
    declared: dict[str, list[str]] = {}
    for key in ZCODE_ENTITY_KEYS:
        if key not in d:
            continue
        val = d[key]
        paths, bad = _zcode_paths_of(val)
        if bad:
            err(f"{rel}: '{key}: {val!r}' must be a relative path inside the "
                f"instance or an array of them (no '..' segments, no absolute form, no '.')")
            continue
        declared[key] = paths
        for norm in paths:
            rpath = zdir / norm
            if not rpath.exists():
                err(f"{rel}: '{key}: {norm}' declared but the path does not exist — dead declaration (ADR-0003 gate 20)")
                continue
            if not _zcode_entity_populated(key, rpath):
                err(f"{rel}: '{key}: {norm}' declared but the path carries no loadable content — dead declaration (ADR-0003 gate 20)")
    # present->declared, per-key: the first segment of a declaration for THIS
    # key covers the standard directory; children of a partially declared
    # directory must be covered individually (nested declaration ./agents/sub
    # does not license agents/other).
    firsts: dict[str, set] = {}
    full: dict[str, bool] = {}
    for key, paths in declared.items():
        for norm in paths:
            segs = norm.split("/")
            if segs[0] != key:
                continue
            if len(segs) == 1:
                full[key] = True
            else:
                firsts.setdefault(key, set()).add(segs[1])
    inst_rel = str(zdir.relative_to(ROOT))
    for key in ZCODE_ENTITY_KEYS:
        ed = zdir / key
        if not ed.is_dir():
            continue
        if key == "hooks":
            # an explicit hooks declaration covers the directory: scripts may
            # live under hooks/ beside a payload file at another path
            if declared.get("hooks"):
                continue
            if not _zcode_hooks_payload(ed / "hooks.json"):
                err(f"{inst_rel}: 'hooks/' present but hooks/hooks.json is missing or "
                    f"carries no 'hooks' payload — the standard location is what auto-loads "
                    f"(docs 2026-12-23); the directory ships nothing (ADR-0003 gate 20)")
            continue
        if full.get(key):
            continue
        covered = firsts.get(key, set())
        try:
            children = sorted(p.name for p in ed.iterdir() if p.is_dir())
        except OSError:
            continue
        if not covered:
            err(f"{inst_rel}: '{key}/' directory present but not declared in the instance manifest — "
                f"undeclared composition (house style: shipped payload must be intent-declared, ADR-0003 §1, gate 20)")
            continue
        uncovered = [c for c in children if c not in covered]
        if uncovered:
            err(f"{inst_rel}: '{key}/' children not covered by any '{key}' declaration: "
                f"{uncovered} (declared: {sorted(covered)}) — composition drift (ADR-0003 gate 20)")


# --- MCP command portability gate (never-again guard, ADR-0004) ---
# A naive host spawns mcp.json 'command' as a bare PATH/cwd token and does NOT
# resolve relative paths from the plugin root (VS Code Copilot log evidence:
# {"program":"run.sh","error":"entity not found"}). The portable doctrine is
# command="bash" + args=["-c", <self-locating program>]; PATH-looked-up bare
# names (npx, bash, node) and the zcode channel's ${ZCODE_PLUGIN_ROOT} token
# stay legal. This gate bans bare relative/absolute launch paths on every
# harness surface so the VS Code regression class cannot return silently.
PORTABLE_SURFACES = (
    ("vscode/mcp.json", "mcpServers"),
    ("zcode/mcp.json", "mcpServers"),
    ("pi/mcp.json", "mcpServers"),
    ("hermes/mcp.json", "mcpServers"),
    ("qwen/qwen-extension.json", "mcpServers"),
    ("zcode/.zcode-plugin/plugin.json", "mcpServers"),
)


def check_launcher_exec_bits(pack: Path) -> None:
    # Native mcp-config execs the mcp launchers directly ("exec .../x.sh");
    # a launcher that lost mode 100755 turns into exit 126 on every user
    # machine after marketplace auto-update (PR #85 regression, 2026-12-30).
    dirs = [pack]
    wrap = ROOT / "vscode" / "plugins" / pack.name
    if wrap.is_dir():
        dirs.append(wrap)
    for d in dirs:
        for sh in d.rglob("*.sh"):
            if sh.parent.name == "mcp" and not (sh.stat().st_mode & 0o111):
                err(f"launcher-exec-bit: {sh.relative_to(ROOT)} missing exec mode")


def check_launcher_os_aware(pack: Path) -> None:
    # Cross-platform wave (owner directive 2026-12-30): every bash-spawned MCP
    # launcher must route through the tools/mcp_chain.py resolver ("osvr()") so
    # a Windows C:\ plugin root reaches WSL and an unsupported host fails with
    # an OSV-* message instead of a silent spawn death. Direct script-path
    # argv (the shape that broke vesma/bathys on Windows) is banned outright.
    for rel, key in PORTABLE_SURFACES:
        manifest = pack / rel
        if not manifest.is_file():
            continue
        d = load_json(manifest)
        servers = (d or {}).get(key)
        if not isinstance(servers, dict):
            continue
        base = f"plugins/{pack.name}/{rel}"
        for sname, srv in servers.items():
            if not isinstance(srv, dict):
                continue
            if srv.get("command") not in ("bash", "sh"):
                continue
            args = srv.get("args") or []
            chain = args[1] if len(args) >= 2 and args[0] == "-c" else None
            if chain is None:
                err(f"launcher-os-aware: {base} {sname} spawns {srv.get('command')} without a -c chain")
            elif "osvr() {" not in chain:
                err(f"launcher-os-aware: {base} {sname} chain bypasses the mcp_chain osvr resolver")


def check_scripts_eol(root: Path) -> None:
    # LF contract (.gitattributes 2026-12-30): a CRLF .sh is unparseable by
    # bash on any clone configured with autocrlf; committed CR = repo bug.
    for sh in sorted(root.rglob("*.sh")):
        if ".git" in sh.parts:
            continue
        if b"\r" in sh.read_bytes():
            err(f"scripts-eol: {sh.relative_to(root)} contains CRLF line endings")


def check_mcp_command_portability(pack: Path) -> None:
    for rel, key in PORTABLE_SURFACES:
        manifest = pack / rel
        if not manifest.is_file():
            continue
        d = load_json(manifest)
        servers = (d or {}).get(key)
        if not isinstance(servers, dict):
            continue
        base = f"plugins/{pack.name}/{rel}"
        for sname, srv in servers.items():
            if not isinstance(srv, dict):
                continue
            cmd = srv.get("command")
            if isinstance(cmd, str) and (cmd.startswith("./") or cmd.startswith("../") or cmd.startswith("/")):
                err(f"mcp-command-portability: {base} {sname} command {cmd}")
            args = srv.get("args")
            if not isinstance(args, list):
                continue
            for a in args:
                if not isinstance(a, str):
                    continue
                if a.startswith("./") or a.startswith("../") or (
                    a.endswith(".sh") and "/" in a and not a.startswith("$")
                ):
                    err(f"mcp-command-portability: {base} {sname} args {a}")


# --- pi and hermes channels (phase 1 verified 2026-12-15, owner directive 15.12) ---

ENV_PASSTHROUGH_RE = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}")
PI_MCP_SCHEMA = "https://pi.dev/schemas/mcp.schema.json"
# Secret-shaped env KEY names (CR-055-class; Hermes portable MCP docs: "Values
# declared in portable MCP env are visible package data, not a secret storage
# mechanism. Do not place credentials in mcp.json."). Only literal (non-
# passthrough) values under such keys fail — ${NAME} passthrough and pi's
# !command secret-resolution refs are the sanctioned forms.
SECRET_NAME_RE = re.compile(
    r"(?i)(?:^|[_-])(?:token|secret|password|passwd|passphrase|api[_-]?key|private[_-]?key|credential)(?:$|[_-])"
)
CREDENTIAL_LITERAL_RES = (
    re.compile(r"sk-[A-Za-z0-9_-]{10,}"),                        # OpenAI-style keys
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),                   # GitHub tokens
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),                 # GitHub fine-grained PATs
    re.compile(r"AKIA[0-9A-Z]{16}"),                             # AWS access key ids
    re.compile(r"xox[abprs]-[A-Za-z0-9-]{10,}"),                 # Slack tokens
    re.compile(r"[?&](?:token|api[_-]?key|apikey|access[_-]?token)="),  # credentialed query strings
    re.compile(r"://[^/\s@:]+:[^/\s@]+@"),                       # user:password@host URLs
)


def check_pi_reference_mcp(path: Path, root: Path) -> None:
    """pi reference mcp.json: pi-native schema + launch/env contract. This file
    is never loaded by pi from the package — a pi package cannot declare MCP
    servers, so the artifact is merged into the user's ~/.pi/agent/mcp.json by
    hand (README carries the instruction)."""
    if not path.exists():
        return
    d = load_json(path)
    if d and d.get("$schema") != PI_MCP_SCHEMA:
        err(f"{path.relative_to(ROOT)}: $schema should be the pi MCP schema (pi-native reference form)")
    check_channel_launch_paths(path, root)


def check_portable_mcp_manifest(path: Path, root: Path) -> None:
    """Hermes portable mcp.json: Agent Plugins 1.0 mcp schema + the portable
    launch/env contract — NOT the zcode/vscode ${user_config.*} env contract
    (portable packages pass user variables through as whole-value ${NAME}
    entries). The root mcp.json loads when the package is enabled."""
    if not path.exists():
        return
    d = load_json(path)
    if d and d.get("$schema") != MCP_SCHEMA:
        err(f"{path.relative_to(ROOT)}: $schema should be the Agent Plugins 1.0 mcp schema (portable package form)")
    check_channel_launch_paths(path, root)


def check_channel_launch_paths(manifest: Path, root: Path, token: str | None = None,
                               env_re: re.Pattern = ENV_PASSTHROUGH_RE,
                               env_desc: str = "whole-value ${{NAME}} passthrough (portable/pi form)") -> None:
    """Launch-path gate for the pi/hermes/qwen manifests: command/args follow
    the same rules as the 1.0 flavors (bare names resolve on PATH, path-like
    values must resolve to existing files inside the instance root, no
    unknown ${{...}} tokens — ``token`` names the channel's own documented
    launch-root token, if any), and env values must be whole-value
    passthrough entries (``env_re``, per-channel sanctioned form) or empty.
    Deliberately not a reuse of check_launch_paths: that gate enforces the
    zcode/vscode ${{user_config.*}} env contract, which is not the
    portable/qwen one."""
    if not manifest.exists():
        return
    d = load_json(manifest)
    if not d:
        return
    rel = str(manifest.relative_to(ROOT))
    servers = d.get("mcpServers")
    if servers is None:
        return
    if not isinstance(servers, dict):
        err(f"{rel}: mcpServers must be an object")
        return
    for sname, srv in servers.items():
        if not isinstance(srv, dict):
            err(f"{rel}: server '{sname}' must be an object")
            continue
        cmd = srv.get("command")
        if cmd is not None and not isinstance(cmd, str):
            err(f"{rel}: server '{sname}': command must be a string (got {type(cmd).__name__})")
            cmd = None
        if isinstance(cmd, str):
            if not cmd.strip():
                err(f"{rel}: server '{sname}': command is empty or whitespace-only — the server cannot launch")
            else:
                check_launch_value(rel, sname, "command", cmd, root, token)
        args = srv.get("args")
        if args is not None and not isinstance(args, list):
            err(f"{rel}: server '{sname}': args must be an array")
        elif args is not None and isinstance(cmd, str) and check_bash_c_program(rel, sname, cmd, args, token):
            pass  # bash -c shell-program form — validated above, not as packaging paths
        elif args is not None:
            for i, arg in enumerate(args):
                if isinstance(arg, str):
                    check_launch_value(rel, sname, f"args[{i}]", arg, root, token)
                else:
                    err(f"{rel}: server '{sname}': args[{i}] must be a string (got {type(arg).__name__})")
        env = srv.get("env")
        if env is None:
            continue
        if not isinstance(env, dict):
            err(f"{rel}: server '{sname}': env must be an object")
            continue
        for key, val in env.items():
            if not isinstance(val, str):
                err(f"{rel}: server '{sname}': env['{key}'] must be a string (got {type(val).__name__})")
            elif not val:
                continue  # an empty entry behaves as absent — legal
            elif env_re.fullmatch(val) is None:
                err(f"{rel}: server '{sname}': env['{key}'] must be a {env_desc} or empty — literals are config, not packaging")


def check_mcp_json_secrets(path: Path, allow_bang: bool = True,
                           extra_passthrough_re: re.Pattern | None = None) -> None:
    """Secrets gate over pi/hermes/qwen mcpServers env blocks (Hermes docs
    forbid credentials in portable MCP env; CR-055-class for the hub). Two
    defect classes: a literal (non-passthrough) value under a secret-shaped
    env KEY, and a credential-shaped literal under ANY key in
    env/command/args. ``allow_bang`` admits pi's !command secret-resolution
    refs (not a qwen form); ``extra_passthrough_re`` admits the channel's own
    passthrough spelling (qwen expands whole-value $NAME)."""
    if not path.exists():
        return
    d = load_json(path)
    if not d:
        return
    servers = d.get("mcpServers")
    if not isinstance(servers, dict):
        return  # shape defects belong to the launch-path gates
    rel = str(path.relative_to(ROOT))
    for sname, srv in servers.items():
        if not isinstance(srv, dict):
            continue
        env = srv.get("env")
        if isinstance(env, dict):
            for key, val in env.items():
                if not isinstance(val, str) or not val:
                    continue
                if ENV_PASSTHROUGH_RE.fullmatch(val) or (allow_bang and val.startswith("!")):
                    continue  # sanctioned passthrough / secret-resolution forms
                if extra_passthrough_re is not None and extra_passthrough_re.fullmatch(val):
                    continue  # channel's own passthrough spelling — no literal either way
                if SECRET_NAME_RE.search(str(key)):
                    err(f"{rel}: server '{sname}': env '{key}' carries a literal value — credentials are forbidden in mcp.json (use a whole-value ${{NAME}} passthrough)")
                    continue
                for cre in CREDENTIAL_LITERAL_RES:
                    if cre.search(val):
                        err(f"{rel}: server '{sname}': env '{key}' matches a credential literal pattern — secrets are forbidden in mcp.json")
                        break
        for field in ("command", "args"):
            vals = srv.get(field)
            if isinstance(vals, str):
                vals = [vals]
            if not isinstance(vals, list):
                continue
            for v in vals:
                if not isinstance(v, str):
                    continue
                for cre in CREDENTIAL_LITERAL_RES:
                    if cre.search(v):
                        err(f"{rel}: server '{sname}': {field} value matches a credential literal pattern — secrets are forbidden in mcp.json")
                        break


CROSS_CHANNEL_PATH_RE = re.compile(r"(?:\.\./|plugins/[A-Za-z0-9-]+/)(?:zcode|vscode|pi|hermes|qwen)/")


def check_cross_channel_references(manifest: Path, pack_name: str, channel: str) -> None:
    """Isolation directive (owner, 15.12): a manifest of one channel must not
    reach into another channel's tree — no sibling-channel path references
    and, outside the zcode channel, no ${{ZCODE_PLUGIN_ROOT}} launch token.
    Raw-text scan so a reference nested in any field is caught; references
    into the manifest's OWN channel tree (a homepage URL, say) pass."""
    if not manifest.exists():
        return
    text = manifest.read_text(encoding="utf-8", errors="replace")
    rel = str(manifest.relative_to(ROOT))
    own_prefix = f"plugins/{pack_name}/{channel}/"
    for m in CROSS_CHANNEL_PATH_RE.finditer(text):
        if m.group(0).startswith(own_prefix):
            continue
        err(f"{rel}: cross-channel path reference '{m.group(0)}' — channels are isolated trees (no shared paths)")
    if channel != "zcode" and TOKEN_ZCODE_INSTANCE in text:
        err(f"{rel}: ${{ZCODE_PLUGIN_ROOT}} token outside the zcode channel — channels are isolated trees")


def check_pi_package(pack: Path) -> None:
    """pi-package manifest gate (npm-publishable form, owner revision 15.12):
    name must be @korrnals/<plugin>, keywords must carry 'pi-package', `files`
    must cover exactly the instance contents (npm-implicit entries excluded;
    an entry pointing at nothing is dead packaging), and the `pi` key may hold
    only documented resource keys. The agent-dir consistency rule runs both
    ways: pi.subagents.agents (or pi-subagents.agents) declared without a
    shipped agents/ tree, and an agents/ tree without the declaration, both
    fail — the extension silently ignores undeclared agent dirs and a dangling
    declaration is dead config (do NOT create subagents for agent-less
    plugins)."""
    pj = pack / "pi" / "package.json"
    if not pj.is_file():
        return  # missing manifest reported by check_instance_layout
    d = load_json(pj)
    if not d:
        return
    rel = str(pj.relative_to(ROOT))
    name = d.get("name")
    if name != f"@korrnals/{pack.name}":
        err(f"{rel}: name must be '@korrnals/{pack.name}' (npm-publishable form, owner revision 15.12; got {name!r})")
    keywords = d.get("keywords")
    if not isinstance(keywords, list) or "pi-package" not in keywords:
        err(f"{rel}: keywords must include 'pi-package' (Pi package gallery eligibility)")
    if not d.get("version"):
        err(f"{rel}: missing 'version' (the package update axis)")
    pi = d.get("pi")
    if not isinstance(pi, dict):
        err(f"{rel}: missing 'pi' manifest object (resource declarations live there)")
        pi = {}
    bad_keys = set(pi) - PI_RESOURCE_KEYS
    if bad_keys:
        err(f"{rel}: keys outside the pi manifest resource set {sorted(PI_RESOURCE_KEYS)}: {sorted(bad_keys)} (pi declares no MCP — mcp.json stays a reference artifact)")
    files = d.get("files")
    if not isinstance(files, list) or not files:
        err(f"{rel}: 'files' must be a non-empty array covering the instance contents (npm-publishable form)")
    else:
        implicit = {"package.json"} | README_LICENSE_EXTRA
        covered: set = set()
        for e in files:
            if not isinstance(e, str) or not e.strip():
                err(f"{rel}: files entry must be a non-empty string (got {e!r})")
                continue
            clean = e.removeprefix("./").rstrip("/")
            if not clean or ".." in Path(clean).parts or Path(clean).is_absolute():
                err(f"{rel}: files entry '{e}' must be a relative path without '..'")
                continue
            covered.add(clean.split("/")[0])
            if not (pack / "pi" / clean).exists():
                err(f"{rel}: files entry '{e}' does not exist inside the pi instance (dead packaging entry)")
        on_disk = {c.name for c in (pack / "pi").iterdir() if c.name not in implicit}
        uncovered = sorted(on_disk - covered)
        if uncovered:
            err(f"{rel}: 'files' does not cover pi-instance artifacts: {uncovered} (files must cover exactly the instance contents)")
    declared = (isinstance(pi.get("subagents"), dict) and "agents" in pi["subagents"]) or (
        isinstance(d.get("pi-subagents"), dict) and "agents" in d["pi-subagents"]
    )
    has_agents = (pack / "pi" / "agents").is_dir()
    if declared and not has_agents:
        err(f"{rel}: pi.subagents.agents declared but no pi agents/ tree shipped — dead declaration (do NOT create subagents for agent-less plugins)")
    if has_agents and not declared:
        err(f"{rel}: pi agents/ tree shipped without a pi.subagents.agents (or pi-subagents.agents) declaration — pi-subagents would silently never load them")


def check_pi_agents_grammar(pidir: Path) -> None:
    """pi agent grammar gate — for the wave that adds pi agents (none exist
    today). pi-subagents `tools` is a strict allowlist: lowercase builtins
    read/grep/find/ls/bash/edit/write (phase-1 finding, pi docs) and MCP forms
    mcp:<server>[/<tool>] only — anything else fails (Pi fails the child
    before its first turn on unknown names, so the defect is loud at runtime;
    the gate makes it loud at packaging time). Frontmatter without name or
    description is the silent-skip defect class: pi-subagents skips such
    files without any warning. An omitted tools: line is legal for pi — the
    child receives Pi's builtin tools."""
    agents = pidir / "agents"
    if not agents.is_dir():
        return
    for md in sorted(agents.rglob("*.md")):
        rel = str(md.relative_to(ROOT))
        m = FRONTMATTER_RE.match(read_text_normalized(md))
        if not m:
            err(f"{rel}: no frontmatter — pi-subagents requires name/description there")
            continue
        if yaml is not None:
            try:
                fm = yaml.safe_load(m.group(1))
            except Exception:
                fm = None  # parse failure already reported by check_frontmatter
            if isinstance(fm, dict):
                missing = [k for k in ("name", "description") if not fm.get(k)]
                if missing:
                    err(f"{rel}: frontmatter missing {missing} — pi-subagents silently skips the file")
        tools = extract_tools(m.group(1))
        if tools is None:
            continue
        for t in tools:
            base = t.strip(" '\"")
            if base in PI_BUILTIN_OK or PI_MCP_TOOL_RE.fullmatch(base):
                continue
            err(f"{rel}: tool '{base}' outside the pi grammar ({', '.join(sorted(PI_BUILTIN_OK))}, mcp:<server>[/<tool>])")


# --- qwen channel (phase 2, 2026-12-15; research artifact
# drafts/hub-qwen-code-research-2026-12-15.md — native qwen-extension form) ---

# The settings.json mcpServers schema expands whole-value $NAME env entries
# (docs example: "API_KEY": "$MY_API_TOKEN"); ${NAME} is admitted as the same
# passthrough class (no literal credential either way). pi's !command refs are
# NOT a qwen form. ${extensionPath} is the documented install-path token.
QWEN_ENV_PASSTHROUGH_RE = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*")
TOKEN_QWEN_INSTANCE = "${extensionPath}"
# Documented qwen-extension.json field set (getting-started-extensions +
# introduction, 2026-11). A key outside the set is a typo class ('skill') or
# an undocumented field — both fail the shape gate (do not invent fields).
QWEN_MANIFEST_KEYS = {
    "name", "version", "mcpServers", "channels", "contextFileName",
    "commands", "skills", "agents", "workflows", "settings",
}
# v0.29+ builtin tool grammar, enumerated per developers/tools page (the docs
# ship no single list page): file-system/shell/task/multi-file/todo/web/
# memory/plan/monitor, agent continuation (list_agents/send_message),
# code-mode (exec/tool_call/tool_search) and ask_user_question. Runtime
# behavior on unknown names is undocumented (v0.29 'reject 0.28 tool names'
# proves validation exists) — the gate is strict: allowlist + MCP forms only.
QWEN_BUILTIN_OK = {
    "list_directory", "read_file", "read_many_files", "notebook_edit",
    "write_file", "glob", "grep_search", "run_shell_command", "todo_write",
    "agent", "web_fetch", "web_search", "memory", "exit_plan_mode", "monitor",
    "list_agents", "send_message", "exec", "tool_call", "tool_search",
    "ask_user_question",
}
QWEN_MCP_TOOL_RE = re.compile(r"mcp__[A-Za-z0-9_-]+(?:__[A-Za-z0-9_.-]+)?")
QWEN_RESOURCE_KEYS = ("skills", "commands", "agents", "workflows")


def check_qwen_manifest(inst: Path, pack: Path) -> None:
    """qwen-extension.json shape + honesty gate. name+version required (the
    extension name namespaces its skills — <extension>:<skill> — so it must
    equal the plugin name); keys outside the documented set fail; a declared
    skills/commands/agents/workflows directory must exist and carry content
    (dead-declaration class: qwen loads resource dirs from the manifest
    declarations, so a declaration without a directory loads nothing). A
    directory WITHOUT the declaration stays legal — the keys are optional
    and default to the standard names."""
    mpath = inst / "qwen-extension.json"
    if not mpath.is_file():
        return  # missing manifest reported by check_instance_layout
    d = load_json(mpath)
    if not d:
        return
    rel = str(mpath.relative_to(ROOT))
    extra = set(d) - QWEN_MANIFEST_KEYS
    if extra:
        err(f"{rel}: fields outside the documented qwen-extension.json set {sorted(QWEN_MANIFEST_KEYS)}: {sorted(extra)}")
    name = d.get("name")
    if name is None:
        err(f"{rel}: missing 'name' — the extension name namespaces its skills and /help tags")
    elif name != pack.name:
        err(f"{rel}: extension name {name!r} != plugin '{pack.name}' (skills load namespaced as <extension>:<name>)")
    if not d.get("version"):
        err(f"{rel}: missing 'version' (the update axis for npm-sourced installs)")
    for key in QWEN_RESOURCE_KEYS:
        if key not in d:
            continue
        val = d[key]
        if not isinstance(val, str) or not val.strip() or "/" in val or val.strip() in (".", ".."):
            err(f"{rel}: '{key}' must be a plain subdirectory name (got {val!r})")
            continue
        rdir = inst / val.strip()
        if not rdir.is_dir():
            err(f"{rel}: '{key}: {val}' declared but the directory does not exist — dead declaration (omit the key or ship the content)")
            continue
        if key == "skills":
            populated = any(p.is_dir() and (p / "SKILL.md").is_file() for p in rdir.iterdir())
        else:
            populated = any(rdir.glob("**/*.md"))
        if not populated:
            err(f"{rel}: '{key}: {val}' declared but the directory carries no content — dead declaration")
    settings = d.get("settings")
    if settings is not None and (
        not isinstance(settings, list) or not all(isinstance(e, dict) and e for e in settings)
    ):
        err(f"{rel}: 'settings' must be a list of non-empty objects (documented entry: name/description/envVar/sensitive)")


def check_qwen_agents_grammar(qdir: Path) -> None:
    """qwen agents grammar gate — for the wave that adds qwen agents (none
    exist today; the zcode→qwen agent-grammar conversion is a follow-up).
    agent files are markdown + YAML frontmatter with name/description; the
    silent-skip semantics are UNDOCUMENTED, so both fields are required
    (strict by design). tools:/disallowedTools: lists follow the v0.29+
    grammar: snake_case builtins (QWEN_BUILTIN_OK) and MCP references
    mcp__<server>[__<tool>] — anything else fails. An absent tools: line is
    legal (documented default: the agent inherits the parent's MCP tools)."""
    agents = qdir / "agents"
    if not agents.is_dir():
        return
    for md in sorted(agents.rglob("*.md")):
        rel = str(md.relative_to(ROOT))
        m = FRONTMATTER_RE.match(read_text_normalized(md))
        if not m:
            err(f"{rel}: no frontmatter — qwen agent files require name/description (skip semantics undocumented, strict gate)")
            continue
        if yaml is not None:
            try:
                fm = yaml.safe_load(m.group(1))
            except Exception:
                fm = None  # parse failure already reported by check_frontmatter
            if isinstance(fm, dict):
                missing = [k for k in ("name", "description") if not fm.get(k)]
                if missing:
                    err(f"{rel}: frontmatter missing {missing} — qwen agent files require both (skip semantics undocumented)")
        for key in ("tools", "disallowedTools"):
            tools = extract_tools(m.group(1), key=key)
            for t in tools or []:
                base = t.strip(" '\"")
                if base in QWEN_BUILTIN_OK or QWEN_MCP_TOOL_RE.fullmatch(base):
                    continue
                err(f"{rel}: {key} entry '{base}' outside the qwen tool grammar (v0.29+ snake_case builtin or mcp__<server>[__<tool>])")


# P3 vscode tools-grammar lint (defect class 14): (plugin, category) ->
# {agent file relpath -> offending tokens}. Flushed as one WARN per
# (plugin, category) — the mirror-parity summary style. Module-level state
# like errors/warnings above: the scan spans two walks (instances and the
# wrapper loop), the report is per plugin.
vscode_grammar_findings: dict[tuple[str, str], dict[str, set]] = {}

GRAMMAR_CATEGORY_TEXT = {
    "legacy": "legacy-era tool names {tokens} (silently ignored by VS Code)",
    "todos": "'todos' is not a current alias (the current alias is 'todo')",
    "bare-vscode": "bare 'vscode' without a '/tool' suffix (current form: 'vscode/<tool>')",
    "foreign": "tool names outside the current VS Code grammar: {tokens}",
}


def classify_vscode_tool(token: str) -> str | None:
    """Grammar category for one tools entry, or None when the entry fits the
    current VS Code grammar. A qualified <head>/<tail> with both parts
    non-empty covers client bundles (browser/notebook/vscode), extension ids
    and MCP server tools in one branch; a partition with an empty side
    (e.g. 'vscode/' or '/x') is outside the grammar."""
    head, sep, tail = token.partition("/")
    if sep:
        return None if head and tail else "foreign"
    if token == "*":
        return None  # the wildcard — "use * to select all tools"
    if token.lower() in VSCODE_BUILTIN_OK:
        return None
    if token in VSCODE_LEGACY_NAMES:
        return "legacy"
    if token == "todos":
        return "todos"
    if token == "vscode":
        return "bare-vscode"
    return "foreign"


def check_vscode_tools_grammar(md: Path, pack: str) -> None:
    """Scan one *.agent.md tools: line (defect class 14; findings of
    HARD_GRAMMAR_PACKS fail the build, others stay WARN).
    Frontmatter defects belong to check_frontmatter; a missing/empty tools:
    line means VS Code's default tool set, not a grammar violation, so it
    stays out of this gate's scope. Pure text parsing (extract_tools), so
    the gate runs in degraded PyYAML mode too."""
    m = FRONTMATTER_RE.match(read_text_normalized(md))
    if not m:
        return
    tools = extract_tools(m.group(1))
    if not tools:
        return
    found: dict[str, set] = {}
    for t in tools:
        token = t.strip(" '\"")
        cat = classify_vscode_tool(token)
        if cat:
            found.setdefault(cat, set()).add(token)
    if not found:
        return
    rel = str(md.relative_to(ROOT))
    for cat, tokens in found.items():
        vscode_grammar_findings.setdefault((pack, cat), {}).setdefault(rel, set()).update(tokens)


def flush_vscode_grammar_warnings() -> None:
    """Emit the grammar findings: one line per (plugin, category) — the
    offending tokens name the defect, the count + capped file list documents
    its scope without flooding the report (a plugin carries 51+51 agents).
    Packs in HARD_GRAMMAR_PACKS emit ERRORS (their converter is fixed — a
    finding is a regression); the rest stay WARN until their converter line
    is fixed."""
    for (pack, cat), files in sorted(vscode_grammar_findings.items()):
        tokens = sorted(set().union(*files.values()))
        desc = GRAMMAR_CATEGORY_TEXT[cat]
        if "{tokens}" in desc:
            desc = desc.replace("{tokens}", cap(tokens, 8))
        paths = sorted(files)
        msg = f"plugins/{pack}: vscode tools grammar — {desc} — {len(paths)} file(s): {cap(paths, 4)}"
        if pack in HARD_GRAMMAR_PACKS:
            err(f"{msg} — the {pack} converter is fixed to the current grammar: a finding here is a regression (HARD_GRAMMAR_PACKS)")
        else:
            warn(msg)


def check_vscode_purity(vdir: Path, pack: str) -> None:
    na = vdir / "com.github.copilot" / "agents"
    if na.is_dir():
        bad_names = [f for f in os.listdir(na) if f.endswith(".md") and not f.endswith(".agent.md")]
        if bad_names:
            err(f"{vdir.relative_to(ROOT)}: agents without the .agent.md suffix are not registered by VS Code: {cap(bad_names, 4)}")
        for md in na.glob("*.agent.md"):
            check_agent_keys(md, "vscode")  # GCW-internal keys, canonical layout
            check_vscode_tools_grammar(md, pack)  # tools grammar (defect class 14; HARD_GRAMMAR_PACKS fail)
            text = read_text_normalized(md)
            if re.search(r"mcp__plugin_[A-Za-z0-9_-]+__", text):
                err(f"{str(md.relative_to(ROOT))}: zcode MCP name (mcp__plugin_...) in the vscode instance")


def instance_version(instance: Path, zcode: bool = True) -> str | None:
    """Instance manifest version. A zcode instance keeps its manifest at
    .zcode-plugin/plugin.json, a vscode instance at plugin.json — the
    channel's own location is probed first (the other location is a
    forbidden artifact per spec v2 §3)."""
    rels = (".zcode-plugin/plugin.json", "plugin.json") if zcode else ("plugin.json", ".zcode-plugin/plugin.json")
    for rel in rels:
        p = instance / rel
        if p.exists():
            d = load_json(p)
            if d:
                return d.get("version")
    return None


# spec v2 §3 + channel registry (owner isolation directive, 15.12): per-channel
# artifact whitelists. Entries outside the whitelist are cross-channel infection
# classes (e.g. a zcode agents/ dir inside a vscode instance, or an instance
# manifest in the wrong channel). README and LICENSE-side extras are allowed as
# EXACT names only (case-insensitive) — a prefix rule would wave through e.g.
# README.old or LICENSE.suspect.sh.
README_LICENSE_EXTRA = {"readme.md", "readme", "license", "license.md", "license.txt", "notice"}
KNOWN_CHANNELS = ("zcode", "vscode", "pi", "hermes", "qwen")
# 'hooks' joins the whitelist on the strength of the official zcode plugin
# docs (zcode.z.ai/en/docs/plugin, verified 2026-12-23: hooks/hooks.json is a
# documented component, declared via the manifest 'hooks' key; gate 20 demands
# the declaration). 'instructions' stays out — no documented zcode form (VG-4).
ZCODE_INSTANCE_ALLOWED = {"agents", "commands", "skills", "hooks", "mcp", "mcp.json", "vendor", "assets", ".zcode-plugin"}
VSCODE_INSTANCE_ALLOWED = {"com.github.copilot", "skills", "mcp", "mcp.json", ".mcp.json", "plugin.json", "vendor"}
# pi: npm-publishable package (owner revision 15.12) — agents/prompts/extensions
# are already whitelisted so the agent-conversion wave needs no whitelist change;
# the pi grammar gate polices them instead. CHANGELOG.md feeds Pi's optional
# changelog surface. hermes: portable Agent Plugins v1.0 subset only.
PI_INSTANCE_ALLOWED = {"package.json", "skills", "agents", "prompts", "extensions", "themes", "mcp.json", "mcp", "CHANGELOG.md"}
HERMES_INSTANCE_ALLOWED = {"plugin.json", "skills", "mcp.json", "mcp"}
# qwen: native qwen-extension — the manifest declares the resource dirs
# (skills/commands/agents/workflows, custom names honored by the whitelist
# union in check_instance_layout); mcp/ carries the vesma connector script.
# agents/commands/workflows are loaded natively by qwen, so they stay legal —
# the honesty class here is the manifest's dead declaration (gate 19), not a
# directory ban.
QWEN_INSTANCE_ALLOWED = {"qwen-extension.json", "skills", "agents", "commands", "workflows", "mcp"}
CHANNEL_ALLOWED = {
    "zcode": ZCODE_INSTANCE_ALLOWED,
    "vscode": VSCODE_INSTANCE_ALLOWED,
    "pi": PI_INSTANCE_ALLOWED,
    "hermes": HERMES_INSTANCE_ALLOWED,
    "qwen": QWEN_INSTANCE_ALLOWED,
}
# Forbidden artifacts per channel; the report names WHY each set is forbidden.
# hermes agents//commands/ is the honesty gate: the portable adapter has no
# channel equivalent, so such content would silently never load.
CHANNEL_FORBIDDEN = {
    "zcode": {"plugin.json", "com.github.copilot"},  # zcode manifest lives at .zcode-plugin/plugin.json
    "vscode": {".zcode-plugin"},  # vscode manifest lives at plugin.json
    "pi": set(),
    "hermes": {"agents", "commands"},
    "qwen": set(),
}
CHANNEL_FORBIDDEN_WHY = {
    "zcode": "forbidden artifact (spec v2 §3: the zcode manifest lives at .zcode-plugin/plugin.json)",
    "vscode": "forbidden artifact (spec v2 §3: the vscode manifest lives at plugin.json)",
    "pi": "forbidden artifact",
    "hermes": "no channel equivalent — the portable Agent Plugins adapter does not load it, the content would silently never work (honesty gate)",
    "qwen": "forbidden artifact",
}

# pi agent grammar (phase-1 findings, pi docs cli.md + pi-subagents docs/agents.md;
# brief 15.12 — strict set, the wave that needs more reopens the gate): lowercase
# builtins read/grep/find/ls/bash/edit/write and MCP forms mcp:<server>[/<tool>].
PI_BUILTIN_OK = {"read", "grep", "find", "ls", "bash", "edit", "write"}
PI_MCP_TOOL_RE = re.compile(r"mcp:[A-Za-z0-9_-]+(?:/[A-Za-z0-9_.*-]+)?")
# Documented `pi` manifest resource keys (pi docs packages.md). pi declares no
# MCP servers — mcp.json stays a reference artifact (owner decision, MVP).
PI_RESOURCE_KEYS = {"extensions", "skills", "prompts", "themes", "image", "video", "changelogPath"}


def check_instance_layout(pack: Path) -> None:
    rel = str(pack.relative_to(ROOT))
    zdir = pack / "zcode"
    # Channel registry gate (owner isolation directive, 15.12): only the four
    # registered channels may exist under plugins/<p>/ — anything else is an
    # unknown channel and fails, so a new harness never lands as a silent
    # sibling directory.
    unknown = [d.name for d in sorted(pack.iterdir()) if d.is_dir() and d.name not in KNOWN_CHANNELS]
    if unknown:
        err(f"{rel}: unknown channel directory — registry is {', '.join(KNOWN_CHANNELS)}: {sorted(unknown)}")
    if not (zdir / ".zcode-plugin" / "plugin.json").is_file():
        err(f"{rel}/zcode: .zcode-plugin/plugin.json missing — zcode cannot install this instance")
    if not (pack / "vscode" / "plugin.json").is_file():
        err(f"{rel}/vscode: plugin.json missing at the instance root (Agent Plugins 1.0 requires it)")
    if (pack / "pi").is_dir() and not (pack / "pi" / "package.json").is_file():
        err(f"{rel}/pi: package.json missing — pi cannot install this package (the `pi` manifest lives there)")
    if (pack / "hermes").is_dir() and not (pack / "hermes" / "plugin.json").is_file():
        err(f"{rel}/hermes: plugin.json missing at the instance root (portable Agent Plugins 1.0 requires it)")
    if (pack / "qwen").is_dir() and not (pack / "qwen" / "qwen-extension.json").is_file():
        err(f"{rel}/qwen: qwen-extension.json missing at the instance root (native qwen extensions discover it there)")
    for inst_name in KNOWN_CHANNELS:
        inst = pack / inst_name
        if not inst.is_dir():
            continue
        allowed = CHANNEL_ALLOWED[inst_name]
        if inst_name == "qwen":
            # the docs let the manifest point resources at CUSTOM subdirectory
            # names — declared names join the whitelist for the child scan
            # below (parse leniently here; the manifest gate reports shape
            # defects so they are not double-reported)
            try:
                qd = json.loads((inst / "qwen-extension.json").read_text(encoding="utf-8"))
                allowed = allowed | {qd[k].strip() for k in QWEN_RESOURCE_KEYS
                                     if isinstance(qd.get(k), str) and qd.get(k).strip()}
            except Exception:
                pass
        for bad in sorted(CHANNEL_FORBIDDEN[inst_name]):
            if (inst / bad).exists():
                err(f"{rel}/{inst_name}: '{bad}' present — {CHANNEL_FORBIDDEN_WHY[inst_name]}")
        for child in sorted(inst.iterdir()):
            # forbidden artifacts are reported once above — no double report
            if child.name in allowed or child.name in CHANNEL_FORBIDDEN[inst_name] or child.name.lower() in README_LICENSE_EXTRA:
                continue
            err(f"{rel}/{inst_name}: artifact '{child.name}' is outside the {inst_name} instance whitelist — likely cross-channel infection (spec v2 §3)")
    zman = load_json(zdir / ".zcode-plugin" / "plugin.json") if (zdir / ".zcode-plugin" / "plugin.json").exists() else None
    if zman:
        for key, val in zman.items():
            if isinstance(val, str) and val.startswith("./") and not (zdir / val).exists():
                err(f"{rel}/zcode: manifest path '{key}: {val}' does not resolve inside the instance")


def check_github_marketplace(root_marketplace: dict) -> None:
    """Parity of the VS Code marketplace copy (.github/plugin/marketplace.json)
    against the root marketplace and the vscode/plugins/* tree.

    The copy has its own source scheme (metadata.pluginRoot + bare directory
    names) — it is intentionally NOT normalized against the root schema.
    Only three things must agree: the plugin name set equals the set of
    directories under pluginRoot, each entry version equals the root
    marketplace version, and pluginRoot resolves to a directory. A malformed
    entry name — or an absent version, on either side — stands outside
    version parity: the single report names the root cause and no version
    comparison cascades it."""
    gh_path = ROOT / ".github" / "plugin" / "marketplace.json"
    if not gh_path.is_file():
        err(".github/plugin/marketplace.json: missing — the VS Code marketplace copy is load-bearing (VS Code discovers plugins through it)")
        return
    gh = load_json(gh_path)
    if gh is None:
        return
    meta = gh.get("metadata") or {}
    root_rel = meta.get("pluginRoot", "")
    if not root_rel:
        err(".github/plugin/marketplace.json: metadata.pluginRoot missing")
        return
    rp = Path(root_rel)
    if rp.is_absolute() or ".." in rp.parts:
        err(f".github/plugin/marketplace.json: metadata.pluginRoot '{root_rel}' must be a repo-relative path without '..'")
        return
    plugin_root = ROOT / root_rel.removeprefix("./")
    if not plugin_root.is_dir():
        err(f".github/plugin/marketplace.json: metadata.pluginRoot '{root_rel}' does not resolve to a directory")
        return
    root_versions = {e.get("name"): e.get("version") for e in root_marketplace.get("plugins", [])
                     if entry_name_valid(e.get("name"))}
    root_no_version = {e.get("name") for e in root_marketplace.get("plugins", [])
                       if entry_name_valid(e.get("name")) and not e.get("version")}
    # malformed = a PRESENT name that is not kebab-case; an absent name is
    # its own single report upstream ('plugin entry without name') and must
    # not widen the not-present cascade-note window below
    root_has_malformed_names = any(e.get("name")
                                   and not entry_name_valid(e.get("name"))
                                   for e in root_marketplace.get("plugins", []))
    # conservative provenance gate: the copy's own metadata.version, when the
    # field is present, must not drift from the root marketplace's gcw entry
    # (absent root version is reported by the root gate itself — no cascade)
    if "version" in meta and root_versions.get("gcw") and meta.get("version") != root_versions.get("gcw"):
        err(f".github/plugin/marketplace.json: metadata.version {meta.get('version')} != root marketplace.json gcw version {root_versions.get('gcw')}")
    gh_names: set = set()
    for entry in gh.get("plugins", []):
        name = entry.get("name")
        if not name:
            err(".github/plugin/marketplace.json: plugin entry without 'name'")
            continue
        if not entry_name_valid(name):
            # the malformed name is reported as the kebab defect it is and
            # joins no parity set — no 'version != None' cascade follows it
            err(f".github/plugin/marketplace.json: {name!r}: entry name must be kebab-case ({KEBAB_RE.pattern})")
            continue
        if name in gh_names:
            err(f".github/plugin/marketplace.json: duplicate entry '{name}'")
        gh_names.add(name)
        if name not in root_versions:
            # absent from the root's valid entries: either fallout of a
            # malformed rename (the kebab error already names that root
            # cause) or genuinely unknown to the root marketplace — either
            # way it is reported; inside the malformed-names window the
            # message carries the cascade note so silence cannot hide a
            # renamed plugin behind a known root cause
            if root_has_malformed_names:
                err(f".github/plugin/marketplace.json: {name}: entry not present in root marketplace.json (root has malformed names — entry may be a renamed plugin; verify manually)")
            else:
                err(f".github/plugin/marketplace.json: {name}: entry not present in root marketplace.json")
            continue
        if not entry.get("version"):
            # the copy's own absent-version defect: reported BEFORE the
            # root_no_version skip below so an absent version on BOTH sides
            # yields two single reports (one per side, as the docstring
            # promises) — the skip suppresses only the comparison, never
            # the copy-side report itself
            err(f".github/plugin/marketplace.json: {name}: entry has no 'version'")
            continue
        if name in root_no_version:
            # the root gate already reports the missing version for this
            # entry — a comparison here would only cascade that single root
            # cause into a misleading 'version X != None' pair
            continue
        if entry.get("version") != root_versions.get(name):
            err(f".github/plugin/marketplace.json: {name}: version {entry.get('version')} != root marketplace.json {root_versions.get(name)}")
    wrap_names = {p.name for p in plugin_root.iterdir() if p.is_dir()}
    missing, extra = sorted(gh_names - wrap_names), sorted(wrap_names - gh_names)
    if missing or extra:
        err(f".github/plugin/marketplace.json: entry set != {root_rel} directories — missing: {cap(missing, 4)}; extra: {cap(extra, 4)}")


def check_symlinks() -> None:
    """No symlinks anywhere under plugins/** or vscode/**, except paths under
    a ``vendor`` directory: bundled npm vendor trees legitimately ship
    node_modules/.bin symlinks (google-workspace, git mode 120000). Everything
    else must be a real file — a symlink outside vendor is a packaging
    escape (the published archive would dangle or leak outside paths)."""
    for base in ("plugins", "vscode"):
        top = ROOT / base
        if not top.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(top, followlinks=False):
            for nm in dirnames + filenames:
                p = Path(dirpath) / nm
                if not p.is_symlink():
                    continue
                if "vendor" in p.relative_to(ROOT).parts:
                    continue
                err(f"{p.relative_to(ROOT)}: symlink outside a vendor/ tree is forbidden")


DEGRADED_LINE = "DEGRADED: PyYAML missing — YAML/frontmatter/parity checks skipped"


def _hash_tree(base: Path) -> dict:
    """Relative path -> sha256 for every regular file under base."""
    out: dict = {}
    for dirpath, _dirnames, filenames in os.walk(base, followlinks=False):
        for fn in filenames:
            p = Path(dirpath) / fn
            out[str(p.relative_to(base))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _warn_tree_desync(pack_name: str, what: str, inst: Path, wrap: Path) -> None:
    """WARN when the wrapper tree is not byte-identical (sha256) to the
    instance tree. A directory missing on either side counts as a full
    desync — absence is not parity."""
    if not inst.is_dir() and not wrap.is_dir():
        return  # nothing to mirror on either side
    inst_files = _hash_tree(inst) if inst.is_dir() else {}
    wrap_files = _hash_tree(wrap) if wrap.is_dir() else {}
    bad = sorted(r for r in set(inst_files) | set(wrap_files) if inst_files.get(r) != wrap_files.get(r))
    if bad:
        warn(f"plugins/{pack_name}: {what} mirror desync vs wrapper — {len(bad)} file(s): {cap(bad, 6)}")


def check_mirror_parity() -> None:
    """Mirror parity between the vscode/plugins/<p>/ wrapper and the plugin's
    own vscode instance (cascade wave 2). Three mirrors:

      1. role-set — the wrapper agent-name set (agents/ or
         com.github.copilot/agents/, stem compared case-insensitively with
         the '.agent' suffix stripped) equals the vscode instance's.
         A mismatch is an ERROR — the published wrapper must not offer or
         hide roles vs the installable instance (no current divergence);
      2. mcp-mirror — the wrapper mcp/** tree byte-identical (sha256) to the
         instance's vscode/mcp/** tree. WARN-only: the desync list is the
         deliberate pre-D2 mirror registry — the visible work queue the
         content executor drains when it syncs wrappers; structural sync is
         a deferred owner decision (generation model);
      3. skills-mirror — the same sha256 comparison for the skills/** trees
         (deploy surface vs installable instance), WARN-only on the same
         pre-D2 registry terms as the mcp mirror.

         Outside every gate: the skills correspondence between the plugin's
         own zcode and vscode instances (plugins/<p>/zcode/skills vs
         plugins/<p>/vscode/skills) — a deliberate pre-D2 risk, kept in
         sync manually; it is not sha-gated and does not appear in WARN
         output (unlike the wrapper mirrors above).

         Desync counts are never hardcoded in this docstring — they rot
         (cascade wave 4 finding); read the live list from the WARN output.

         Skipped with a warning when PyYAML is unavailable — the same
         degradation as the instance role-parity check (stem fallback alone
         is not safe evidence and must not pass silently)."""
    if yaml is None:
        warn("mirror parity skipped — PyYAML unavailable, name evidence unreliable")
        return
    plugins_base = ROOT / "plugins"
    if not plugins_base.is_dir():
        return
    for pack in sorted(plugins_base.iterdir()):
        if not pack.is_dir():
            continue
        wrap = ROOT / "vscode" / "plugins" / pack.name
        if not wrap.is_dir():
            continue
        inst_names = {n.lower() for n in agent_names(pack / "vscode" / "com.github.copilot" / "agents")}
        wrap_names = ({n.lower() for n in agent_names(wrap / "agents")}
                      | {n.lower() for n in agent_names(wrap / "com.github.copilot" / "agents")})
        if inst_names or wrap_names:
            only_i, only_w = sorted(inst_names - wrap_names), sorted(wrap_names - inst_names)
            if only_i or only_w:
                err(f"plugins/{pack.name}: wrapper role parity broken — wrapper only: {cap(only_w, 4)}; instance only: {cap(only_i, 4)}")
        _warn_tree_desync(pack.name, "mcp", pack / "vscode" / "mcp", wrap / "mcp")
        _warn_tree_desync(pack.name, "skills", pack / "vscode" / "skills", wrap / "skills")


# --------------------------------------------------------------------------
# HIM — Harness Integration Matrix (ADR-0002)
# --------------------------------------------------------------------------

HIM_KINDS = {"skills", "agents", "prompts", "rules", "hooks", "commands",
             "mcp", "plugins"}
HIM_SCOPES = {"user", "workspace"}
HIM_MUTABILITY = {"read_only", "writable"}
HIM_STATE_CLASS = {"vendor_state", "artifact_surface"}
HIM_VS_KIND = {"face_manifest", "stamp_header", "none"}
HIM_MANAGED_BY = {"integration", "plugin", "external", "user"}
HIM_STATUS = {"documented", "experimental", "deprecated", "undocumented"}
HIM_PATH_RE = re.compile(r"^(~/|<workspace>/|<settings>)")
HIM_DOTDOT_RE = re.compile(r"(^|/)\.\.(/|$)")
HIM_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HIM_URL_RE = re.compile(r"^https://")


def _him_check_path(path, where: str) -> None:
    """Schema-level path contract: template forms only, no absolute paths,
    no '..' segments (ADR-0002: the ban lives in the schema, not in habit)."""
    if not isinstance(path, str) or not path:
        err(f"him.json: {where}: path must be a non-empty string")
        return
    if path.startswith("/"):
        err(f"him.json: {where}: absolute path forbidden: {path}")
    if not HIM_PATH_RE.match(path):
        err(f"him.json: {where}: path must start with '~/', '<workspace>/' or "
            f"'<settings>': {path}")
    if HIM_DOTDOT_RE.search(path):
        err(f"him.json: {where}: '..' segment forbidden: {path}")


def _him_check_date(value, where: str) -> bool:
    if not isinstance(value, str) or not HIM_DATE_RE.match(value):
        err(f"him.json: {where}: expected ISO date YYYY-MM-DD, got {value!r}")
        return False
    return True


def _him_check_discovery(surface, hname: str, sidx: int) -> None:
    for didx, d in enumerate(surface.get("discovery", []) or []):
        where = f"harness {hname} surface #{sidx} discovery #{didx}"
        if not isinstance(d, dict):
            err(f"him.json: {where}: must be an object")
            continue
        _him_check_path(d.get("path"), where)
        for key in ("reader_face", "owner_face"):
            v = d.get(key)
            if not isinstance(v, str) or not v:
                err(f"him.json: {where}: '{key}' must be a non-empty string")
        p = d.get("precedence")
        if not isinstance(p, int) or isinstance(p, bool) or not (1 <= p <= 99):
            err(f"him.json: {where}: 'precedence' must be an integer 1..99, got {p!r}")


def check_him_schema_conformance(data: dict) -> None:
    """Structural conformance of him.json to him.schema.json (draft 2020-12
    subset the repo depends on — checked directly so the gate does not need
    a JSON Schema engine)."""
    if data.get("schema_version") is None:
        err("him.json: 'schema_version' missing")
    elif not isinstance(data["schema_version"], int) or isinstance(data["schema_version"], bool) \
            or data["schema_version"] < 1:
        err("him.json: 'schema_version' must be a monotonic integer >= 1")
    _him_check_date(data.get("revision"), "root 'revision'")
    harnesses = data.get("harnesses")
    if not isinstance(harnesses, dict) or not harnesses:
        err("him.json: 'harnesses' must be a non-empty object")
        return
    for hname, h in harnesses.items():
        if not re.match(r"^[a-z0-9][a-z0-9-]*$", hname):
            err(f"him.json: harness id {hname!r} must match ^[a-z0-9][a-z0-9-]*$")
        if not isinstance(h, dict):
            err(f"him.json: harness {hname}: must be an object")
            continue
        if not h.get("display_name"):
            err(f"him.json: harness {hname}: 'display_name' missing")
        _him_check_date(h.get("revision"), f"harness {hname} 'revision'")
        src = h.get("source")
        if not isinstance(src, dict) or not src.get("url"):
            err(f"him.json: harness {hname}: 'source.url' missing (official docs only)")
        else:
            if not HIM_URL_RE.match(str(src["url"])):
                err(f"him.json: harness {hname}: source url must be https:// official docs")
            _him_check_date(src.get("verified"), f"harness {hname} source 'verified'")
        surfaces = h.get("surfaces")
        if not isinstance(surfaces, list) or not surfaces:
            err(f"him.json: harness {hname}: 'surfaces' must be a non-empty array")
            continue
        for sidx, s in enumerate(surfaces):
            where = f"harness {hname} surface #{sidx}"
            if not isinstance(s, dict):
                err(f"him.json: {where}: must be an object")
                continue
            for key, allowed in (("kind", HIM_KINDS), ("scope", HIM_SCOPES),
                                 ("mutability", HIM_MUTABILITY),
                                 ("state_class", HIM_STATE_CLASS)):
                v = s.get(key)
                if v not in allowed:
                    err(f"him.json: {where}: '{key}' must be one of {sorted(allowed)}, got {v!r}")
            # additive 2026-12-18 (bathys docs enrichment, schema v2): optional
            # per-surface documentation status + citation.
            if "status" in s and s["status"] not in HIM_STATUS:
                err(f"him.json: {where}: 'status' must be one of {sorted(HIM_STATUS)}, "
                    f"got {s['status']!r}")
            if "source_url" in s and not (isinstance(s["source_url"], str)
                                          and HIM_URL_RE.match(s["source_url"])):
                err(f"him.json: {where}: 'source_url' must be an https:// URL when present")
            if s.get("status") == "deprecated" and not s.get("deprecation_note"):
                warn(f"him.json: {where}: status=deprecated without deprecation_note")
            _him_check_path(s.get("path"), where)
            own = s.get("ownership")
            if not isinstance(own, dict) or own.get("managed_by") not in HIM_MANAGED_BY:
                err(f"him.json: {where}: 'ownership.managed_by' must be one of "
                    f"{sorted(HIM_MANAGED_BY)}")
            vs_rule = s.get("version_source")
            if vs_rule is not None:
                if not isinstance(vs_rule, dict) or vs_rule.get("kind") not in HIM_VS_KIND:
                    err(f"him.json: {where}: version_source.kind must be one of "
                        f"{sorted(HIM_VS_KIND)}")
                else:
                    if vs_rule["kind"] == "face_manifest":
                        rp = vs_rule.get("path")
                        if not isinstance(rp, str) or not rp or rp.startswith("/"):
                            err(f"him.json: {where}: face_manifest version_source needs an "
                                f"artifact-relative 'path'")
                        elif (".." in rp.split("/")):
                            err(f"him.json: {where}: version_source.path must not contain "
                                f"'..': {rp}")
                    if vs_rule.get("key") is not None and not isinstance(vs_rule.get("key"), str):
                        err(f"him.json: {where}: version_source.key must be a string")
            for didx, dd in enumerate(s.get("discovery", []) or []):
                if isinstance(dd, dict) and "refresh_face" in dd:
                    rf = dd["refresh_face"]
                    if not isinstance(rf, str) or not rf:
                        err(f"him.json: {where} discovery #{didx}: refresh_face must be "
                            f"a non-empty string (Phase 1 REDIRECT-REFRESH)")
            _him_check_discovery(s, hname, sidx)
            if s.get("deprecated") is True and not s.get("deprecation_note"):
                warn(f"him.json: {where}: deprecated=true without deprecation_note")


def check_him_business_rules(data: dict) -> None:
    """Phase 0 acceptance rules (archcom contract §4): every dual-face
    surface marked; every duplicate attributed with path/reader_face/
    managed_by; identity keys unique."""
    harnesses = data.get("harnesses") or {}
    seen: dict = {}
    paths: dict = {}
    for hname, h in harnesses.items():
        for sidx, s in enumerate(h.get("surfaces", []) if isinstance(h, dict) else []):
            if not isinstance(s, dict):
                continue
            key = (hname, s.get("kind"), s.get("scope"), s.get("path"))
            if key in seen:
                err(f"him.json: duplicate surface {key} (#{seen[key]} and #{sidx})")
            seen[key] = sidx
            if s.get("path"):
                paths.setdefault(s.get("path"), []).append((hname, sidx, s))

    # owner amendment 2026-12-18: vendor_state is the closed list with
    # read_only FOREVER; artifact_surface is never read_only (healability
    # lives there, Phase 2). Enforced in BOTH directions.
    for hname, h in harnesses.items():
        for sidx, s in enumerate(h.get("surfaces", []) if isinstance(h, dict) else []):
            if not isinstance(s, dict):
                continue
            scls, mut = s.get("state_class"), s.get("mutability")
            if scls == "vendor_state" and mut != "read_only":
                err(f"him.json: harness {hname} surface #{sidx} ({s.get('path')}): "
                    f"state_class=vendor_state requires mutability=read_only forever "
                    f"(closed list, owner amendment)")
            if scls == "artifact_surface" and mut == "read_only":
                err(f"him.json: harness {hname} surface #{sidx} ({s.get('path')}): "
                    f"artifact_surface must not be read_only - read_only is exclusive "
                    f"to vendor_state (owner amendment)")

    # dual-face: a path declared by more than one harness must carry, across
    # the declaring surfaces, a discovery record per declaring harness id
    for path, decls in sorted(paths.items()):
        declaring = {h for h, _, _ in decls}
        if len(declaring) < 2:
            continue
        readers: set = set()
        for _, _, s in decls:
            for d in s.get("discovery", []) or []:
                if isinstance(d, dict) and d.get("reader_face"):
                    readers.add(d["reader_face"])
        missing = declaring - readers
        if missing:
            err(f"him.json: dual-face surface {path}: discovery records do not "
                f"cover reading harness(es) {sorted(missing)} (Phase 0 gate: "
                f"every dual-face surface marked)")


def check_him_monotonic_version(data: dict) -> None:
    """schema_version is monotonic: never decreases against origin/main."""
    new_v = data.get("schema_version")
    p = os.popen("git -C %s show origin/main:tools/him/him.json 2>/dev/null" % ROOT)
    old_raw = p.read()
    p.close()
    if not old_raw.strip():
        return  # first landing — nothing to compare against
    try:
        old_v = json.loads(old_raw).get("schema_version")
    except Exception:
        warn("him.json: origin/main copy unparseable — monotonicity not checked")
        return
    if isinstance(old_v, int) and isinstance(new_v, int) and new_v < old_v:
        err(f"him.json: schema_version went backwards: {old_v} -> {new_v} "
            f"(monotonic int, ADR-0002)")


def check_him_matrix() -> None:
    """HIM Phase 0 gate: the matrix document itself must be structurally
    valid (schema subset), dual-face-complete, and monotone in schema_version."""
    him = load_json(ROOT / "tools" / "him" / "him.json")
    schema = load_json(ROOT / "tools" / "him" / "him.schema.json")
    if him is None or schema is None:
        err("him.json/him.schema.json: HIM matrix must both exist and parse")
        return
    if schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
        err("him.schema.json: $schema must be draft 2020-12")
    check_him_schema_conformance(him)
    check_him_business_rules(him)
    check_him_monotonic_version(him)


def check_enrollment_catalog(marketplace: dict) -> None:
    """ADR-0010 catalog policy: EVERY marketplace plugin must carry an
    auto-train enrollment declaration — a row in tools/auto_train_state.json
    whose class agrees with the PLUGINS catalog in tools/auto_train.py. A
    plugin cannot merge without declaring its enrollment class (this is the
    cheap natural gate ADR-0010 §1 names; the catalog is imported, never
    re-typed, so state and code cannot silently diverge)."""
    state = load_json(ROOT / "tools" / "auto_train_state.json")
    if state is None:
        err("tools/auto_train_state.json: missing or invalid (ADR-0010 enrollment state)")
        return
    rows = state.get("plugins", {})
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "auto_train_catalog", ROOT / "tools" / "auto_train.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        catalog = {name: decl.get("class") for name, decl in mod.PLUGINS.items()}
    except Exception as exc:  # noqa: BLE001 — a broken catalog is a hard error
        err(f"tools/auto_train.py PLUGINS catalog not loadable: {exc}")
        return
    declared = {e.get("name") for e in marketplace.get("plugins", []) if e.get("name")}
    for name in sorted(declared):
        row = rows.get(name)
        if row is None:
            err(f"{name}: no auto-train enrollment row in tools/auto_train_state.json "
                f"(ADR-0010 §1 — declare a class before merge)")
            continue
        state_class = row.get("class")
        if state_class is None:
            err(f"{name}: state row lacks 'class' (ADR-0010 §1)")
        elif name not in catalog:
            err(f"{name}: declared in state but missing from tools/auto_train.py PLUGINS")
        elif state_class != catalog[name]:
            err(f"{name}: state class {state_class!r} != catalog class {catalog[name]!r} "
                f"(ADR-0010 §1 — catalog and state drifted)")
    for name in sorted(set(catalog) - declared):
        if name in rows:
            err(f"{name}: PLUGINS catalog entry with no marketplace plugin (stale declaration)")


def main() -> int:
    ci = os.environ.get("CI", "").strip().lower() in ("true", "1")
    if yaml is None:
        if ci:
            err("PyYAML not installed in the CI environment — strict frontmatter and parity checks cannot run (fail-closed)")
        else:
            print(DEGRADED_LINE)  # banner up front: the operator must see the degraded scope

    marketplace = load_json(ROOT / "marketplace.json")
    if marketplace is None:
        print("\n".join(errors))
        return 1
    if not marketplace.get("owner"):
        err("marketplace.json: 'owner' missing (VS Code root-probe requires it)")
    check_github_marketplace(marketplace)
    check_symlinks()
    check_mirror_parity()
    check_him_matrix()
    check_enrollment_catalog(marketplace)

    seen_names: set = set()
    for entry in marketplace.get("plugins", []):
        name = entry.get("name")
        if not name:
            err("marketplace.json: plugin entry without 'name'")
            continue
        if not entry_name_valid(name):
            # the expected source path is composed from this name — a forged
            # name ('../x') would turn the source check into a filesystem
            # existence oracle outside plugins/
            err(f"marketplace.json: {name!r}: entry name must be kebab-case ({KEBAB_RE.pattern})")
            continue
        if name in seen_names:
            err(f"marketplace.json: duplicate entry '{name}'")
        seen_names.add(name)
        entry_version = entry.get("version")
        if not entry_version:
            # the single report for the absent version — instance and wrapper
            # comparisons below stay out of version parity for this entry so
            # the root cause does not cascade into 'version None != X' pairs
            err(f"marketplace.json: {name}: entry has no 'version'")
        has_version = bool(entry_version)
        src = entry.get("source", "")
        expected = f"./plugins/{name}/zcode"
        check_neutral(entry, f"marketplace.json[{name}]")
        if src != expected:
            # one aggregated verdict — '..' and absolute forms are reasons
            # inside the same single report, not separate defects
            why = []
            if ".." in Path(src).parts:
                why.append("must not contain '..'")
            if Path(src).is_absolute():
                why.append("must be a relative path")
            why.append(f"must be exactly '{expected}'")
            err(f"marketplace.json: {name}: source '{src}': " + "; ".join(why))
            continue  # never walk a forged source — rglob over ROOT/src is attacker-controlled surface
        source = ROOT / src.removeprefix("./")
        if not source.is_dir():
            err(f"marketplace.json: {name}: source '{src}' does not exist")
            continue
        zdir, vdir = source, source.parent / "vscode"
        for label, inst, rel in (
            ("zcode instance", zdir, ".zcode-plugin/plugin.json"),
            ("vscode instance", vdir, "plugin.json"),
        ):
            p = inst / rel
            if not p.exists():
                continue  # missing manifest is reported by check_instance_layout
            d = load_json(p)
            ver = d.get("version") if d else None
            if not ver:
                err(f"{name}: {label} manifest ({rel}) has no version field")
            elif has_version and ver != entry_version:
                err(f"{name}: marketplace.json version {entry.get('version')} != {label} version {ver}")
        wrap = ROOT / "vscode" / "plugins" / name
        if wrap.is_dir():
            wv = instance_version(wrap, zcode=False)
            if has_version and wv and wv != entry_version:
                err(f"{name}: vscode wrapper version {wv} != marketplace.json {entry.get('version')}")
        # pi / hermes channel versions join the same parity rule (owner
        # revision 15.12: version = the hub plugin version, npm form)
        for channel, manifest_rel, label in (
            ("pi", "pi/package.json", "pi instance package.json"),
            ("hermes", "hermes/plugin.json", "hermes instance plugin.json"),
            ("qwen", "qwen/qwen-extension.json", "qwen instance qwen-extension.json"),
        ):
            manifest = source.parent / channel / manifest_rel.rsplit("/", 1)[-1]
            if not manifest.is_file():
                continue  # the channel is optional per plugin
            d = load_json(manifest)
            ver = d.get("version") if d else None
            if not ver:
                err(f"{name}: {label} has no version field")
            elif has_version and ver != entry_version:
                err(f"{name}: marketplace.json version {entry.get('version')} != {label} version {ver}")

    # legacy wrappers keep their own validation
    wrap_base = ROOT / "vscode" / "plugins"
    if wrap_base.is_dir():
        check_scripts_eol(ROOT)
    for pack in sorted(wrap_base.iterdir()):
            if not pack.is_dir():
                continue
            for md in pack.rglob("*.md"):
                check_frontmatter(md)
            for agent in (pack / "agents").glob("*.md") if (pack / "agents").is_dir() else []:
                check_agent_keys(agent, "vscode")
            # P3 grammar lint over every wrapper mirror carrying .agent.md
            # (com.github.copilot/agents/ and any other position)
            for agent_md in sorted(pack.rglob("*.agent.md")):
                check_vscode_tools_grammar(agent_md, pack.name)
            d = load_json(pack / "plugin.json") if (pack / "plugin.json").exists() else None
            if d:
                check_neutral(d, f"vscode/plugins/{pack.name}")
            if not (pack / "plugin.json").is_file():
                err(f"vscode/plugins/{pack.name}: wrapper dir exists but plugin.json is missing")
            elif not (d or {}).get("version"):
                err(f"vscode/plugins/{pack.name}: wrapper plugin.json has no version field (wrapper is load-bearing)")
            # launch-path gate over the wrapper's own manifests:
            # ${PLUGIN_ROOT} resolves to the wrapper directory there
            check_launch_paths(pack / "plugin.json", pack, TOKEN_PLUGIN_ROOT)
            check_mcp_manifest(pack / "mcp.json", forbid_commands_dir=False, token=TOKEN_PLUGIN_ROOT)

    # instance walk
    plugins_base = ROOT / "plugins"
    for pack in sorted(plugins_base.iterdir()):
        if not pack.is_dir():
            continue
        check_instance_layout(pack)
        check_mcp_command_portability(pack)
        check_launcher_os_aware(pack)
        check_launcher_exec_bits(pack)
        for inst_name in KNOWN_CHANNELS:
            inst = pack / inst_name
            if not inst.is_dir():
                continue
            for md in inst.rglob("*.md"):
                check_frontmatter(md)
            for manifest in list(inst.glob("plugin.json")) + list(inst.glob(".zcode-plugin/plugin.json")) + list(inst.glob("qwen-extension.json")):
                d = load_json(manifest)
                if d:
                    check_neutral(d, f"plugins/{pack.name}/{inst_name}")
                    if inst_name in ("vscode", "hermes"):
                        check_root_manifest(manifest)
            check_skill_names(inst)
            if inst_name == "zcode":
                check_launch_paths(inst / ".zcode-plugin" / "plugin.json", inst, TOKEN_ZCODE_INSTANCE)
                check_mcp_manifest(inst / "mcp.json", forbid_commands_dir=False, token=None)
                check_zcode_purity(inst)
                check_zcode_commands(inst)
                check_zcode_composition(inst)
                check_cross_channel_references(inst / ".zcode-plugin" / "plugin.json", pack.name, inst_name)
                check_cross_channel_references(inst / "mcp.json", pack.name, inst_name)
            elif inst_name == "vscode":
                check_launch_paths(inst / "plugin.json", inst, TOKEN_PLUGIN_ROOT)
                check_mcp_manifest(inst / "mcp.json", forbid_commands_dir=True, token=None)
                check_vscode_purity(inst, pack.name)
                check_cross_channel_references(inst / "plugin.json", pack.name, inst_name)
                check_cross_channel_references(inst / "mcp.json", pack.name, inst_name)
            elif inst_name == "pi":
                check_pi_package(pack)
                check_pi_agents_grammar(inst)
                pi_mcp = inst / "mcp.json"
                check_pi_reference_mcp(pi_mcp, inst)
                check_mcp_json_secrets(pi_mcp)
                check_cross_channel_references(inst / "package.json", pack.name, inst_name)
                check_cross_channel_references(pi_mcp, pack.name, inst_name)
            elif inst_name == "hermes":
                hermes_mcp = inst / "mcp.json"
                check_portable_mcp_manifest(hermes_mcp, inst)
                check_mcp_json_secrets(hermes_mcp)
                check_cross_channel_references(inst / "plugin.json", pack.name, inst_name)
                check_cross_channel_references(hermes_mcp, pack.name, inst_name)
            elif inst_name == "qwen":
                qman = inst / "qwen-extension.json"
                check_qwen_manifest(inst, pack)
                check_channel_launch_paths(
                    qman, inst, token=TOKEN_QWEN_INSTANCE,
                    env_re=QWEN_ENV_PASSTHROUGH_RE,
                    env_desc="whole-value $NAME passthrough (qwen settings form)",
                )
                check_mcp_json_secrets(qman, allow_bang=False, extra_passthrough_re=QWEN_ENV_PASSTHROUGH_RE)
                check_qwen_agents_grammar(inst)
                check_cross_channel_references(qman, pack.name, inst_name)
        # role parity between instances
        znames = agent_names(pack / "zcode" / "agents")
        vnames = agent_names(pack / "vscode" / "com.github.copilot" / "agents")
        if yaml is None:
            warn(f"plugins/{pack.name}: role parity skipped — PyYAML unavailable, name evidence unreliable")
        elif not znames and not vnames:
            pass  # plugin legitimately ships no agents on either side
        elif not znames or not vnames:
            err(f"plugins/{pack.name}: role parity broken — agents exist on exactly one side (zcode: {len(znames)}, vscode: {len(vnames)})")
        elif znames != vnames:
            only_z, only_v = sorted(znames - vnames), sorted(vnames - znames)
            err(f"plugins/{pack.name}: role parity broken — only zcode: {cap(only_z, 4)}; only vscode: {cap(only_v, 4)}")

    flush_vscode_grammar_warnings()

    for w in warnings:
        print(f"WARN: {w}")
    if errors:
        print(f"\nFAIL: {len(errors)} error(s)")
        for e in errors:
            print(f"  - {e}")
        return 1
    if yaml is None:
        # never claim "all checks passed" from a degraded run
        print(f"{DEGRADED_LINE} — run completed without strict checks")
        return 0
    ok_line = "OK: instances, manifests, channels, grammar purity, parity, neutrality — all checks passed"
    if warnings:
        print(f"{ok_line} ({len(warnings)} warning(s))")
    else:
        print(ok_line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
