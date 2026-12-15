---
name: google-workspace-setup
description: Setup and operation guide for the google-workspace plugin in VS Code - creating the Google Cloud OAuth client, redirect URIs per service, enabling extra services (Drive, Calendar, Docs...), toggling tools on/off, and diagnosing OAuth problems (expired sign-in, access denied). Use on first plugin setup, when enabling another Google service, on auth failures, or when changing which tools the agent can use.
---

# Google Workspace MCP in VS Code

This plugin connects Google's official remote MCP servers (GA: Gmail, Drive, Calendar, Docs, Sheets, Slides, Chat, Tasks, People) through an mcp-remote bridge that handles OAuth and automatic token refresh. Destructive tools are disabled by the `--ignore-tool` filter: a disabled tool disappears from the agent's toolset and its calls are blocked.

VS Code has no per-plugin config UI — the OAuth credentials come from a secrets env-file, not from plugin settings.

## First-time setup (once)

1. **Google Cloud Console** → pick or create a project (one project serves all services).
2. Enable both APIs (one click each, deep links into your project):
   - https://console.cloud.google.com/apis/library/gmail.googleapis.com?project=PROJECT_ID
   - https://console.cloud.google.com/apis/library/gmailmcp.googleapis.com?project=PROJECT_ID
   Note: the OAuth consent screen lives in a separate product now - **Google Auth Platform** (not in the dashboard Quick access tiles).
3. **OAuth consent screen** = Google Auth Platform: https://console.cloud.google.com/auth?project=PROJECT_ID - Get started, type External, app name + your email, Create; add your account under Audience - Test users. (Google Auth Platform → Branding): app name, support email, type External; add your account under Audience → Test users.
4. **Clients → Create Client**: type **Web application**, enable **"Use this client for an AI-powered agent"** — required, Google rejects requests without it. One client works for all services.
5. **Redirect URI**: add one row per service you plan to enable (adding all nine at once is fine).

| Service | Redirect URI | Server status |
|---|---|---|
| gmail | `http://localhost:3334/oauth/callback` | GA |
| drive | `http://localhost:3335/oauth/callback` | GA |
| calendar | `http://localhost:3336/oauth/callback` | GA |
| docs | `http://localhost:3337/oauth/callback` | GA |
| sheets | `http://localhost:3338/oauth/callback` | GA |
| tasks | `http://localhost:3339/oauth/callback` | GA |
| slides | `http://localhost:3340/oauth/callback` | GA |
| chat | `http://localhost:3341/oauth/callback` | GA |
| people | `http://localhost:3342/oauth/callback` | GA (no form elicitation) |

6. Create the secrets env-file `~/.secrets/google-workspace-oauth.env` (chmod 600) with the credentials:
   ```
   GW_CLIENT_ID=…apps.googleusercontent.com
   GW_CLIENT_SECRET=GOCSPX-…
   GW_DISABLED_TOOLS=trash_*,mark_*_spam,create_filter
   ```
   (`GW_DISABLED_TOOLS` is optional; the masks work exactly as described below. Override the file location with `GW_OAUTH_ENVFILE` for `mcp/auth.sh` or `GW_SECRETS_FILE` for the launcher.)
7. Restart the VS Code window. **The Google sign-in opens in your browser automatically** when a service starts → sign in → grant scopes. After that the token refreshes itself (`access_type=offline` + `prompt=consent` are baked into the launcher).
8. Re-auth without restarting the window: run `bash <plugin>/mcp/auth.sh` — the script reads the same env-file, opens the browser sign-in and waits for the token in `~/.mcp-auth`. Re-running the sign-in by restarting the window works too.

## Enabling additional services

All nine servers are declared in the plugin's `mcp.json`. Only `gmail` is required up front; every other service uses the same OAuth client — add its redirect URI row (table above) and restart the VS Code window. The service's own sign-in opens on first use; once tokens are cached, reconnects are fast.

## Disabling / enabling tools

The `GW_DISABLED_TOOLS` env-file entry takes comma-separated wildcard masks and applies to every service in the plugin (a mask that matches nothing simply does nothing). Leaving `GW_DISABLED_TOOLS` unset keeps the default mask (`trash_*,mark_*_spam,create_filter`); setting it to an explicitly empty value disables the mask entirely. A custom value replaces the default mask entirely; to also block sending, list the extra masks together with the preset: `trash_*,mark_*_spam,create_filter,send_message,reply,forward`. Changes apply on the next window restart.

- **Deleting mail:** `trash_*` (restore via `untrash_*` stays available)
- **Spam:** `mark_*_spam`
- **Inbox filters:** `create_filter`
- **Outbound mail:** `send_message`, `reply`, `forward`
- **Read-only Gmail:** `label_*`, `unlabel_*`, `update_*`, `create_*`, `trash*`, `mark_*_spam`, `unmark_*_spam`, `untrash_*`, `apply_*`, `send_message`, `reply`, `forward`

Exact tool names after connecting: ask the agent for the server's `tools/list`. Google adds tools over time — wildcard patterns keep covering them automatically.

## Diagnostics

- **What exactly runs** — `GW_DRY_RUN=1 GW_CLIENT_ID=… GW_CLIENT_SECRET=… mcp/run.sh gmail` prints the full command and exits without writing anything.
- **Sign-in expires every hour** — Google did not issue a refresh token. The launcher always sends `access_type=offline` + `prompt=consent`; if a session is still single-use, delete the token cache `~/.mcp-auth/` and sign in again.
- **Requests rejected / invalid client** — check the "Use this client for an AI-powered agent" toggle on the OAuth client and that the redirect URI matches the table.
- **Timeout at server start** — that's the first sign-in: complete it in the browser; the server timeoutMs is 120 s and reconnects are fast once tokens are cached.
- **Tools missing** — check the server is connected in the MCP servers list; for mcp-remote logs add a `--debug` flag in `run.sh` (log lands in `~/.mcp-auth/`).
- **OAuth never completes / EADDRINUSE** — during sign-in the service port (3334–3342) must be free: two different services can sign in simultaneously, two sign-ins of the same service cannot.

## Security

Google warns about **indirect prompt injection**: email/file content may contain instructions the agent could take as commands. Practices: keep destructive tools disabled; Gmail's sensitive operations are confirmed by server-side form elicitation (a confirmation dialog in the chat client); People does not use elicitation (Classroom is not part of this plugin). Do not connect your mailbox to sessions running untrusted code.
