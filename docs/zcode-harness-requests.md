# Harness requests: plugin-MCP lifecycle primitives (ZCode)

Source: cross-platform incident report 2026-12-30 (plugin MCP connectors dying
on Windows after marketplace auto-update; full plugin-MCP loss and a 61-agent
cascade when one server fails). Hub-side mitigation shipped the same day
(OS-aware launcher chains, `.gitattributes` LF contract, `tools/mcp_chain.py`
resolver, support matrix in README). These four asks are what the harness must
provide so the remaining failure modes cannot recur for ANY plugin author.

## H1 — user-level override for plugin MCP servers (blocker)

Documented behavior says plugin-provided servers "are overridden by explicit
configuration". Measured behavior: a user-config server with the same name is
registered as a SECOND server (plugin servers are namespaced
`plugin:<plugin>:<server>`); no override semantics exist. Result: the only way
for a Windows user to keep a working connector is patching the versioned cache
directory — which the next auto-update silently discards.

Ask: a supported override, either an explicit overrides section or last-writer
semantics on the namespaced key `plugin:<plugin>:<server>`, surviving plugin
updates.

## H2 — post-update integrity behavior (high)

A plugin update materializes a fresh cache directory from the marketplace
clone; local edits to the previous cache vanish without warning, and a failed
plugin-MCP after an update surfaces only as a generic session-level
"plugin:…:… failed".

Ask: warn when a plugin update changes/erases locally-modified plugin files,
or provide a post-update hook; at minimum an actionable error line naming the
server, the spawn failure and where to configure an override (see H1).

## H3 — Windows path translation for template roots (high)

`${ZCODE_PLUGIN_ROOT}` expands to a host Windows path (`C:\…`), which a WSL- or
Git-Bash-spawned `command: "bash"` cannot open. Today each plugin embeds its
own `wslpath`/`wsl.exe` translation chain.

Ask: either a WSL-form template (e.g. `${ZCODE_PLUGIN_ROOT_WSL}`) or automatic
translation when the resolved command is a Windows-bundled bash/wsl.exe shim.

## H4 — MCP repair must reach the live session (medium)

The MCP tool snapshot is fixed at session start: a failed plugin server
disables every subagent that references its tools for the whole session; the
Settings → MCP repair path reconnects the server but does not re-inject tools
into a running session, and mid-session refresh re-capture is inconsistent and
undocumented.

Ask: a defined contract — repair re-injects tools into sessions that lost them
(or the UI states plainly that a new session is required), and a failed
plugin-MCP that cascades into disabled subagents says so explicitly.

## Acceptance (from the report, harness-scoped)

1. Update a plugin while its server is user-overridden → override survives, no
   manual cache patching (H1/H2).
2. Windows host without WSL → named, actionable error; not a silent spawn
   failure or a generic agent-availability wall (H2/H4).
3. Documentation and behavior agree on override/precedence for plugin servers
   (H1).
