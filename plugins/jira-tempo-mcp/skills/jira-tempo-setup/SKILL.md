---
name: jira-tempo-setup
description: Set up the jira-tempo-mcp plugin — install the server package, create a Jira Data Center Personal Access Token and (optionally) a Tempo API token, fill the six plugin configuration fields, restart and verify the connection. Apply when the jira-tempo MCP server fails to start, the launcher reports missing credentials or a missing binary, or the user asks to connect Jira/Tempo.
---

# jira-tempo-setup — connect the Jira Tempo MCP plugin

The **plugin does not vendor the server**. Its launcher (`mcp/run.sh`)
resolves an installed `jira-tempo-mcp` binary (override `JTM_BIN` →
pipx venv → the official curl-installer venv → `PATH`), checks the
three required credentials, and starts `jira-tempo-mcp serve` (stdio).
This skill covers the whole path: package → tokens → plugin settings →
verify.

## When to apply

- The jira-tempo MCP server fails to start or the ZCode log shows the
  launcher's «not found» / «credentials not set» messages.
- The user asks to connect self-hosted Jira / Tempo to ZCode.

## Prerequisites

- A **self-hosted Jira Server / Data Center** with Tempo Timesheets
  installed (cloud Jira is not supported by this server).
- Python ≥ 3.11 on this machine.

## Procedure

1. **Install the server package** (any one):

   ```bash
   pipx install jira-tempo-mcp          # recommended (isolated venv, on PATH)
   # or
   pip install jira-tempo-mcp
   # or the official installer (venv at ~/.local/share/jira-tempo-mcp/.venv):
   curl -fsSL https://raw.githubusercontent.com/Korrnals/jira-tempo-mcp/main/scripts/install.sh | bash
   ```

   Re-run `pipx upgrade jira-tempo-mcp` (or the one-liner) to update.

2. **Create a Jira Personal Access Token** (required):
   Jira web UI → your **Profile → Personal Access Tokens** →
   **Create token** → name it (e.g. `zcode`), copy the value
   immediately — it is shown once.

3. **Create a Tempo API token** (optional, for tempo-specific tools):
   Tempo → **Settings → API integration** → create a token. Skip if
   you only use Jira-native worklogs and the report generators.

4. **Fill the plugin settings** — Plugin Management →
   **jira-tempo-mcp → Configuration**, all six fields:

   | Field | Value |
   |---|---|
   | `jiraBaseUrl` | Base URL of your Jira, e.g. `https://jira.example.com` |
   | `jiraUser` | Your Jira username (owner of the PAT) |
   | `jiraPat` | The Personal Access Token from step 2 (sensitive) |
   | `tempoToken` | Tempo API token from step 3 (sensitive; empty = tempo tools off) |
   | `jiraTimezone` | IANA timezone for worklog dates, e.g. `Europe/Berlin` (optional) |
   | `logLevel` | `DEBUG` / `INFO` / `WARNING` / `ERROR` (default `INFO`) |

5. **Save configuration, then restart the session.**

6. **Verify**:

   ```bash
   jira-tempo-mcp --version    # binary resolves and runs
   jira-tempo-mcp serve        # logs "Starting jira-tempo-mcp for <your-jira-url>" on stderr, then speaks stdio JSON-RPC
   ```

   In-session: ask the agent to call `health_check` (or
   `get_current_user`) — a result with your Jira identity means the
   connection works. Report generation is the end-to-end check.

## Output

Report: install method used, which token(s) were created (never echo
token values), the six settings filled, and the verification result.
If the launcher still cannot find the binary, set the `JTM_BIN`
override path or reinstall via `pipx`.

## Anti-patterns

- Pasting the PAT into chat or logs — sensitive values go into the
  plugin configuration only; if one was echoed, rotate it in Jira.
- Using a Jira Cloud API token — this server speaks PAT auth against
  Server/DC only.
- Pointing `jiraBaseUrl` at a proxy that strips `/rest/api/2` paths —
  the server calls REST and Tempo endpoints directly.
