#!/usr/bin/env python3
"""Parity-file version bump for agent-plugins hub plugins (D10).

    python3 tools/version_bump.py <plugin> <new-version> [--root DIR]

Reads the OLD version from the payload manifest
`plugins/<plugin>/vscode/plugin.json` first, then updates the plugin's version
across ALL its parity files:

  - plugins/<plugin>/vscode/plugin.json                    (required)
  - plugins/<plugin>/zcode/.zcode-plugin/plugin.json       (if exists)
  - wrapper mirror vscode/plugins/<plugin>/plugin.json     (if exists)
  - plugin entry in root marketplace.json                  (required)
  - plugin entry in .github/plugin/marketplace.json        (required;
    metadata.version is NEVER touched)
  - channel manifests under plugins/<plugin>/{pi,hermes,qwen}/
    (globbed; only files containing the OLD version string are updated)

Replaces exactly the `"version": "<old>"` strings — nothing else (descriptions,
URLs and other incidental occurrences of the version substring are preserved).
Every replacement is asserted; a listed file that exists but lacks the old
version fails loudly (exit 1) instead of silently drifting out of parity.
Prints a per-file table. Exit 0 on success (including the no-op case when the
plugin is already at <new-version>), 1 on loud failure.

    --self-test   temp-dir fixture suite: bump, idempotency, missing-file and
                  stale-file loud failure, metadata.version untouched,
                  marketplace entry scoping (a decoy entry sharing the old
                  version must not change).

The workflow's auto-PR path (see tools/upstream_currency.py AUTO_LABEL_BUMP)
runs this tool on a branch for the sculta plugin only — content syncs for the
other plugins remain release-train work per the SEAM / manual discipline.
"""

import argparse
import glob
import json
import os
import re
import sys
import tempfile

CHANNEL_DIRS = ("pi", "hermes", "qwen")
EXIT_OK = 0
EXIT_FAILURE = 1


class BumpError(Exception):
    """Loud parity failure — message goes to stderr, exit 1."""


# ---------------------------------------------------------------------------
# String-aware JSON scanning helpers
# ---------------------------------------------------------------------------


def _skip_string(text, index):
    """text[index] == '\"'; return the index just past the closing quote."""
    index += 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == '"':
            return index + 1
        index += 1
    raise BumpError("unterminated JSON string while scanning")


def _matching_brace(text, start):
    """text[start] == '{'; return the index of its matching '}' (string-aware)."""
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char == '"':
            index = _skip_string(text, index)
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    raise BumpError("unbalanced braces while scanning")


def _enclosing_object_start(text, position):
    """Walk back from `position` to the '{' that opens the current object.

    Returns None when something other than whitespace precedes the position
    inside the same line context (i.e. the token is not directly after an
    object's opening brace region).
    """
    cursor = position - 1
    while cursor >= 0 and text[cursor] in " \t\r\n":
        cursor -= 1
    if cursor >= 0 and text[cursor] == "{":
        return cursor
    return None


def find_plugin_entry_span(text, plugin):
    """Locate the marketplace plugin object for `plugin`.

    Returns (start, end) covering the whole `{ ... }` object, or None when the
    plugin has no entry. Tolerates braces inside description strings.
    """
    needle = f'"name": "{plugin}"'
    position = 0
    while True:
        hit = text.find(needle, position)
        if hit == -1:
            return None
        brace = _enclosing_object_start(text, hit)
        if brace is not None:
            end = _matching_brace(text, brace)
            return brace, end + 1
        position = hit + len(needle)


def version_field_pattern(old_version):
    """Regex matching exactly the version-field string for `old_version`."""
    return re.compile(r'"version"(\s*:\s*)"%s"' % re.escape(old_version))


def replace_version_fields(text, old_version, new_version, scope=None):
    """Replace `"version": "<old>"` -> `"version": "<new>"` in text.

    scope: optional (start, end) restricting replacement to that slice
    (used for marketplace plugin entries). Returns (new_text, count).
    """
    pattern = version_field_pattern(old_version)

    def _sub(match):
        return '"version"%s"%s"' % (match.group(1), new_version)

    if scope is None:
        return pattern.subn(_sub, text)
    start, end = scope
    segment = text[start:end]
    new_segment, count = pattern.subn(_sub, segment)
    return text[:start] + new_segment + text[end:], count


# ---------------------------------------------------------------------------
# Bump engine
# ---------------------------------------------------------------------------


def read_payload_version(root, plugin):
    """Read the old version from the payload manifest (loud failure if absent)."""
    payload = os.path.join(root, "plugins", plugin, "vscode", "plugin.json")
    if not os.path.isfile(payload):
        raise BumpError(
            f"payload manifest not found: {payload} — cannot determine the old "
            f"version for plugin '{plugin}' (run from the repo root or pass --root)"
        )
    try:
        with open(payload, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise BumpError(f"cannot parse payload manifest {payload}: {exc}")
    version = data.get("version")
    if not version:
        raise BumpError(f"payload manifest {payload} has no top-level version field")
    return version


def collect_parity_files(root, plugin, old_version):
    """Enumerate the parity files to update (relative path, kind).

    Fixed candidates: payload, zcode payload, wrapper mirror, two marketplaces.
    Channel manifests (pi/hermes/qwen) are globbed per plugin; a channel JSON
    file is selected when it contains the old version as a version field, and
    a file that contains the old version string WITHOUT a version field is a
    parity anomaly -> loud error.
    """
    files = []
    fixed = [
        (os.path.join("plugins", plugin, "vscode", "plugin.json"), "manifest", True),
        (
            os.path.join("plugins", plugin, "zcode", ".zcode-plugin", "plugin.json"),
            "manifest",
            False,
        ),
        (os.path.join("vscode", "plugins", plugin, "plugin.json"), "manifest", False),
        ("marketplace.json", "marketplace", True),
        (os.path.join(".github", "plugin", "marketplace.json"), "marketplace", True),
    ]
    for rel, kind, required in fixed:
        full = os.path.join(root, rel)
        if os.path.isfile(full):
            files.append((rel, kind, full))
        elif required:
            raise BumpError(f"required parity file missing: {full}")

    for channel in CHANNEL_DIRS:
        for full in sorted(
            glob.glob(os.path.join(root, "plugins", plugin, channel, "*.json"))
        ):
            rel = os.path.relpath(full, root)
            with open(full, "r", encoding="utf-8") as handle:
                text = handle.read()
            has_field = bool(version_field_pattern(old_version).search(text))
            has_bare = old_version in text
            if has_field:
                files.append((rel, "manifest", full))
            elif has_bare:
                raise BumpError(
                    f"parity anomaly: {rel} contains the old version string "
                    f"'{old_version}' but no version field — inspect manually"
                )
    return files


def _compute_marketplace(root, rel, plugin, old_version, new_version):
    """Compute the entry-scoped replacement for a marketplace file (no write)."""
    full = os.path.join(root, rel)
    with open(full, "r", encoding="utf-8") as handle:
        text = handle.read()
    try:
        metadata_before = json.loads(text).get("metadata", {}).get("version")
    except json.JSONDecodeError as exc:
        raise BumpError(f"cannot parse marketplace {full}: {exc}")

    span = find_plugin_entry_span(text, plugin)
    if span is None:
        raise BumpError(
            f"parity break: no plugin entry for '{plugin}' in {rel} — refusing "
            f"to bump a marketplace that does not list the plugin"
        )
    new_text, count = replace_version_fields(text, old_version, new_version, scope=span)
    if count == 0:
        entry = json.loads(text[span[0] : span[1]])
        raise BumpError(
            f"parity break: entry '{plugin}' in {rel} carries version "
            f"'{entry.get('version')}', expected '{old_version}' — sync the "
            f"parity files before bumping"
        )
    metadata_after = json.loads(new_text).get("metadata", {}).get("version")
    if metadata_before != metadata_after:
        raise BumpError(
            f"guard trip: metadata.version would change in {rel} "
            f"({metadata_before!r} -> {metadata_after!r}) — aborting, nothing written"
        )
    return new_text, count, metadata_after


def _compute_manifest(full, rel, old_version, new_version):
    """Compute the version-field replacement for a manifest file (no write)."""
    with open(full, "r", encoding="utf-8") as handle:
        text = handle.read()
    new_text, count = replace_version_fields(text, old_version, new_version)
    if count == 0:
        raise BumpError(
            f"parity break: {rel} exists but lacks the old version "
            f"'{old_version}' — sync the parity files before bumping"
        )
    return new_text, count, None


def bump(root, plugin, new_version):
    """Run the bump. Returns the table rows for printing.

    Atomic: every parity file is computed and validated in memory first; the
    write phase starts only after all files passed — a loud failure leaves the
    tree untouched. Raises BumpError on loud failures; returns None when the
    plugin is already at <new-version> (idempotent no-op).
    """
    old_version = read_payload_version(root, plugin)
    if old_version == new_version:
        return None
    files = collect_parity_files(root, plugin, old_version)
    computed = []
    for rel, kind, full in files:
        if kind == "marketplace":
            new_text, count, metadata_after = _compute_marketplace(
                root, rel, plugin, old_version, new_version
            )
            computed.append((rel, f"entry: {plugin}", full, new_text, count, metadata_after))
        else:
            new_text, count, _ = _compute_manifest(full, rel, old_version, new_version)
            computed.append((rel, "manifest", full, new_text, count, None))

    rows = []
    for rel, scope, full, new_text, count, metadata_after in computed:
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(new_text)
        rows.append((rel, scope, old_version, new_version, count))
        if metadata_after is not None:
            rows.append((rel, "guard: metadata.version", "-", "-", metadata_after))
    return rows


def print_table(rows):
    header = (
        f"{'status':<6} {'file':<52} {'scope':<24} {'change':<24} {'repl':>4}"
    )
    print(header)
    print("-" * len(header))
    for rel, scope, old, new, count in rows:
        if scope.startswith("guard:"):
            # guard row: count carries the unchanged metadata.version value
            change, status, repl = f"stays {count}", "ok", "-"
        else:
            change, status, repl = f"{old} -> {new}", "ok", count
        print(f"{status:<6} {rel:<52} {scope:<24} {change:<24} {str(repl):>4}")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="version_bump.py",
        description="Parity-file version bump for agent-plugins hub plugins (D10).",
    )
    parser.add_argument("plugin", nargs="?", help="hub plugin name")
    parser.add_argument("new_version", nargs="?", help="new version string")
    parser.add_argument(
        "--root", default=".", help="repo root (default: current directory)"
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the temp-dir fixture test suite",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    if not args.plugin or not args.new_version:
        parser.error("usage: version_bump.py <plugin> <new-version>")

    try:
        rows = bump(args.root, args.plugin, args.new_version)
    except BumpError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_FAILURE

    if rows is None:
        old = read_payload_version(args.root, args.plugin)
        print(f"no-op: {args.plugin} already at version {old} — nothing to change")
        return EXIT_OK

    print_table(rows)
    print(f"\nbumped {args.plugin} to {args.new_version} across {len(rows)} rows")
    return EXIT_OK


# ---------------------------------------------------------------------------
# Self-test (temp-dir fixtures)
# ---------------------------------------------------------------------------

FIXTURE_PLUGIN = "testp"
FIXTURE_OLD = "1.2.3"
FIXTURE_NEW = "2.0.0"
FIXTURE_DESCRIPTION = "Fixture plugin used only by the version_bump self-test."

PAYLOAD_MANIFEST = {
    "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
    "name": FIXTURE_PLUGIN,
    "version": FIXTURE_OLD,
    "description": FIXTURE_DESCRIPTION,
    "author": {"name": "Korrnals"},
}


def _write_fixture(root, with_payload=True, mirror_version=None):
    """Create a parity tree fixture under `root` (returns nothing)."""
    def write(rel, text):
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    payload = dict(PAYLOAD_MANIFEST)
    if not with_payload:
        return
    write(
        f"plugins/{FIXTURE_PLUGIN}/vscode/plugin.json",
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
    )
    write(
        f"plugins/{FIXTURE_PLUGIN}/zcode/.zcode-plugin/plugin.json",
        json.dumps(
            {"name": FIXTURE_PLUGIN, "version": FIXTURE_OLD, "description": FIXTURE_DESCRIPTION},
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
    )
    write(
        f"vscode/plugins/{FIXTURE_PLUGIN}/plugin.json",
        json.dumps(
            {"name": FIXTURE_PLUGIN, "version": mirror_version or FIXTURE_OLD},
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
    )
    # channel manifests; pi/mcp.json carries a bare versionless file that must
    # be skipped by the glob selection
    write(
        f"plugins/{FIXTURE_PLUGIN}/pi/package.json",
        json.dumps(
            {"name": f"@korrnals/{FIXTURE_PLUGIN}", "version": FIXTURE_OLD},
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
    )
    write(
        f"plugins/{FIXTURE_PLUGIN}/pi/mcp.json",
        json.dumps({"mcpServers": {"x": {"command": "echo"}}}, indent=2) + "\n",
    )
    write(
        f"plugins/{FIXTURE_PLUGIN}/hermes/plugin.json",
        json.dumps({"name": FIXTURE_PLUGIN, "version": FIXTURE_OLD}, indent=2) + "\n",
    )
    write(
        f"plugins/{FIXTURE_PLUGIN}/qwen/qwen-extension.json",
        json.dumps({"name": FIXTURE_PLUGIN, "version": FIXTURE_OLD}, indent=2) + "\n",
    )
    # root marketplace: two entries sharing the OLD version — entry scoping
    # must touch only the fixture plugin
    write(
        "marketplace.json",
        json.dumps(
            {
                "name": "agent-plugins",
                "plugins": [
                    {"name": "decoy", "version": FIXTURE_OLD, "description": "decoy"},
                    {
                        "name": FIXTURE_PLUGIN,
                        "version": FIXTURE_OLD,
                        "description": FIXTURE_DESCRIPTION,
                    },
                ],
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
    )
    # gh marketplace: metadata.version EQUALS the old version — the guard must
    # keep it untouched through the bump
    write(
        os.path.join(".github", "plugin", "marketplace.json"),
        json.dumps(
            {
                "name": "agent-plugins",
                "metadata": {"version": FIXTURE_OLD, "pluginRoot": "./vscode/plugins"},
                "plugins": [
                    {"name": "decoy", "source": "decoy", "version": FIXTURE_OLD},
                    {
                        "name": FIXTURE_PLUGIN,
                        "source": FIXTURE_PLUGIN,
                        "version": FIXTURE_OLD,
                    },
                ],
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
    )


def _read(root, rel):
    with open(os.path.join(root, rel), "r", encoding="utf-8") as handle:
        return handle.read()


def run_self_test():
    """Fixture suite in a temp dir: bump, idempotency, loud failures, guard."""
    import io
    from contextlib import redirect_stderr, redirect_stdout

    failures = []
    checks = 0

    def check(label, condition, detail=""):
        nonlocal checks
        checks += 1
        if condition:
            print(f"PASS {label}")
        else:
            print(f"FAIL {label}" + (f" — {detail}" if detail else ""))
            failures.append(label)

    def run_bump(root, plugin, version):
        out_buffer, err_buffer = io.StringIO(), io.StringIO()
        with redirect_stdout(out_buffer), redirect_stderr(err_buffer):
            code = main([plugin, version, "--root", root])
        return code, out_buffer.getvalue() + err_buffer.getvalue()

    def all_parity_at(root, version):
        expected = [
            f"plugins/{FIXTURE_PLUGIN}/vscode/plugin.json",
            f"plugins/{FIXTURE_PLUGIN}/zcode/.zcode-plugin/plugin.json",
            f"vscode/plugins/{FIXTURE_PLUGIN}/plugin.json",
            f"plugins/{FIXTURE_PLUGIN}/pi/package.json",
            f"plugins/{FIXTURE_PLUGIN}/hermes/plugin.json",
            f"plugins/{FIXTURE_PLUGIN}/qwen/qwen-extension.json",
        ]
        return all(
            f'"version": "{version}"' in _read(root, rel) for rel in expected
        )

    with tempfile.TemporaryDirectory() as root:
        _write_fixture(root)
        code, out = run_bump(root, FIXTURE_PLUGIN, FIXTURE_NEW)

        # --- 1. bump --------------------------------------------------------
        check("bump exit 0", code == EXIT_OK, f"got {code}; output:\n{out}")
        check(
            "all parity manifests at new version",
            all_parity_at(root, FIXTURE_NEW),
        )
        gh_market = _read(root, os.path.join(".github", "plugin", "marketplace.json"))
        root_market = _read(root, "marketplace.json")
        check(
            "marketplace entries updated",
            f'"name": "{FIXTURE_PLUGIN}"' in gh_market
            and f'"version": "{FIXTURE_NEW}"' in gh_market
            and f'"version": "{FIXTURE_NEW}"' in root_market,
        )
        check(
            "decoy entry with the same old version untouched (root)",
            f'"name": "decoy",\n      "version": "{FIXTURE_OLD}"' in root_market,
        )
        check(
            "decoy entry untouched (gh marketplace)",
            f'"name": "decoy",\n      "source": "decoy",\n      "version": "{FIXTURE_OLD}"'
            in gh_market,
        )
        check(
            "metadata.version untouched (guard)",
            f'"version": "{FIXTURE_OLD}",\n    "pluginRoot"' in gh_market,
            f"gh marketplace after bump:\n{gh_market}",
        )
        check(
            "versionless channel file skipped (pi/mcp.json unchanged)",
            '"command": "echo"' in _read(root, f"plugins/{FIXTURE_PLUGIN}/pi/mcp.json"),
        )
        check(
            "per-file table printed",
            "plugins/testp/vscode/plugin.json" in out and "guard: metadata.version" in out,
            f"output:\n{out}",
        )
        check(
            "no residual old version fields in fixture plugin files",
            not any(
                f'"version": "{FIXTURE_OLD}"'
                in _read(root, rel)
                for rel in [
                    f"plugins/{FIXTURE_PLUGIN}/vscode/plugin.json",
                    f"plugins/{FIXTURE_PLUGIN}/hermes/plugin.json",
                ]
            ),
        )
        snapshot = {
            rel: _read(root, rel)
            for rel in [
                f"plugins/{FIXTURE_PLUGIN}/vscode/plugin.json",
                "marketplace.json",
                os.path.join(".github", "plugin", "marketplace.json"),
            ]
        }

        # --- 2. idempotency (same command is a byte-identical no-op) --------
        code, out = run_bump(root, FIXTURE_PLUGIN, FIXTURE_NEW)
        check("re-run exit 0", code == EXIT_OK, f"got {code}; output:\n{out}")
        check(
            "re-run is a no-op ('already at' message)",
            "already at version" in out and "no-op" in out,
            f"output:\n{out}",
        )
        check(
            "re-run left files byte-identical",
            all(_read(root, rel) == text for rel, text in snapshot.items()),
        )

    # --- 3. missing payload manifest -> loud failure ------------------------
    with tempfile.TemporaryDirectory() as root:
        code, out = run_bump(root, FIXTURE_PLUGIN, FIXTURE_NEW)
        check(
            "missing payload manifest fails loudly (exit 1)",
            code == EXIT_FAILURE and "payload manifest not found" in out,
            f"got {code}; stderr+stdout:\n{out}",
        )

    # --- 4. stale mirror (exists, lacks old version) -> loud failure ---------
    with tempfile.TemporaryDirectory() as root:
        _write_fixture(root, mirror_version="9.9.9")
        code, out = run_bump(root, FIXTURE_PLUGIN, FIXTURE_NEW)
        check(
            "stale parity file fails loudly (exit 1)",
            code == EXIT_FAILURE and "lacks the old version" in out,
            f"got {code}; output:\n{out}",
        )
        check(
            "stale-failure wrote nothing (payload unchanged)",
            f'"version": "{FIXTURE_OLD}"' in _read(
                root, f"plugins/{FIXTURE_PLUGIN}/vscode/plugin.json"
            ),
        )

    # --- 5. bumping to a third version re-reads the payload ------------------
    with tempfile.TemporaryDirectory() as root:
        _write_fixture(root)
        code, _ = run_bump(root, FIXTURE_PLUGIN, FIXTURE_NEW)
        code2, out2 = run_bump(root, FIXTURE_PLUGIN, "3.1.4")
        check(
            "second bump reads the (new) payload version",
            code == EXIT_OK
            and code2 == EXIT_OK
            and all_parity_at(root, "3.1.4"),
            f"got {code}/{code2}; output:\n{out2}",
        )
        check(
            "metadata.version guard still holds after chained bump",
            '"version": "1.2.3"' in _read(
                root, os.path.join(".github", "plugin", "marketplace.json")
            ),
        )

    print()
    if failures:
        print(
            f"SELF-TEST FAILED: {len(failures)} of {checks} checks failed: "
            f"{failures}"
        )
        return EXIT_FAILURE
    print(f"SELF-TEST ALL-PASS ({checks} checks)")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
