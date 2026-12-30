#!/usr/bin/env python3
"""mcp_chain — canonical OS-aware launcher chains for plugin MCP manifests.

Owner directive 2026-12-30 (cross-platform report): plugin launch commands must
survive every host OS without user-side manifest patching:

  * Linux                  -> plain /bin/bash of the plugin script (unchanged).
  * macOS (Darwin)         -> plain /bin/bash; connectors skip systemd and the
                              error text points at 'vesma serve'/VESMA_URL.
  * Windows via WSL bash   -> the harness spawns System32\\bash.exe (uname
    (bash.exe shim)           Linux) with a C:\\ plugin root; wslpath (present
                              inside WSL) converts it to /mnt/... .
  * Windows Git Bash host  -> uname MINGW*/MSYS*/CYGWIN*; route the whole
                              interpreter into WSL via wsl.exe, translating the
                              path with cygpath -w piped through wslpath -u.
  * Windows without WSL    -> loud OSV-* error naming the support matrix
                              (hub README), never a silent spawn failure.

The chain text embeds a POSIX-sh compatible single-line resolver function
(``osvr``) plus the per-entry invocation. Every emitted chain carries the
marker ``osvr()`` — tools/validate.py gates that every mcpServers launcher
routes through it, so the Windows regression class cannot return silently.

Used by: tools/tests/mcp_chain_selftest.py (fixture scenarios) and the
manifest generator; manifests embed the generated text.

Verification status (owner directive 2026-12-31): Linux branch exercised live
on the carrier machine; the Windows/WSL and Git Bash branches are covered by
stub scenarios (fake uname/wsl.exe/wslpath/cygpath, 9/9) but have NOT yet been
tested on real Windows or macOS hardware — the issue is considered solved in
code and documentation, hardware acceptance is pending on the owner's separate
Windows machine after the plugin update lands there.
"""

OSVR = (
    'osvr() { s="$1"; shift; '
    'case "$(uname -s 2>/dev/null || echo X)" in '
    'MINGW*|MSYS*|CYGWIN*) '
    'if command -v wsl.exe >/dev/null 2>&1; then '
    'exec wsl.exe --exec /bin/bash -- '
    '"$(wslpath -u "$(cygpath -w "$s" 2>/dev/null || printf %s "$s")" '
    '2>/dev/null || printf %s "$s")" "$@"; fi; '
    'echo "OSV-W1 agent-plugins MCP: Windows host needs WSL (wsl.exe not '
    'found) - run the harness inside WSL; support matrix: hub README" >&2; '
    'exit 1;; '
    'Linux) '
    'case "$s" in '
    '[A-Za-z]:[\\\\/]*) '
    'if command -v wslpath >/dev/null 2>&1; then '
    'exec /bin/bash "$(wslpath "$s")" "$@"; fi; '
    'echo "OSV-W2 agent-plugins MCP: Windows-style plugin path reached a '
    'shell without wslpath - run under WSL bash; support matrix: hub '
    'README" >&2; exit 1;; '
    'esac; exec /bin/bash "$s" "$@";; '
    '*) exec /bin/bash "$s" "$@";; '
    'esac; }'
)

MARKER = "osvr() {"


def sh_quote(value):
    """Quote for embedding in the single-line chain (no single quotes)."""
    if "'" in value:
        raise ValueError(f"chain literals must not contain single quotes: {value!r}")
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"') + '"'


def chain_single(root_expr, script, extras=()):
    """Chain for manifests with one authoritative plugin root."""
    tail = "".join(" " + sh_quote(x) for x in extras)
    return f'{OSVR}; osvr "{root_expr}/mcp/{script}"{tail}'


def chain_candidates(candidates, script, extras=(), notfound=None):
    """Chain for self-locating harness roots (pi/hermes/qwen): first candidate
    containing mcp/<script> wins; resolution problems end with the provided
    human message prefixed by OSV-NF, never a silent exit."""
    cand = " ".join(sh_quote(c) for c in candidates)
    tail = "".join(" " + sh_quote(x) for x in extras)
    msg = notfound or f"{script} not found in any plugin root candidate (set PLUGIN_ROOT; matrix: hub README)"
    if "OSV-NF" not in msg:
        msg = "OSV-NF agent-plugins MCP: " + msg
    return (
        f'{OSVR}; p=""; for d in {cand}; do '
        f'[ -n "$d" ] && [ -f "$d/mcp/{script}" ] && '
        f'{{ p="$d/mcp/{script}"; break; }}; done; '
        f'[ -n "$p" ] || {{ echo {sh_quote(msg)} >&2; exit 1; }}; '
        f'osvr "$p"{tail}'
    )


if __name__ == "__main__":
    print(chain_single("${ZCODE_PLUGIN_ROOT}", "vesma-connector.sh"))
