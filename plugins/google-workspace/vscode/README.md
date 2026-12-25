# Google Workspace MCP (VS Code)

Gmail, Drive, Calendar, Docs, Sheets, Slides, Chat, Tasks and People in VS Code, powered by **Google's official remote MCP servers** through a bundled [mcp-remote](https://www.npmjs.com/package/mcp-remote) bridge (0.17.2, vendored — no network install at start).

**One-time setup: ~5 minutes in Google Cloud Console + one secrets file.** After that, the sign-in happens in your browser automatically and tokens refresh themselves.

## What you get

- **Nine MCP servers** (stdio, one per service): `gmail`, `drive`, `calendar`, `docs`, `sheets`, `tasks`, `slides`, `chat`, `people`. Each runs `mcp/run.sh <service>`.
- **OAuth handled for you**: one-time browser sign-in, `access_type=offline` + `prompt=consent` are baked in, so refresh tokens are issued and the sign-in does not expire hourly.
- **`google-workspace-setup` skill** — full Google Cloud Console walkthrough (APIs, consent screen, OAuth client, redirect URIs) and diagnostics.
- **Destructive tools disabled out of the box**: `trash_*,mark_*_spam,create_filter` (overridable via `GW_DISABLED_TOOLS` in the creds file).

## How it works

```
VS Code ⇄ local bridge (mcp-remote, port 3334) ⇄ Google remote MCP servers
```

The bridge runs on **your machine** and listens on `http://localhost:3334/oauth/callback`. Google returns you to that address after the sign-in — that is why you register it as a **redirect URI** in your Google OAuth client (see the `google-workspace-setup` skill for the per-service table). Nothing is hosted anywhere; your tokens stay on this machine (`~/.mcp-auth/`, permission 700).

## Install

Install from the VS Code marketplace binding of this repo: Command Palette (`Ctrl+Shift+P`) → **Chat: Open Customizations** → **Plugins** → **Configure Marketplaces** → **Add Marketplace** → `https://github.com/Korrnals/agent-plugins`, then **Install** next to Google Workspace MCP and open a new chat.

> **Шаг после установки плагина** (сборки VS Code, где инсталлятор сносит
> точечный `.mcp.json`, а discovery читает только его):
> `python3 ~/.copilot/installed-plugins/agent-plugins/google-workspace/mcp/vscode-mcp-bridge.py sync`
> → перезагрузить окно. Снятие: та же команда с `remove` вместо `sync`.

## Requirements

- bash + any Node.js runtime on `PATH` (or point `GW_NODE` at one).
- Ports **3334–3342** free at sign-in time (one OAuth-callback port per service: gmail 3334, drive 3335, calendar 3336, docs 3337, sheets 3338, tasks 3339, slides 3340, chat 3341, people 3342).
- A browser for the first Google sign-in.

## Setup: the creds env-file (required)

VS Code has no per-plugin config UI, so credentials come from a secrets env-file (house pattern):

```bash
mkdir -p ~/.secrets && chmod 700 ~/.secrets
cat > ~/.secrets/google-workspace-oauth.env <<'EOF'
GW_CLIENT_ID=…apps.googleusercontent.com
GW_CLIENT_SECRET=GOCSPX-…
GW_DISABLED_TOOLS=trash_*,mark_*_spam,create_filter
EOF
chmod 600 ~/.secrets/google-workspace-oauth.env
```

Values: create an OAuth client in Google Cloud Console (type **Web application**, toggle **"Use this client for an AI-powered agent"** ON, redirect URIs per the table in the `google-workspace-setup` skill). The launcher reads this file automatically when `GW_CLIENT_ID`/`GW_CLIENT_SECRET` are not already in the environment (override the location with `GW_SECRETS_FILE`; the `auth.sh` re-auth script uses `GW_OAUTH_ENVFILE`).

Restart VS Code after filling the file — the Google sign-in opens in your browser automatically when a service starts. Manual re-auth anytime: `bash <plugin>/mcp/auth.sh`.

## Enabling more services (Drive, Calendar, …)

All nine servers are declared in the plugin's `mcp.json`. Only Gmail's redirect URI is required up front; to activate another service, add its redirect URI row to the same OAuth client in Google Cloud Console — the table for all nine ports is in the `google-workspace-setup` skill. Restart the VS Code window after editing the client; the service's own sign-in opens on first use.

## Security by default

Destructive tools are **disabled out of the box**: `trash_*` (delete mail), `mark_*_spam`, `create_filter` (inbox auto-rules). A disabled tool is invisible to the agent and its calls are blocked. Leaving `GW_DISABLED_TOOLS` unset keeps this default mask; setting it to an explicitly empty value disables the mask entirely. A custom `GW_DISABLED_TOOLS` value in the creds env-file (comma-separated wildcards) replaces the default mask entirely; to also block sending, list the extra masks together with the preset: `trash_*,mark_*_spam,create_filter,send_message,reply,forward`.

Tokens are stored locally only: refresh tokens in `~/.mcp-auth/` (permission 700), client credentials per-service in `~/.config/google-workspace/<service>-client.json` (0600, atomic write — the secret never appears in the process list). The token cache is **shared with the zcode harness's google-workspace plugin**: one browser sign-in covers both harnesses, and re-auth in one refreshes the tokens the other uses. Revoke access anytime at [myaccount.google.com/permissions](https://myaccount.google.com/permissions).

Beware of **indirect prompt injection**: email content can contain instructions. Keep destructive tools disabled and review the agent's actions.

## Updating

The `mcp-remote` bridge is vendored into the plugin (version pinned) — updates ship with marketplace releases. Update the plugin from the marketplace the same way you installed it (Plugins view → **Update**).
