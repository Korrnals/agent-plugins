# ADR 0005: MCP command portability (launch paths across harness surfaces)

## Status

Accepted — 2026-12-25 (hotfix wave `fix/vscode-plugin-mcp-command-resolution`; root cause TL-verified, owner directive "the fix must cover ALL plugins and ALL harness surfaces + future-proofing"). No superseding decisions; amendments land as new ADRs.

## Context

Plugin mcp.json files in this hub historically declared launcher paths relative to the plugin directory (`./mcp/run.sh`, `./mcp/vesma-connector.sh`). That form works only in runtimes that resolve a relative command against the plugin root. On 2026-12-25 the VS Code Copilot host proved not to be one: its MCP spawn log shows `Process launch failed {"program":"run.sh","error":"entity not found"}` — the runtime resolves `command` as a bare PATH/cwd token from an arbitrary working directory, never against the plugin directory. The jira-tempo-mcp plugin surfaced as 0 MCP tools in VS Code for exactly this reason.

Per-harness command-resolution facts (verified 2026-12-25):

- **ZCode** — resolves `${ZCODE_PLUGIN_ROOT}` against the installed plugin root; the operative manifests (`plugins/<p>/zcode/.zcode-plugin/plugin.json`) already declare token-rooted launch args. No change made in this wave.
- **VS Code Copilot** — naive host: `command` is a bare PATH/cwd token, no plugin-root resolution (log evidence above). The agent-plugins spec reserves `PLUGIN_ROOT` / `PLUGIN_DATA` env injection, but a naive host cannot be assumed to inject them. The fixed install root is `$HOME/.copilot/installed-plugins/agent-plugins/<plugin>/`.
- **pi** — `pi/mcp.json` is a reference artifact manually merged into `~/.pi/agent/mcp.json`; spawn cwd is arbitrary, so only a self-locating form is safe.
- **hermes** — portable spec adapter; `PLUGIN_ROOT` reserved but injection not guaranteed.
- **qwen** — extensions install from a clone directory (`qwen extensions install`); launch cwd arbitrary.
- **sculta** — PATH-looked-up `npx`, no relative path anywhere: portable as-is, exempt from the bash -c form.
- **gcw** — ships no MCP server: outside this decision.

## Decision

Every MCP declaration on every harness surface of this hub resolves its launcher at RUNTIME with a self-locating `bash -c` program — never as a launch-time relative path.

### 1. The bash -c convention

`command: "bash"` (bare, PATH-resolved) with `args: ["-c", <program>]`, where the program:

- execs the launcher through `${PLUGIN_ROOT:-<literal fallback>}` when the host has one fixed install root, or walks a **`[ -x ]`-guarded candidate chain** — `PLUGIN_ROOT` first, then the harness's standard install roots, then a named loud error on stderr and `exit 1`;
- **never uses `exec A || B` as its fallback mechanism**: a failed `exec` terminates a non-interactive bash immediately (`bash -c 'exec /missing || { … }'` exits 127 without ever running the right-hand side — verified), so every candidate must be existence-tested before `exec`;
- folds original sibling `args` into the program string (quoted) and preserves sibling keys (`type`, `timeoutMs`, `env`, `discoveryTimeoutMs`, `description`).

### 2. Per-surface fallback chains landed in this wave

| Surface | Chain after `${PLUGIN_ROOT:-}` |
|---|---|
| `plugins/{jira-tempo-mcp,bathys,a2a-orchestrator}/vscode/mcp.json` (+ wrapper mirrors, byte-identical) | `$HOME/.copilot/installed-plugins/agent-plugins/<plugin>` |
| `plugins/vesma/vscode/mcp.json` (+ wrapper mirror) | `$HOME/.copilot/installed-plugins/agent-plugins/vesma` |
| `plugins/google-workspace/vscode/mcp.json` (+ wrapper mirror; 9 services) | `$HOME/.copilot/installed-plugins/agent-plugins/google-workspace` |
| `plugins/vesma/pi/mcp.json` | `$HOME/.pi/agent/plugins/vesma` → `$HOME/.pi/plugins/vesma` |
| `plugins/vesma/hermes/mcp.json` | `$HOME/.hermes/plugins/vesma` → `$HOME/.hermes/agent-plugins/vesma` |
| `plugins/vesma/qwen/qwen-extension.json` | `$HOME/.qwen/extensions/vesma` → `$HOME/.qwen/extensions/installed/vesma` |

sculta (`npx`) untouched everywhere; zcode variants untouched (`${ZCODE_PLUGIN_ROOT}` resolves). Wrapper mirrors (`vscode/plugins/<p>/…`) stay byte-identical to their payloads per the existing mirror contract.

### 3. Enforcement: the validate.py portability gate

`tools/validate.py` carries an ERROR-level gate `mcp-command-portability` over ALL plugins × five surfaces (`vscode/mcp.json`, `pi/mcp.json`, `hermes/mcp.json`, `qwen/qwen-extension.json`, `zcode/.zcode-plugin/plugin.json`): `command` must not start with `./`, `../` or `/`; no `args` element may start with `./` or `../`, or end in `.sh` while containing `/` without a leading `$` (variable-rooted args stay legal). Failures print `mcp-command-portability: <file> <server> <field> <value>` and exit non-zero.

The launch-path gates additionally accept the `bash -c` shell-program form: the `-c` program is a shell program, not a packaging path — the static checks are `..` traversal and foreign `${...}` tokens (only `PLUGIN_ROOT`-rooted tokens, bare or with a bash `:-default`, are allowed). The runtime gate for the form is the naive-host spawn probe: staged install root, throwaway `HOME`, `cwd="/"`, `env={"PATH":"/usr/bin:/bin"}` — the launcher must start or fail with its own named error, never the spawner's `entity not found`.
