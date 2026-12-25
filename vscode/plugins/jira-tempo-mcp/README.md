# Jira Tempo MCP (VS Code Copilot plugin)

**Self-hosted Jira (Server / Data Center) + Tempo Timesheets directly in VS Code Copilot**, powered by the [jira-tempo-mcp](https://github.com/Korrnals/jira-tempo-mcp) MCP server (PyPI package `jira-tempo-mcp`).

## What you get

- **MCP server `jira-tempo`** (stdio): worklog listing/aggregation, time logging (single entry or a confirmed batch with summary comments), weekly / team / by-tasks report generators (txt/md/json), issue creation from task templates, JQL search, week-status and report-gap checks.
- **`JTM: Jira Tempo Reports` specialist agent** - picks report type + format + period, calls the generator, saves the file and reports the path; also handles time tracking and task creation.
- **Skills**: `jira-tempo-setup` (first-run connection) and `jira-tempo-reports` (report behavior layer over the bundled `JTM_AGENT.md` knowledge document).

## Requirements

- A self-hosted **Jira Server / Data Center** with **Tempo Timesheets** (Jira Cloud is not supported).
- Python ≥ 3.11. The plugin is self-contained: it self-installs the `jira-tempo-mcp` server on first MCP start (server version pinned by the launcher, first start ~10–30 s) into `~/.local/share/jira-tempo-mcp/.venv`; the launcher first resolves an existing binary in order `JTM_BIN` → pipx venv (`~/.local/pipx/venvs/jira-tempo-mcp/`) → the official curl-installer venv → `PATH`.
- A Jira **Personal Access Token**; a Tempo API token is optional (tempo-specific tools only).

## Setup (5 minutes)

1. Install the server:

   ```bash
   pipx install jira-tempo-mcp
   # or: pip install jira-tempo-mcp
   # or the official installer:
   curl -fsSL https://raw.githubusercontent.com/Korrnals/jira-tempo-mcp/main/scripts/install.sh | bash
   ```

2. Create the tokens:
   - Jira: **Profile → Personal Access Tokens → Create token**;
   - Tempo (optional): **Tempo → Settings → API integration**.

3. **Set the environment variables** (VS Code Agent Plugins have no per-plugin config store - the server reads credentials from its process environment). Export them so the VS Code process sees them (e.g. in the shell profile that launches VS Code), then restart VS Code:

   | Variable | Value | Required |
   |---|---|---|
   | `JIRA_BASE_URL` | Base URL of your Jira, e.g. `https://jira.example.com` | yes |
   | `JIRA_USER` | Your Jira username (owner of the PAT) | yes |
   | `JIRA_PAT` | The Jira Personal Access Token | yes |
   | `TEMPO_API_TOKEN` | Tempo API token (empty = tempo-specific tools off) | no |
   | `JIRA_TIMEZONE` | IANA timezone for worklog dates, e.g. `Europe/Berlin` | no |
   | `LOG_LEVEL` | `DEBUG` / `INFO` / `WARNING` / `ERROR` (default `INFO`) | no |
   | `JTM_BIN` | Explicit path to the `jira-tempo-mcp` binary (override) | no |

   The launcher fail-fasts before server start when any of `JIRA_BASE_URL` / `JIRA_USER` / `JIRA_PAT` is missing and names the checked variables in its message. The `jira-tempo-setup` skill (installed with this plugin) walks through every step inside the chat.

4. Verify: ask the agent for `health_check` or a weekly report.

## How the launcher works

`mcp.json` starts the server as `command: ${PLUGIN_ROOT}/mcp/run.sh`. The launcher resolves an installed `jira-tempo-mcp` binary (cascade above); when none is found, it self-installs the server on first start (version pinned by the launcher, ~10–30 s once) into `~/.local/share/jira-tempo-mcp/.venv`. It then checks the required credentials, and `exec`s `jira-tempo-mcp serve` - the stdio MCP mode of the package.

### Compatibility note (${PLUGIN_ROOT})

VS Code's [agent plugin reference](https://code.visualstudio.com/docs/agents/reference/agent-plugin-reference) documents the expansion this plugin relies on: "VS Code expands the token at runtime and also sets it as an environment variable in the hook or server process", and for MCP configuration - "VS Code expands this token in the following fields: command: the executable path", plus `args`, `cwd`, `env`, `envFile`. The launcher therefore does not depend on the working directory and re-derives its own plugin directory from `$BASH_SOURCE` as a fallback.

## Security

- Tokens are **never stored in this repository** - they travel as environment variables of the VS Code process and are passed to the server process via its environment, never logged into the MCP channel. If a token was ever echoed into chat or logs, rotate it in Jira.
- The server talks to your Jira/Tempo over HTTPS from your machine - no third-party relay.
- The specialist agent's writes are scoped: worklog creation and issue creation only - no updates or deletes.

## Updating

`pipx upgrade jira-tempo-mcp` (or re-run the one-liner installer), then restart VS Code. This plugin wrapper is hand-maintained and versioned in lockstep with the server product; the hub copy may lag a fresh server release until the next sync.
