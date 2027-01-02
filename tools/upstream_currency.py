#!/usr/bin/env python3
"""Upstream currency audit for the agent-plugins hub (D10).

Compares live upstream latest versions (npm registry / PyPI / GitHub releases)
against the hub marketplace versions and reports drift.

Modes:
    audit              audit every hub plugin (default)
    check <plugin>     audit a single hub plugin
    --json             machine-readable output (compose with audit/check)
    --self-test        fixture suite with mocked fetchers (no network)

The module also hosts the schedule-sentinel helpers (card 614a0b93) that the
hub workflow's watchdog step imports:
evaluate_schedule_sentinel() judges whether this workflow's own `schedule`
trigger is still alive, and find_open_issue_by_prefix()/upsert_sentinel_issue()
idempotently keep ONE open [schedule-sentinel] issue when it is not.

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
# Schedule sentinel (card 614a0b93): watchdog for the audit schedule itself
#
# The 06:00 UTC sweep is the safety net of the hook-first freshness chain
# (ADR-0011) — but GitHub skips/delays scheduled runs under runner backlog and
# auto-disables schedules after 60 days without repository activity, and a
# silent schedule blinds drift detection with zero signals. The hub workflow
# (.github/workflows/upstream-currency-audit.yml) calls
# evaluate_schedule_sentinel() on this workflow's own run list and, when
# stale/missing, idempotently upserts ONE open sentinel issue via
# upsert_sentinel_issue(). The sentinel is a visibility path only: it never
# fails the audit job and never blocks drift processing or auto-train emit.
# ---------------------------------------------------------------------------

STALE_SCHEDULE_HOURS = 26  # >26h without a prior `schedule` run = stale (daily cron + slack)
SCHEDULE_SENTINEL_TITLE = "[schedule-sentinel] Upstream currency audit schedule stale"
SCHEDULE_SENTINEL_PREFIX = "[schedule-sentinel]"


def parse_iso8601_utc(text):
    """Parse an ISO-8601 timestamp ('...Z' or '...+00:00') into an aware UTC
    datetime. Returns None on absent/unparseable input (never raises)."""
    if not isinstance(text, str) or not text.strip():
        return None
    cleaned = text.strip()
    if cleaned.endswith(("Z", "z")):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        parsed = datetime.datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed.astimezone(datetime.timezone.utc)


def evaluate_schedule_sentinel(runs, *, now_utc=None, current_run_id=None,
                               max_age_hours=STALE_SCHEDULE_HOURS):
    """Judge whether the audit's own `schedule` trigger is still alive.

    runs: workflow-run dicts as returned by
        GET /repos/{repo}/actions/workflows/{id}/runs — a bare list or the
        full {"workflow_runs": [...]} API payload. Only event == "schedule"
        runs count (workflow_dispatch / repository_dispatch can never prove
        schedule health); the run matching current_run_id is EXCLUDED
        (stringified-id compare — the currently running schedule run must
        never count itself as the freshness proof); runs without a parseable
        created_at are ignored (an undated run cannot prove freshness).

    Pure function (no I/O, clock injectable). Returns:
        {stale, reason, last_schedule_run_id, last_schedule_at, age_hours,
         threshold_hours, warning_line, summary_markdown, issue_body}
    stale/missing -> warning_line + summary_markdown + issue_body carry the
    loud material; healthy -> NO warning, NO issue body, only a brief OK
    summary line (zero noise is the healthy contract).
    """
    if isinstance(runs, dict):
        runs = runs.get("workflow_runs") or []
    now = now_utc if now_utc is not None else datetime.datetime.now(datetime.timezone.utc)
    if isinstance(now, str):
        now = parse_iso8601_utc(now) or datetime.datetime.now(datetime.timezone.utc)
    threshold = float(max_age_hours)
    result = {
        "stale": True,
        "reason": "",
        "last_schedule_run_id": None,
        "last_schedule_at": None,
        "age_hours": None,
        "threshold_hours": threshold,
        "warning_line": None,
        "summary_markdown": None,
        "issue_body": None,
    }

    candidates = []
    for run in runs or []:
        if not isinstance(run, dict) or run.get("event") != "schedule":
            continue
        if current_run_id is not None and str(run.get("id")) == str(current_run_id):
            continue
        moment = parse_iso8601_utc(run.get("created_at"))
        if moment is None:
            continue
        candidates.append((moment, run))

    def run_id_of(run):
        raw = run.get("id")
        try:
            return int(raw)
        except (TypeError, ValueError):
            return raw

    if not candidates:
        result["reason"] = (
            "no prior scheduled run found (current run excluded) — the scheduler "
            "looks silent/skipped and drift detection may be blind")
    else:
        last_dt, last_run = max(candidates, key=lambda item: item[0])
        last_id = run_id_of(last_run)
        last_at = last_run.get("created_at")
        age_hours = round((now - last_dt).total_seconds() / 3600.0, 2)
        result["last_schedule_run_id"] = last_id
        result["last_schedule_at"] = last_at
        result["age_hours"] = age_hours
        if (now - last_dt).total_seconds() > threshold * 3600.0:
            result["reason"] = (
                f"last scheduled run #{last_id} at {last_at} is {age_hours:.2f}h old "
                f"(threshold {threshold:g}h) — the schedule looks stale/skipped")
        else:
            result["stale"] = False
            result["reason"] = (
                f"ok: last scheduled run #{last_id} at {last_at} "
                f"({age_hours:.2f}h old, threshold {threshold:g}h)")

    if not result["stale"]:
        result["summary_markdown"] = f"**[schedule-sentinel] OK** — {result['reason']}"
        return result

    age_txt = f"{result['age_hours']:.2f}h" if result["age_hours"] is not None else "n/a"
    last_line = (
        f"#{result['last_schedule_run_id']} at {result['last_schedule_at']}"
        if result["last_schedule_run_id"] is not None else "none found")
    result["warning_line"] = f"::warning::[schedule-sentinel] {result['reason']}"
    result["summary_markdown"] = "\n".join([
        "## [schedule-sentinel] audit schedule stale",
        "",
        result["reason"],
        "",
        "The 06:00 UTC sweep is the safety net of the hook-first chain (ADR-0011):",
        "GitHub skips/delays scheduled runs under runner backlog and auto-disables",
        "schedules after 60 days without activity — a silent schedule blinds drift",
        "detection. Re-fire the audit via workflow_dispatch (the documented fallback",
        "in tools/upstream-triggers/DEPLOY.md) and inspect the schedule trigger of",
        "`.github/workflows/upstream-currency-audit.yml`.",
    ])
    result["issue_body"] = "\n".join([
        "## Schedule sentinel: the upstream currency audit schedule looks stale",
        "",
        f"- Last scheduled run: {last_line}",
        f"- Age: {age_txt} (threshold {threshold:g}h)",
        f"- Evaluated: {now.strftime('%Y-%m-%d %H:%M UTC')}"
        + (f" from run {current_run_id}" if current_run_id else ""),
        "",
        result["reason"],
        "",
        "Why this matters: the daily 06:00 UTC sweep is the safety net of the",
        "hook-first freshness chain (ADR-0011). GitHub may skip or delay scheduled",
        "runs (runner backlog) and auto-disables schedules after 60 days without",
        "activity — a silent schedule leaves drift detection blind with zero signals.",
        "",
        "Remediation: re-fire the audit manually (workflow_dispatch, optionally",
        "scoped to one plugin) — the documented fallback in",
        "tools/upstream-triggers/DEPLOY.md — then verify the schedule trigger in",
        "`.github/workflows/upstream-currency-audit.yml`.",
        "",
        "This issue is refreshed idempotently on each stale detection; close it",
        "once a scheduled run is seen healthy again.",
    ])
    return result


def find_open_issue_by_prefix(repo, title_prefix, gh_fn):
    """First open issue whose title starts with title_prefix (PRs are skipped;
    pages until exhausted). gh_fn(*argv) runs one `gh api` call and returns
    the stdout text (or an already-parsed list). Returns the issue dict or
    None — the shared lookup for the drift and sentinel issue upserts."""
    page = 1
    while True:
        payload = gh_fn("api", f"repos/{repo}/issues?state=open&per_page=100&page={page}")
        issues = json.loads(payload) if isinstance(payload, (str, bytes)) else payload
        if not issues:
            return None
        for issue in issues:
            if not isinstance(issue, dict) or "pull_request" in issue:
                continue
            if str(issue.get("title", "")).startswith(title_prefix):
                return issue
        page += 1


def upsert_sentinel_issue(repo, evaluation, gh_fn, owner=None, now_str=None,
                          run_url=None):
    """Idempotently keep ONE open [schedule-sentinel] issue for a stale
    evaluation: an existing issue gets its title/body refreshed plus a
    re-detection comment (no duplicate, no close/reopen churn); an absent one
    is created; OWNER assignment is best-effort and never a second failure.
    Healthy evaluations are a strict no-op (zero gh calls — the healthy
    contract is zero noise). Returns {"number": int|None, "created": bool}."""
    if not evaluation.get("stale"):
        return {"number": None, "created": False}
    now_txt = now_str or datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%d %H:%M UTC")
    body = evaluation.get("issue_body") or (
        "## Schedule sentinel\n\n" + (evaluation.get("reason") or "schedule stale"))
    if run_url:
        body += f"\n\nDetected from run: {run_url}"
    existing = find_open_issue_by_prefix(repo, SCHEDULE_SENTINEL_PREFIX, gh_fn)
    if existing:
        number = existing["number"]
        gh_fn("api", "-X", "PATCH", f"repos/{repo}/issues/{number}",
              "-f", f"title={SCHEDULE_SENTINEL_TITLE}", "-f", f"body={body}")
        gh_fn("api", f"repos/{repo}/issues/{number}/comments",
              "-f", f"body=Re-detected at {now_txt} — {evaluation.get('reason', '')}")
        created = False
    else:
        payload = gh_fn("api", f"repos/{repo}/issues",
                        "-f", f"title={SCHEDULE_SENTINEL_TITLE}", "-f", f"body={body}")
        number = (json.loads(payload)["number"]
                  if isinstance(payload, (str, bytes)) else payload["number"])
        created = True
    if owner and number is not None:
        try:
            gh_fn("api", "-X", "PATCH", f"repos/{repo}/issues/{number}",
                  "-f", f"assignees[]={owner}")
        except Exception:
            pass  # assignment is best-effort, never a second failure
    return {"number": number, "created": created}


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

    # --- schedule sentinel (card 614a0b93) ---------------------------------
    # Deterministic fixtures: now is pinned; created_at deltas carry the case.
    now = datetime.datetime(2026, 12, 31, 6, 0, 0, tzinfo=datetime.timezone.utc)

    def wf_run(id_, created, event="schedule"):
        return {"id": id_, "event": event, "created_at": created,
                "html_url": f"https://example.invalid/runs/{id_}"}

    fresh = evaluate_schedule_sentinel(
        [wf_run(11, "2026-12-30T06:00:00Z")],  # exactly 24h old
        now_utc=now, current_run_id=12)
    check(
        "sentinel: fresh 24h -> not stale, no warning, no issue body",
        fresh["stale"] is False and fresh["warning_line"] is None
        and fresh["issue_body"] is None and fresh["age_hours"] == 24.0
        and fresh["last_schedule_run_id"] == 11,
        str(fresh))
    check(
        "sentinel: healthy run carries only a brief OK summary line",
        isinstance(fresh["summary_markdown"], str)
        and "OK" in fresh["summary_markdown"]
        and "::warning::" not in fresh["summary_markdown"],
        str(fresh["summary_markdown"]))

    exact = evaluate_schedule_sentinel(
        [wf_run(11, "2026-12-30T04:00:00Z")],  # exactly 26.0h
        now_utc=now, current_run_id=12)
    check(
        "sentinel: exactly 26.0h boundary -> not stale (strictly-greater rule)",
        exact["stale"] is False and exact["warning_line"] is None,
        str(exact))

    stale_26 = evaluate_schedule_sentinel(
        [wf_run(11, "2026-12-30T03:54:00Z")],  # 26.1h
        now_utc=now, current_run_id=12)
    check(
        "sentinel: 26.1h -> stale, reason names age + run id, warning line emitted",
        stale_26["stale"] is True and "26.1" in stale_26["reason"]
        and "#11" in stale_26["reason"]
        and stale_26["warning_line"].startswith("::warning::[schedule-sentinel]")
        and stale_26["issue_body"] and stale_26["summary_markdown"],
        str(stale_26))

    stale_48 = evaluate_schedule_sentinel(
        [wf_run(9, "2026-12-29T06:00:00Z")],  # 48h
        now_utc=now, current_run_id=12)
    check(
        "sentinel: 48h -> stale with exact age",
        stale_48["stale"] is True and stale_48["age_hours"] == 48.0,
        str(stale_48))

    missing = evaluate_schedule_sentinel([], now_utc=now, current_run_id=12)
    check(
        "sentinel: no runs at all -> stale (scheduler silent / detection blind)",
        missing["stale"] is True and "no prior scheduled run" in missing["reason"]
        and bool(missing["issue_body"]) and missing["last_schedule_run_id"] is None,
        str(missing))

    only_current = evaluate_schedule_sentinel(
        [wf_run(12, "2026-12-31T06:00:00Z")], now_utc=now, current_run_id=12)
    check(
        "sentinel: only the current run present -> stale (never counts itself fresh)",
        only_current["stale"] is True and "no prior scheduled run" in only_current["reason"],
        str(only_current))

    str_ids = evaluate_schedule_sentinel(
        [wf_run("12", "2026-12-31T06:00:00Z")], now_utc=now, current_run_id="12")
    check(
        "sentinel: stringified-id compare excludes the current run",
        str_ids["stale"] is True and "no prior scheduled run" in str_ids["reason"],
        str(str_ids))

    mixed = evaluate_schedule_sentinel(
        [wf_run(20, "2026-12-31T05:00:00Z", event="workflow_dispatch"),
         wf_run(11, "2026-12-30T00:00:00Z")],  # schedule, 30h old
        now_utc=now, current_run_id=21)
    check(
        "sentinel: fresh workflow_dispatch cannot mask a stale schedule",
        mixed["stale"] is True and mixed["last_schedule_run_id"] == 11
        and mixed["age_hours"] == 30.0,
        str(mixed))

    payload = evaluate_schedule_sentinel(
        {"workflow_runs": [wf_run(11, "2026-12-30T06:00:00Z")]},
        now_utc=now, current_run_id=12)
    check(
        "sentinel: full API payload dict accepted (workflow_runs key)",
        payload["stale"] is False,
        str(payload))

    undated = evaluate_schedule_sentinel(
        [wf_run(13, "not-a-date"), wf_run(11, "2026-12-30T06:00:00Z")],
        now_utc=now, current_run_id=12)
    check(
        "sentinel: unparseable created_at ignored, older valid run used",
        undated["stale"] is False and undated["last_schedule_run_id"] == 11,
        str(undated))

    class _GhRecorder:
        """Records gh argv; serves scripted responses, then '[]' forever."""

        def __init__(self, script):
            self.calls = []
            self._script = list(script)

        def __call__(self, *args):
            self.calls.append(list(args))
            if not self._script:
                return "[]"
            item = self._script.pop(0)
            return item() if callable(item) else item

    healthy_eval = evaluate_schedule_sentinel(
        [wf_run(11, "2026-12-30T06:00:00Z")], now_utc=now, current_run_id=12)
    rec = _GhRecorder([])
    up = upsert_sentinel_issue("acme/hub", healthy_eval, rec, owner="acme")
    check(
        "sentinel upsert: healthy evaluation is a strict no-op (zero gh calls)",
        up == {"number": None, "created": False} and rec.calls == [],
        str((up, rec.calls)))

    stale_eval = evaluate_schedule_sentinel([], now_utc=now, current_run_id=12)
    existing = {"number": 5, "title": SCHEDULE_SENTINEL_TITLE, "body": "old"}
    rec = _GhRecorder([json.dumps([existing])])
    up = upsert_sentinel_issue("acme/hub", stale_eval, rec, owner="acme",
                               now_str="2026-12-31 06:00 UTC",
                               run_url="https://ci/run/12")
    argvs = [" ".join(map(str, c)) for c in rec.calls]
    check(
        "sentinel upsert: existing issue refreshed + commented, never duplicated",
        up == {"number": 5, "created": False}
        and any("-X PATCH repos/acme/hub/issues/5" in a
                and "title=[schedule-sentinel]" in a for a in argvs)
        and any("issues/5/comments" in a and "Re-detected at 2026-12-31 06:00 UTC" in a
                for a in argvs)
        and not any(" repos/acme/hub/issues -f " in a for a in argvs),
        str(argvs))

    rec = _GhRecorder([json.dumps([]), json.dumps({"number": 6})])
    up = upsert_sentinel_issue("acme/hub", stale_eval, rec, owner="acme",
                               now_str="2026-12-31 06:00 UTC")
    argvs = [" ".join(map(str, c)) for c in rec.calls]
    check(
        "sentinel upsert: absent issue -> ONE create + best-effort assign",
        up == {"number": 6, "created": True}
        and any(" repos/acme/hub/issues -f title=[schedule-sentinel]" in a for a in argvs)
        and any("assignees[]=acme" in a for a in argvs),
        str(argvs))

    rec = _GhRecorder([
        json.dumps([{"number": 2, "title": f"{SCHEDULE_SENTINEL_PREFIX} x",
                     "pull_request": {"url": "pr"}}]),
        json.dumps([{"number": 7, "title": SCHEDULE_SENTINEL_TITLE}]),
    ])
    found = find_open_issue_by_prefix("acme/hub", SCHEDULE_SENTINEL_PREFIX, rec)
    check(
        "sentinel lookup: PR entries skipped even when the title matches",
        isinstance(found, dict) and found["number"] == 7 and len(rec.calls) == 2,
        str(found))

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
