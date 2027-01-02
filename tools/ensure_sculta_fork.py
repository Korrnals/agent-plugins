#!/usr/bin/env python3
"""Ensure the vesmaro/sculta fork of wrong-nebula/sculta exists and is ready.

D10 owner directive: wrong-nebula/sculta is third-party (no push/admin there),
so the currency trigger is carried by a FORK in our namespace with automatic
upstream mirroring. The fork was created as `Korrnals/sculta` at authoring
time and SINCE MOVED to `vesmaro/sculta` with the 2026-12-30 org move (the
old URL 301-redirects); this tool targets the new home (card 614a0b93).
It runs the idempotent fork-ensure sequence via the API token (read from
GH_TOKEN / GITHUB_TOKEN env — never printed, never written to disk):

    GET  /repos/vesmaro/sculta                     -> 200: fork exists (skip)
    POST /repos/wrong-nebula/sculta/forks          -> 202 (async creation)
        {"default_branch": true}                   then poll GET until 200
    PUT  /repos/vesmaro/sculta/actions/permissions -> 204
        {"enabled": true, "allowed_actions": "all"}

Every step's HTTP status is reported verbatim. Exit 0 on success, 1 on loud
failure. This tool performs GitHub WRITE actions — run it only in the deploy
phase (DEPLOY.md, sculta fork section), never during hub-side development.

Modes:
    (no flags)       fork-ensure sequence (idempotent)
    --dry-run        read-only: existence checks only, writes printed as PLAN
    --set-secret     seal the HUB_NOTIFY_TOKEN value into an Actions secret on
                     the fork. The secret VALUE is read from the
                     HUB_NOTIFY_TOKEN env var (not argv — argv leaks via
                     /proc). Requires PyNaCl (import nacl) for the sealed-box
                     encryption; when absent this env refuses — use the manual
                     UI path documented in tools/upstream-triggers/DEPLOY.md.
                     This tool never pip-installs anything.
    --self-test      fixture suite over a mocked api_request (no network,
                     no writes)

The fork's only job is to carry the notify trigger: the hub audit still reads
npm (registry.npmjs.org/sculta-3d) as sculta's source of truth — see
tools/upstream_currency.py UPSTREAM_SOURCES and DEPLOY.md.
"""

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://api.github.com"
FORK_OWNER = "vesmaro"
FORK_REPO = "sculta"
SOURCE_REPO = "wrong-nebula/sculta"
USER_AGENT = "vesmaro-agent-plugins-ensure-sculta-fork"
SECRET_NAME = "HUB_NOTIFY_TOKEN"

EXIT_OK = 0
EXIT_FAILURE = 1


def token_from_env():
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print(
            "error: GH_TOKEN / GITHUB_TOKEN env var is required (the API token "
            "is read from the environment only — never argv, never files)",
            file=sys.stderr,
        )
        sys.exit(EXIT_FAILURE)
    return token


def api_request(method, path, token, payload=None, timeout=30):
    """One API call. Returns (status_code, parsed_json_or_None, raw_text)."""
    url = f"{API}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
            return response.status, (json.loads(body) if body else None), body
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = None
        return exc.code, parsed, body


def report(method, path, status):
    print(f"  {method:<4} {path:<55} -> HTTP {status}")


def fork_exists(token):
    status, _, _ = api_request("GET", f"/repos/{FORK_OWNER}/{FORK_REPO}", token)
    report("GET", f"/repos/{FORK_OWNER}/{FORK_REPO}", status)
    return status == 200, status


def ensure_fork(token, dry_run, poll_timeout, poll_interval):
    fork_repo_path = f"/repos/{FORK_OWNER}/{FORK_REPO}"
    exists, status = fork_exists(token)
    if dry_run:
        action = ("skip (exists)" if exists else
                  f"POST /repos/{SOURCE_REPO}/forks + poll {fork_repo_path} "
                  f"(async creation)")
        print(f"  PLAN: {action}")
    else:
        if not exists:
            if status != 404:
                print(
                    f"error: unexpected HTTP {status} checking the fork — refusing "
                    f"to create (verify token scope and repo name)",
                    file=sys.stderr,
                )
                return False
            source_path = f"/repos/{SOURCE_REPO}/forks"
            status, _, _ = api_request(
                "POST",
                source_path,
                token,
                payload={"default_branch": True},
            )
            report("POST", source_path, status)
            if status not in (200, 202):
                print(
                    f"error: fork creation returned HTTP {status} (expected 202) "
                    f"— check the token's public-repo access",
                    file=sys.stderr,
                )
                return False
            deadline = time.monotonic() + poll_timeout
            print(f"  polling {fork_repo_path} until the fork exists (async creation)...")
            while time.monotonic() < deadline:
                exists, status = fork_exists(token)
                if exists:
                    break
                time.sleep(poll_interval)
            if not exists:
                print(
                    f"error: fork did not appear within {poll_timeout}s — check "
                    f"https://github.com/{SOURCE_REPO}/forks manually",
                    file=sys.stderr,
                )
                return False

    # enable Actions on the fork (needed for the sync workflow to run)
    perms_path = f"/repos/{FORK_OWNER}/{FORK_REPO}/actions/permissions"
    perms_payload = {"enabled": True, "allowed_actions": "all"}
    if dry_run:
        print(f"  PLAN: PUT {perms_path} {json.dumps(perms_payload)}")
    else:
        status, _, _ = api_request("PUT", perms_path, token, payload=perms_payload)
        report("PUT", perms_path, status)
        if status != 204:
            print(
                f"error: enabling Actions returned HTTP {status} (expected 204) "
                f"— the sync workflow will not run until this succeeds",
                file=sys.stderr,
            )
            return False
    return True


def set_secret(token):
    """Seal HUB_NOTIFY_TOKEN (from env) into the fork's Actions secret."""
    try:
        import nacl.public  # noqa: F401  (PyNaCl — optional deploy-time dependency)
    except ImportError:
        print(
            "error: PyNaCl is not importable in this environment — this tool "
            "never pip-installs dependencies. Set the secret manually via the "
            "UI path documented in tools/upstream-triggers/DEPLOY.md "
            "(Settings -> Secrets and variables -> Actions -> New repository "
            "secret, name HUB_NOTIFY_TOKEN), or run this mode on a machine "
            "that has PyNaCl.",
            file=sys.stderr,
        )
        return False

    value = os.environ.get(SECRET_NAME)
    if not value:
        print(
            f"error: the secret VALUE must be in the {SECRET_NAME} env var "
            f"(not argv — argv leaks via /proc)",
            file=sys.stderr,
        )
        return False

    key_path = f"/repos/{FORK_OWNER}/{FORK_REPO}/actions/secrets/public-key"
    status, data, _ = api_request("GET", key_path, token)
    report("GET", key_path, status)
    if status != 200:
        print(f"error: public-key fetch returned HTTP {status}", file=sys.stderr)
        return False
    key_id = data["key_id"]
    public_key = nacl.public.PublicKey(base64.b64decode(data["public_key"]))
    sealed = nacl.public.SealedBox(public_key).encrypt(value.encode("utf-8"))
    encrypted = base64.b64encode(sealed).decode("utf-8")

    put_path = f"/repos/{FORK_OWNER}/{FORK_REPO}/actions/secrets/{SECRET_NAME}"
    status, _, _ = api_request(
        "PUT",
        put_path,
        token,
        payload={"encrypted_value": encrypted, "key_id": key_id},
    )
    report("PUT", put_path, status)
    if status not in (201, 204):
        print(
            f"error: secret PUT returned HTTP {status} (expected 201/204)",
            file=sys.stderr,
        )
        return False
    print(f"  secret {SECRET_NAME} set on {FORK_OWNER}/{FORK_REPO} (value never logged)")
    return True


def run_self_test():
    """Fixture suite over a mocked api_request — zero network, zero writes.

    Covers: the moved fork home (vesmaro/sculta — card 614a0b93), the user
    agent, fork_exists hitting /repos/vesmaro/sculta, both --dry-run plans
    (fork present / absent, read-only), the write path (mocked 404 -> POST
    202 -> poll 200 -> PUT 204), and --dry-run/--set-secret mutual exclusion.
    """
    import contextlib
    import io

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

    saved_api = api_request

    class Recorder:
        """Mock api_request: records (method, path), serves a scripted
        status sequence, then a benign 200 when the script runs dry."""

        def __init__(self, script):
            self.calls = []
            self._script = list(script)

        def __call__(self, method, path, token, payload=None, timeout=30):
            self.calls.append((method, path))
            if self._script:
                return self._script.pop(0)
            return 200, None, "{}"

    def run_mode(argv, script):
        rec = Recorder(script)
        globals()["api_request"] = rec
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(argv)
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 0
        globals()["api_request"] = saved_api
        return rec, out.getvalue() + err.getvalue(), code

    saved_token_env = os.environ.get("GH_TOKEN")
    os.environ["GH_TOKEN"] = "selftest-dummy-token"  # never printed; restored below
    try:
        check(
            "fork home moved to the org: FORK_OWNER == 'vesmaro' (card 614a0b93)",
            FORK_OWNER == "vesmaro" and f"/repos/{FORK_OWNER}/{FORK_REPO}" == "/repos/vesmaro/sculta",
            f"got {FORK_OWNER}/{FORK_REPO}")
        check(
            "user agent names the new org",
            USER_AGENT == "vesmaro-agent-plugins-ensure-sculta-fork", USER_AGENT)
        check(
            "upstream source unchanged (wrong-nebula/sculta stays the vendor repo)",
            SOURCE_REPO == "wrong-nebula/sculta", SOURCE_REPO)

        rec, out, code = run_mode(
            [], [(200, {"id": 1}, "{}"), (204, None, "")])
        check(
            "fork present: GET /repos/vesmaro/sculta -> HTTP 200, then Actions PUT",
            rec.calls[:1] == [("GET", "/repos/vesmaro/sculta")]
            and "-> HTTP 200" in out and code == EXIT_OK
            and rec.calls[-1] == ("PUT", "/repos/vesmaro/sculta/actions/permissions"),
            f"calls={rec.calls} rc={code} out={out}")

        rec, out, code = run_mode(["--dry-run"], [(200, {"id": 1}, "{}")])
        check(
            "dry-run 200: GET reported, PLAN: skip (exists), exit 0",
            "-> HTTP 200" in out and "/repos/vesmaro/sculta" in out
            and "PLAN: skip (exists)" in out and code == EXIT_OK, out)
        check(
            "dry-run 200: permissions PUT planned, not executed (read-only)",
            "PLAN: PUT /repos/vesmaro/sculta/actions/permissions" in out
            and rec.calls == [("GET", "/repos/vesmaro/sculta")], out)

        rec, out, code = run_mode(["--dry-run"], [(404, None, '{"message": "Not Found"}')])
        check(
            "dry-run 404: PLAN forks POST + poll of the new fork path, exit 0",
            "PLAN: POST /repos/wrong-nebula/sculta/forks" in out
            and "poll /repos/vesmaro/sculta" in out and code == EXIT_OK
            and rec.calls == [("GET", "/repos/vesmaro/sculta")], out)

        rec, out, code = run_mode(["--poll-interval", "0"], [
            (404, None, "{}"),
            (202, None, "{}"),
            (200, {"id": 1}, "{}"),
            (204, None, ""),
        ])
        check(
            "ensure sequence (mocked): POST forks 202 -> poll 200 -> PUT 204",
            code == EXIT_OK and rec.calls == [
                ("GET", "/repos/vesmaro/sculta"),
                ("POST", "/repos/wrong-nebula/sculta/forks"),
                ("GET", "/repos/vesmaro/sculta"),
                ("PUT", "/repos/vesmaro/sculta/actions/permissions"),
            ],
            f"calls={rec.calls} rc={code} out={out}")

        rec, out, code = run_mode(["--dry-run", "--set-secret"], [])
        check(
            "--dry-run and --set-secret are mutually exclusive (exit 2)",
            code == 2 and "mutually exclusive" in out, f"rc={code} out={out}")
    finally:
        if saved_token_env is None:
            os.environ.pop("GH_TOKEN", None)
        else:
            os.environ["GH_TOKEN"] = saved_token_env
        globals()["api_request"] = saved_api

    print()
    if failures:
        print(f"SELF-TEST FAILED: {len(failures)} of {checks} checks failed: {failures}")
        return EXIT_FAILURE
    print(f"SELF-TEST ALL-PASS ({checks} checks)")
    return EXIT_OK


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="ensure_sculta_fork.py",
        description="Idempotent fork-ensure for wrong-nebula/sculta -> "
        f"{FORK_OWNER}/{FORK_REPO} (D10 owner directive; fork moved to the "
        "vesmaro org 2026-12-30). Writes to GitHub — deploy phase only.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="read-only: existence checks only, writes printed as PLAN",
    )
    parser.add_argument(
        "--set-secret",
        action="store_true",
        help="seal the HUB_NOTIFY_TOKEN env value into the fork's Actions "
        "secret (requires PyNaCl; manual UI path otherwise)",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run the mocked-fixture test suite (no network, no writes)",
    )
    parser.add_argument("--poll-timeout", type=int, default=180)
    parser.add_argument("--poll-interval", type=float, default=10.0)
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()
    if args.dry_run and args.set_secret:
        parser.error("--dry-run and --set-secret are mutually exclusive")
    token = token_from_env()

    if args.set_secret:
        ok = set_secret(token)
    else:
        ok = ensure_fork(
            token, args.dry_run, args.poll_timeout, args.poll_interval
        )
    print("result: OK" if ok else "result: FAILED")
    return EXIT_OK if ok else EXIT_FAILURE


if __name__ == "__main__":
    sys.exit(main())
