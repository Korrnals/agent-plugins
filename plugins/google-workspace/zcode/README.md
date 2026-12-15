# Google Workspace MCP

Gmail, Drive, Calendar, Docs, Sheets, Slides, Chat, Tasks and People directly, powered by **Google's official remote MCP servers**.

**One-time setup: ~5 minutes in Google Cloud Console + 2 fields.** After that, the sign-in happens in your browser automatically and tokens refresh themselves.

---

## How it works

```
ZCode ⇄ local bridge (mcp-remote, port 3334) ⇄ Google remote MCP servers
```

The bridge runs on **your machine** and listens on `http://localhost:3334/oauth/callback`. Google returns you to that address after the sign-in — that is why you register it as a **redirect URI** in your Google OAuth client (Step 3 below). Nothing is hosted anywhere; your tokens stay on this machine (`~/.mcp-auth/`, permission 700).

---

## Setup — click by click

Open [console.cloud.google.com](https://console.cloud.google.com) and select (or create) a project. Note its **Project ID** shown on the welcome page — the links below use `PROJECT_ID`; replace it, or just navigate inside the console with the right project selected.

### Step 1 — Enable two APIs (one click each)

- [Enable Google Mail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com?project=PROJECT_ID) → press **Enable**
- [Enable Gmail MCP API](https://console.cloud.google.com/apis/library/gmailmcp.googleapis.com?project=PROJECT_ID) → press **Enable**

### Step 2 — Configure the consent screen (Google Auth Platform)

> The consent screen lives in a separate product now — **Google Auth Platform** — it is *not* in the dashboard Quick access tiles.

- Open [Google Auth Platform](https://console.cloud.google.com/auth?project=PROJECT_ID) → **Get started**
- Type **External**, app name (anything, e.g. `ZCode`), your email → **Create**
- **Audience → Test users → Add users** → add your Gmail address

### Step 3 — Create the OAuth client

- Open [Clients → Create client](https://console.cloud.google.com/auth/clients/create?project=PROJECT_ID)
- **Application type:** `Web application`
- **Authorized redirect URIs → Add URI** → paste:
  ```
  http://localhost:3334/oauth/callback
  ```
  ← *this* is where the "localhost link" goes: it tells Google where to return your browser after sign-in. Our local bridge listens there.
- Find the toggle **"Use this client for an AI-powered agent"** and turn it ON (bottom of the form; if you don't see it there, open the created client's page — the toggle is in its details). Google rejects agent requests without it.
- **Create** → copy the **Client ID** (`…apps.googleusercontent.com`) and **Client Secret** (`GOCSPX-…`)

### Step 4 — Paste into ZCode

**Settings → Plugins → Google Workspace MCP → Configuration** (bottom of the plugin page):

- `Google OAuth Client ID` ← paste Client ID
- `Google OAuth Client Secret` ← paste Client Secret
- **Save configuration** → **restart the session**

The Google sign-in opens in your browser automatically → approve → done. To add the redirect URIs for other services later, see [Enabling more services](#enabling-more-services-drive-calendar-).

### Re-auth (manual, without restart)

Run the `/google-workspace-auth` command in any session — it re-opens the browser sign-in and waits for the token.

---

## Enabling more services (Drive, Calendar, …)

Gmail starts out of the box; the other eight servers ship disabled (`enabled: false` on their entries in the plugin's `.zcode-plugin/plugin.json`). Enabling a service means flipping its `enabled` flag to `true` in the plugin's `.zcode-plugin/plugin.json` (advanced; survives until the next plugin update re-copies it) — a friendlier per-service toggle in Configuration is a known ask. Every service uses the same OAuth client, so besides the flag the only per-service step is registering its redirect URI row in the same Google Cloud Console OAuth client (Gmail's `:3334` row from Step 3 is required up front):

| Service | Redirect URI |
|---|---|
| drive | `http://localhost:3335/oauth/callback` |
| calendar | `http://localhost:3336/oauth/callback` |
| docs | `http://localhost:3337/oauth/callback` |
| sheets | `http://localhost:3338/oauth/callback` |
| tasks | `http://localhost:3339/oauth/callback` |
| slides | `http://localhost:3340/oauth/callback` |
| chat | `http://localhost:3341/oauth/callback` |
| people | `http://localhost:3342/oauth/callback` |

The credentials pasted in Step 4 (plugin Configuration) are shared by all nine services — no per-service config entries are needed. After enabling a service (flag flip) and restarting the session, its own Google sign-in opens on first use. The same table with per-service GA status is in the `google-workspace-setup` skill.

## Security by default

Destructive tools are **disabled out of the box**: `trash_*` (delete mail), `mark_*_spam`, `create_filter` (inbox auto-rules). A disabled tool is invisible to the agent and its calls are blocked. Configure your own set in the plugin's `Disabled tools` setting (comma-separated wildcards). The field replaces the preset entirely; the preset is: `trash_*,mark_*_spam,create_filter` — to also block sending, list the extra masks together with the preset: `trash_*,mark_*_spam,create_filter,send_message,reply,forward`. Clearing the `Disabled tools` field removes the mask entirely — unset or empty means nothing is blocked, the out-of-the-box defaults included: the defaults are the field's preset value and apply only while the field is untouched.

Tokens are stored locally only: refresh tokens in `~/.mcp-auth/` (permission 700), client credentials in the plugin's sensitive configuration. Revoke access anytime at [myaccount.google.com/permissions](https://myaccount.google.com/permissions).

Beware of **indirect prompt injection**: email content can contain instructions. Keep destructive tools disabled and review the agent's actions.

## Requirements

- bash + any Node.js runtime (no Node? the plugin falls back to a bundled Electron runtime)
- A browser for the first Google sign-in; ports 3334–3342 free at sign-in time
- Windows: via WSL/Git Bash

## Updating

The `mcp-remote` bridge is vendored into the plugin (version pinned) — updates ship with marketplace releases. In ZCode: **Plugin Management → Refresh / Update**.
