---
name: jira-tempo-setup
description: Set up the jira-tempo-mcp plugin — install the server package, create a Jira Data Center Personal Access Token and (optionally) a Tempo API token, set the required environment variables, restart and verify the connection. Apply when the jira-tempo MCP server fails to start, the launcher reports missing credentials or a missing binary, or the user asks to connect Jira/Tempo.
---

# jira-tempo-setup — connect the Jira Tempo MCP plugin

The **plugin does not vendor the server**. Its launcher (`mcp/run.sh`)
resolves an installed `jira-tempo-mcp` binary (override `JTM_BIN` →
pipx venv → the official curl-installer venv → `PATH`), checks the
three required credentials, and starts `jira-tempo-mcp serve` (stdio).
This skill covers the whole path: package → tokens → environment
variables → verify.

## When to apply

- The jira-tempo MCP server fails to start or the VS Code log (MCP
  output channel) shows the launcher's «not found» / «credentials not
  set» messages.
- The user asks to connect self-hosted Jira / Tempo to VS Code.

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
   **Create token** → name it (e.g. `vscode`), copy the value
   immediately — it is shown once.

3. **Create a Tempo API token** (optional, for tempo-specific tools):
   Tempo → **Settings → API integration** → create a token. Skip if
   you only use Jira-native worklogs and the report generators.

4. **Set the environment variables** — the launcher reads them from
   the environment of the VS Code process (e.g. `export` in the shell
   profile that launches VS Code, then restart VS Code):

   | Variable | Value | Required |
   |---|---|---|
   | `JIRA_BASE_URL` | Base URL of your Jira, e.g. `https://jira.example.com` | yes |
   | `JIRA_USER` | Your Jira username (owner of the PAT) | yes |
   | `JIRA_PAT` | The Personal Access Token from step 2 | yes |
   | `TEMPO_API_TOKEN` | Tempo API token from step 3 (empty = tempo tools off) | no |
   | `JIRA_TIMEZONE` | IANA timezone for worklog dates, e.g. `Europe/Berlin` | no |
   | `LOG_LEVEL` | `DEBUG` / `INFO` / `WARNING` / `ERROR` (default `INFO`) | no |
   | `JTM_BIN` | Explicit path to the `jira-tempo-mcp` binary (override) | no |

5. **Restart VS Code** (environment variables are read at process
   start).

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
token values), which environment variables are set (names only, never
values), and the verification result. If the launcher still cannot
find the binary, set the `JTM_BIN` override path or reinstall via
`pipx`.

## Anti-patterns

- Pasting the PAT into chat or logs — it lives in the environment of
  the VS Code process only; if one was echoed, rotate it in Jira.
- Committing tokens to any repository, including this one — the env
  vars are machine-local.
- Using a Jira Cloud API token — this server speaks PAT auth against
  Server/DC only.
- Pointing `JIRA_BASE_URL` at a proxy that strips `/rest/api/2` paths
  — the server calls REST and Tempo endpoints directly.
