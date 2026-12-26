#!/usr/bin/env python3
"""Upstream currency audit for the agent-plugins hub (D10).

Compares live upstream latest versions (npm registry / PyPI / GitHub releases)
against the hub marketplace versions and reports drift.

Modes:
    audit              audit every hub plugin (default)
    check <plugin>     audit a single hub plugin
    --json             machine-readable output (compose with audit/check)
    --self-test        fixture suite with mocked fetchers (no network)

Exit codes:
    0   no drift
    2   drift detected (upstream strictly newer than hub)
    3   uncertain (network error / no release / unmapped plugin) — never
        report a plugin as up-to-date when its source could not be read
    1   usage / tooling error

Drift wins over uncertainty in the exit code (drift is the actionable signal);
uncertain rows remain visible in the table and JSON.

Sources (stdlib urllib only):
    npm     https://registry.npmjs.org/<pkg>/latest
    PyPI    https://pypi.org/pypi/<pkg>/json
    GitHub  https://api.github.com/repos/<repo>/releases/latest

GitHub API calls honor a GH_TOKEN / GITHUB_TOKEN env var (Authorization:
Bearer header) to avoid unauthenticated rate limits; the token value is never
printed.

google-workspace is skipped by design: Google's remote MCP servers are
always-latest, there is no versionable upstream release to compare against.

AUTO_LABEL_BUMP is the allowlist of plugins eligible for the workflow's
automatic label-only PR path (sculta: unpinned-npx engine, so bumping the
version labels is safe without a content sync). Content syncs for every other
plugin remain release-train work per the SEAM / manual discipline.
"""

import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

AUTO_LABEL_BUMP = {"sculta"}  # label-only auto-PR allowlist (see module docstring)

# hub plugin name -> (source kind, package / repo identifier)
UPSTREAM_SOURCES = {
    "vesma": ("npm", "@vesmaro/vesma"),
    "sculta": ("npm", "sculta-3d"),
    "jira-tempo-mcp": ("pypi", "jira-tempo-mcp"),
    "gcw": ("github", "vesmaro/GCW"),
    "bathys": ("github", "Korrnals/bathys"),
    "a2a-orchestrator": ("github", "Korrnals/a2a-orchestrator"),
}

# hub plugin name -> why it is not audited
SKIPPED_PLUGINS = {
    "google-workspace": "Google remote MCP is always-latest by design",
}

RETRY_DELAY_SECONDS = 10.0  # one retry after 10s per source
USER_AGENT = "Korrnals-agent-plugins-currency-audit"

STATUS_UP_TO_DATE = "up-to-date"
STATUS_DRIFT = "drift"
STATUS_HUB_AHEAD = "hub-ahead"
STATUS_SKIPPED = "skipped"
STATUS_NETWORK_ERROR = "network-error"
STATUS_NO_RELEASE = "no-release"
STATUS_UNMAPPED = "unmapped"

# statuses that make the audit result uncertain (never actionable as current)
UNCERTAIN_STATUSES = {STATUS_NETWORK_ERROR, STATUS_NO_RELEASE, STATUS_UNMAPPED}

EXIT_OK = 0
EXIT_USAGE = 1
EXIT_DRIFT = 2
EXIT_UNCERTAIN = 3

# ---------------------------------------------------------------------------


def load_hub_versions(root):
    """Read hub plugin versions from <root>/marketplace.json.

    Returns {plugin: version}. Raises SystemExit with a loud message if the
    marketplace is missing or malformed — the hub marketplace is the only
    source of truth for hub-side versions.
    """
    path = os.path.join(root, "marketplace.json")
    if not os.path.isfile(path):
        raise SystemExit(
            f"error: hub marketplace not found at {path} — run from the repo root "
            f"or pass --root"
        )
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"error: cannot parse {path}: {exc}")
    versions = {}
    for entry in data.get("plugins", []):
        name = entry.get("name")
        version = entry.get("version")
        if not name or not version:
            raise SystemExit(
                f"error: marketplace entry missing name/version in {path}: {entry!r}"
            )
        versions[name] = version
    if not versions:
        raise SystemExit(f"error: no plugin entries found in {path}")
    return versions


# ---------------------------------------------------------------------------
# Version comparison (best-effort semver)
# ---------------------------------------------------------------------------


def _component_key(component):
    """Key one dotted component as (numeric-prefix, plain-flag, suffix).

    A plain numeric component (\"11\") keys as (11, 1, \"\"); a pre-release-ish
    suffix (\"3-beta.1\") keys as (3, 0, \"-beta.1\") so that the plain release
    sorts above its pre-release, matching semver's intent. Best-effort only —
    real sources ship plain numeric versions.
    """
    match = re.match(r"^(\d+)(.*)$", component)
    if match:
        return (int(match.group(1)), 1 if match.group(2) == "" else 0, match.group(2))
    return (0, 0, component)


def parse_version(text):
    """Parse a version string (leading v/V stripped) into a comparable tuple."""
    cleaned = (text or "").strip()
    if cleaned[:1] in ("v", "V"):
        cleaned = cleaned[1:]
    parts = cleaned.split(".")
    return tuple(_component_key(part) for part in parts)


def _padded(a, b):
    """Zero-pad the shorter version tuple so lengths match."""
    filler = (0, 1, "")  # a plain zero component
    width = max(len(a), len(b))
    return (
        tuple(list(a) + [filler] * (width - len(a))),
        tuple(list(b) + [filler] * (width - len(b))),
    )


def is_newer(upstream, hub):
    """True when `upstream` is strictly newer semver than `hub`."""
    left, right = _padded(parse_version(upstream), parse_version(hub))
    return left > right


# ---------------------------------------------------------------------------
# HTTP fetch layer
# ---------------------------------------------------------------------------


def _github_auth_header():
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}


def _http_get_json_raw(url):
    """Single HTTP GET attempt (no retry) -> parsed JSON. Raises on failure."""
    headers = {"User-Agent": USER_AGENT}
    if "api.github.com" in url:
        headers.update(_github_auth_header())
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def _http_get_json(url, source_label):
    """GET a JSON document with one retry after RETRY_DELAY_SECONDS.

    Retryable: URLError / timeout / HTTP 5xx / 429 / 403 (rate limit).
    Non-retryable 404 maps to None + status "no-release"; other non-retryable
    HTTP errors map to None + status "network-error". Never raises on
    classified failures — returns (data_or_None, status_or_None).
    """
    delay = RETRY_DELAY_SECONDS
    last_status = None
    for attempt in (1, 2):
        try:
            # resolved via module globals so self-tests can patch the raw GET
            return _http_get_json_raw(url), None
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None, STATUS_NO_RELEASE
            retryable = exc.code >= 500 or exc.code in (429, 403)
            last_status = f"HTTP {exc.code}"
            if not retryable:
                return None, STATUS_NETWORK_ERROR
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            retryable = True
            last_status = str(getattr(exc, "reason", exc))
        if attempt == 1 and retryable:
            time.sleep(delay)
    return None, last_status or STATUS_NETWORK_ERROR


def fetch_npm(package):
    """Latest version of an npm package, e.g. '@vesmaro/vesma'."""
    url = f"https://registry.npmjs.org/{urllib.parse.quote(package, safe='@')}/latest"
    data, status = _http_get_json(url, f"npm:{package}")
    if data is None:
        return None, status or STATUS_NETWORK_ERROR
    version = data.get("version")
    if not version:
        return None, STATUS_NO_RELEASE
    return version, None


def fetch_pypi(package):
    """Latest published version of a PyPI package."""
    url = f"https://pypi.org/pypi/{urllib.parse.quote(package)}/json"
    data, status = _http_get_json(url, f"pypi:{package}")
    if data is None:
        return None, status or STATUS_NETWORK_ERROR
    version = data.get("info", {}).get("version")
    if not version:
        return None, STATUS_NO_RELEASE
    return version, None


def fetch_github(repo):
    """Latest published release tag of a GitHub repository."""
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    data, status = _http_get_json(url, f"github:{repo}")
    if data is None:
        return None, status or STATUS_NETWORK_ERROR
    tag = data.get("tag_name")
    if not tag:
        return None, STATUS_NO_RELEASE
    return tag, None


# Fetcher lookup by name (resolved via module globals at call time so that
# self-tests can monkeypatch the source functions — the documented patch point).
_FETCHER_NAMES = {
    "npm": "fetch_npm",
    "pypi": "fetch_pypi",
    "github": "fetch_github",
}


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------


def audit(only=None, root="."):
    """Audit hub plugins against their upstream sources.

    only: audit a single plugin (hub name) or None for all.
    Returns (rows, exit_code). Rows are dicts:
        {plugin, hub_version, upstream_version, source, status, detail}
    upstream_version/detail are None when the source could not be read.
    """
    hub_versions = load_hub_versions(root)
    names = sorted(hub_versions)
    if only is not None:
        if only not in hub_versions:
            raise SystemExit(
                f"error: unknown hub plugin '{only}' — known: {', '.join(names)}"
            )
        names = [only]

    rows = []
    saw_drift = False
    saw_uncertain = False
    for name in names:
        hub_version = hub_versions[name]
        if name in SKIPPED_PLUGINS:
            rows.append(
                {
                    "plugin": name,
                    "hub_version": hub_version,
                    "upstream_version": None,
                    "source": None,
                    "status": STATUS_SKIPPED,
                    "detail": SKIPPED_PLUGINS[name],
                }
            )
            continue
        mapping = UPSTREAM_SOURCES.get(name)
        if mapping is None:
            rows.append(
                {
                    "plugin": name,
                    "hub_version": hub_version,
                    "upstream_version": None,
                    "source": None,
                    "status": STATUS_UNMAPPED,
                    "detail": "no upstream source mapping in UPSTREAM_SOURCES "
                    "(add one or list the plugin in SKIPPED_PLUGINS)",
                }
            )
            saw_uncertain = True
            continue
        kind, identifier = mapping
        upstream_version, status = globals()[_FETCHER_NAMES[kind]](identifier)
        source = f"{kind}:{identifier}"
        if status is not None:
            rows.append(
                {
                    "plugin": name,
                    "hub_version": hub_version,
                    "upstream_version": None,
                    "source": source,
                    "status": status,
                    "detail": f"source could not be read ({status})",
                }
            )
            saw_uncertain = True
            continue
        if is_newer(upstream_version, hub_version):
            rows.append(
                {
                    "plugin": name,
                    "hub_version": hub_version,
                    "upstream_version": upstream_version,
                    "source": source,
                    "status": STATUS_DRIFT,
                    "detail": None,
                }
            )
            saw_drift = True
        elif is_newer(hub_version, upstream_version):
            rows.append(
                {
                    "plugin": name,
                    "hub_version": hub_version,
                    "upstream_version": upstream_version,
                    "source": source,
                    "status": STATUS_HUB_AHEAD,
                    "detail": "hub version is ahead of upstream (release train "
                    "ahead of the upstream registry — informational)",
                }
            )
        else:
            rows.append(
                {
                    "plugin": name,
                    "hub_version": hub_version,
                    "upstream_version": upstream_version,
                    "source": source,
                    "status": STATUS_UP_TO_DATE,
                    "detail": None,
                }
            )

    if saw_drift:
        exit_code = EXIT_DRIFT
    elif saw_uncertain:
        exit_code = EXIT_UNCERTAIN
    else:
        exit_code = EXIT_OK
    return rows, exit_code


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def render_table(rows):
    header = f"{'plugin':<18} | {'hub':<12} | {'upstream':<12} | {'source':<28} | status"
    lines = [header, "-" * len(header)]
    for row in rows:
        lines.append(
            "{:<18} | {:<12} | {:<12} | {:<28} | {}".format(
                row["plugin"],
                row["hub_version"],
                row["upstream_version"] or "-",
                row["source"] or "-",
                (row["status"] + (f" ({row['detail']})" if row["detail"] else "")),
            )
        )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="upstream_currency.py",
        description="Upstream currency audit for the agent-plugins hub (D10).",
    )
    parser.add_argument(
        "mode",
        nargs="?",
        default="audit",
        help="audit (all plugins, default) or check <plugin>",
    )
    parser.add_argument("plugin", nargs="?", help="hub plugin name (check mode)")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument(
        "--root",
        default=".",
        help="repo root holding marketplace.json (default: current directory)",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the mocked-fixture test suite (no network)",
    )
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    only = None
    if args.mode == "audit":
        if args.plugin:
            parser.error("audit takes no plugin argument (use: check <plugin>)")
    elif args.mode == "check":
        if not args.plugin:
            parser.error("check requires a plugin name")
        only = args.plugin
    else:
        parser.error(f"unknown mode '{args.mode}' (use: audit | check <plugin>)")

    rows, exit_code = audit(only=only, root=args.root)
    if args.json:
        payload = {
            "mode": "audit" if only is None else "check",
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "auto_label_bump": sorted(AUTO_LABEL_BUMP),
            "results": rows,
            "exit_code": exit_code,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(render_table(rows))
        print()
        if exit_code == EXIT_DRIFT:
            print("DRIFT detected — see rows marked drift (exit 2)")
        elif exit_code == EXIT_UNCERTAIN:
            print("audit incomplete — uncertain rows present, do NOT treat as up-to-date (exit 3)")
        elif exit_code == EXIT_OK:
            print("no drift (exit 0)")
    return exit_code


# ---------------------------------------------------------------------------
# Self-test (mocked fetchers — no network)
# ---------------------------------------------------------------------------


def run_self_test():
    """Fixture suite with monkeypatched source functions.

    Covers: drift detection, hub-ahead-is-not-drift, network-error
    classification, no-release classification, retry-then-succeed, unmapped
    plugin, semver comparison (incl. v-prefix, padding, numeric-vs-lexicographic
    and pre-release ordering), AUTO_LABEL_BUMP contract.
    """
    import tempfile

    global RETRY_DELAY_SECONDS
    original_delay = RETRY_DELAY_SECONDS
    RETRY_DELAY_SECONDS = 0.0

    saved = {name: globals()[name] for name in ("fetch_npm", "fetch_pypi", "fetch_github")}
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

    fixture_marketplace = {
        "name": "agent-plugins",
        "plugins": [
            {"name": "vesma", "version": "6.23.11"},
            {"name": "sculta", "version": "0.5.1"},
            {"name": "jira-tempo-mcp", "version": "0.10.7"},
            {"name": "gcw", "version": "0.56.2"},
            {"name": "bathys", "version": "0.15.4"},
            {"name": "a2a-orchestrator", "version": "1.2.4"},
            {"name": "google-workspace", "version": "0.1.9"},
            {"name": "future-plugin", "version": "0.1.0"},
        ],
    }

    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(tmp, exist_ok=True)
        with open(os.path.join(tmp, "marketplace.json"), "w", encoding="utf-8") as fh:
            json.dump(fixture_marketplace, fh)

        # --- drift detection (vesma 6.23.11 -> 6.24.2) --------------------
        globals()["fetch_npm"] = lambda pkg: ("6.24.2", None) if pkg == "@vesmaro/vesma" else ("9.9.9", None)
        globals()["fetch_pypi"] = lambda pkg: ("0.10.7", None)
        globals()["fetch_github"] = lambda repo: ("v0.1.8", None)
        rows, code = audit(root=tmp)
        vesma_row = next(r for r in rows if r["plugin"] == "vesma")
        check(
            "drift detection: vesma 6.23.11 vs 6.24.2 -> drift",
            vesma_row["status"] == STATUS_DRIFT
            and vesma_row["upstream_version"] == "6.24.2",
            f"got {vesma_row}",
        )
        check("drift exit code is 2", code == EXIT_DRIFT, f"got {code}")

        # --- hub-ahead is not drift ---------------------------------------
        globals()["fetch_npm"] = lambda pkg: ("6.0.0", None)
        rows, code = audit(only="vesma", root=tmp)
        check(
            "hub-ahead is not drift (6.0.0 vs 6.23.11)",
            rows[0]["status"] == STATUS_HUB_AHEAD and code == EXIT_OK,
            f"got {rows[0]['status']}/{code}",
        )

        # --- up-to-date equality ------------------------------------------
        globals()["fetch_npm"] = lambda pkg: ("6.23.11", None)
        rows, code = audit(only="vesma", root=tmp)
        check(
            "up-to-date equality (6.23.11 == 6.23.11)",
            rows[0]["status"] == STATUS_UP_TO_DATE and code == EXIT_OK,
            f"got {rows[0]['status']}/{code}",
        )

        # --- network-error classification (double failure) ----------------
        globals()["fetch_npm"] = lambda pkg: (None, STATUS_NETWORK_ERROR)
        rows, code = audit(only="vesma", root=tmp)
        check(
            "network-error classified, not up-to-date",
            rows[0]["status"] == STATUS_NETWORK_ERROR and code == EXIT_UNCERTAIN,
            f"got {rows[0]['status']}/{code}",
        )

        # --- no-release classification (HTTP 404 path) --------------------
        globals()["fetch_pypi"] = lambda pkg: (None, STATUS_NO_RELEASE)
        rows, code = audit(only="jira-tempo-mcp", root=tmp)
        check(
            "no-release classified, exit 3",
            rows[0]["status"] == STATUS_NO_RELEASE and code == EXIT_UNCERTAIN,
            f"got {rows[0]['status']}/{code}",
        )

        # --- unmapped plugin ----------------------------------------------
        globals()["fetch_npm"] = lambda pkg: ("6.23.11", None)
        globals()["fetch_pypi"] = lambda pkg: ("0.10.7", None)
        rows, code = audit(only="future-plugin", root=tmp)
        check(
            "unmapped plugin -> uncertain (exit 3)",
            rows[0]["status"] == STATUS_UNMAPPED and code == EXIT_UNCERTAIN,
            f"got {rows[0]['status']}/{code}",
        )

        # --- skipped plugin (google-workspace) ----------------------------
        rows, code = audit(only="google-workspace", root=tmp)
        check(
            "google-workspace skipped, not uncertain",
            rows[0]["status"] == STATUS_SKIPPED and code == EXIT_OK,
            f"got {rows[0]['status']}/{code}",
        )

        # --- drift + uncertainty -> drift wins the exit code ---------------
        globals()["fetch_npm"] = lambda pkg: ("6.24.2", None) if pkg == "@vesmaro/vesma" else (None, STATUS_NETWORK_ERROR)
        globals()["fetch_pypi"] = lambda pkg: (None, STATUS_NETWORK_ERROR)
        globals()["fetch_github"] = lambda repo: (None, STATUS_NETWORK_ERROR)
        rows, code = audit(root=tmp)
        check(
            "drift wins over network-error in exit code",
            code == EXIT_DRIFT
            and any(r["status"] == STATUS_DRIFT for r in rows)
            and any(r["status"] == STATUS_NETWORK_ERROR for r in rows),
            f"got {code}",
        )

        # --- HTTP layer: retry once then succeed (delay patched to 0) ------
        # fetch_npm is restored to the real implementation; the raw single-attempt
        # GET is monkeypatched to fail once (URLError) then answer — proves the
        # retry loop inside _http_get_json works.
        calls = {"n": 0}

        def _flaky_200(url):
            calls["n"] += 1
            if calls["n"] == 1:
                raise urllib.error.URLError("transient flap")
            return {"version": "6.24.2"}

        globals()["fetch_npm"] = saved["fetch_npm"]
        _saved_http_get_raw = globals()["_http_get_json_raw"]
        globals()["_http_get_json_raw"] = _flaky_200
        version, status = fetch_npm("@vesmaro/vesma")
        globals()["_http_get_json_raw"] = _saved_http_get_raw
        check(
            "retry once then succeed",
            version == "6.24.2" and status is None and calls["n"] == 2,
            f"got version={version} status={status} calls={calls['n']}",
        )

        # --- semver comparison cases (args: upstream, hub, expected) --------
        semver_cases = [
            ("6.24.2", "6.23.11", True),   # upstream strictly newer (canonical drift)
            ("0.5.2", "0.5.1", True),
            ("1.2.10", "1.2.3", True),     # numeric compare, not lexicographic
            ("2.0.0", "1.9.9", True),
            ("6.23.11", "6.23", True),     # padding: 6.23.11 > 6.23
            ("0.1.8", "v0.1.8", False),    # v-prefix stripped on either side -> equal
            ("6.23.11", "6.24.2", False),  # upstream older -> not drift
            ("1.0.0", "1.0.0", False),     # equality is not drift
            ("1.0.0", "1.0.1", False),
            ("6.23.11", "6.23.12", False),
        ]
        for upstream, hub, expected in semver_cases:
            check(
                f"semver: is_newer({upstream!r}, {hub!r}) == {expected}",
                is_newer(upstream, hub) == expected,
                f"got {is_newer(upstream, hub)}",
            )
        check(
            "semver pre-release: 1.0.0-beta < 1.0.0",
            is_newer("1.0.0", "1.0.0-beta") and not is_newer("1.0.0-beta", "1.0.0"),
        )

        # --- AUTO_LABEL_BUMP contract --------------------------------------
        check(
            "AUTO_LABEL_BUMP == {'sculta'}",
            AUTO_LABEL_BUMP == {"sculta"},
            f"got {AUTO_LABEL_BUMP!r}",
        )
        check(
            "sculta maps to npm sculta-3d",
            UPSTREAM_SOURCES.get("sculta") == ("npm", "sculta-3d"),
            f"got {UPSTREAM_SOURCES.get('sculta')!r}",
        )

    RETRY_DELAY_SECONDS = original_delay
    for name, fn in saved.items():
        globals()[name] = fn

    print()
    if failures:
        print(f"SELF-TEST FAILED: {len(failures)} of {checks} checks failed: {failures}")
        return EXIT_USAGE
    print(f"SELF-TEST ALL-PASS ({checks} checks)")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
