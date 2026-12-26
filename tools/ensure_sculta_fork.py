#!/usr/bin/env python3
"""Ensure the Korrnals/sculta fork of wrong-nebula/sculta exists and is ready.

D10 owner directive: wrong-nebula/sculta is third-party (no push/admin there),
so the currency trigger is carried by a FORK in our namespace with automatic
upstream mirroring. This tool runs the idempotent fork-ensure sequence via the
API token (read from GH_TOKEN / GITHUB_TOKEN env — never printed, never
written to disk):

    GET  /repos/Korrnals/sculta                     -> 200: fork exists (skip)
    POST /repos/wrong-nebula/sculta/forks           -> 202 (async creation)
        {"default_branch": true}                    then poll GET until 200
    PUT  /repos/Korrnals/sculta/actions/permissions -> 204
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
FORK_OWNER = "Korrnals"
FORK_REPO = "sculta"
SOURCE_REPO = "wrong-nebula/sculta"
USER_AGENT = "Korrnals-agent-plugins-ensure-sculta-fork"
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
        action = "skip (exists)" if exists else f"PLAN POST /repos/{SOURCE_REPO}/forks + poll {fork_repo_path}"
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


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="ensure_sculta_fork.py",
        description="Idempotent fork-ensure for wrong-nebula/sculta -> "
        f"{FORK_OWNER}/{FORK_REPO} (D10 owner directive). Writes to GitHub — "
        "deploy phase only.",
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
    parser.add_argument("--poll-timeout", type=int, default=180)
    parser.add_argument("--poll-interval", type=float, default=10.0)
    args = parser.parse_args(argv)

    token = token_from_env()
    if args.dry_run and args.set_secret:
        parser.error("--dry-run and --set-secret are mutually exclusive")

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
