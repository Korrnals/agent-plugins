# Google Workspace MCP (VS Code Copilot plugin)

Gmail, Drive, Calendar, Docs, Sheets, Slides, Chat, Tasks and People in VS Code Copilot, powered by **Google's official remote MCP servers** through a bundled [mcp-remote](https://www.npmjs.com/package/mcp-remote) bridge (0.17.2, vendored - no network install at start).

## What you get

- **Nine MCP servers** (stdio, one per service): `gmail`, `drive`, `calendar`, `docs`, `sheets`, `tasks`, `slides`, `chat`, `people`. Each runs `mcp/run.sh <service>` via a thin `run-<service>.sh` stub.
- **OAuth handled for you**: one-time browser sign-in, `access_type=offline` + `prompt=consent` are baked in, so refresh tokens are issued and the sign-in does not expire hourly.
- **`google-workspace-setup` skill** - full Google Cloud Console walkthrough (APIs, consent screen, OAuth client, redirect URIs) and diagnostics.
- **Destructive tools disabled out of the box**: `trash_*,mark_*_spam,create_filter`. Leave `GW_DISABLED_TOOLS` unset to keep this default mask; set it to an explicitly empty value to disable the mask entirely (any other set of comma-separated wildcards in the creds file overrides the default).

## Requirements

- bash + any Node.js runtime on `PATH` (or point `GW_NODE` at one).
- Ports **3334-3342** free at sign-in time (one OAuth-callback port per service: gmail 3334, drive 3335, calendar 3336, docs 3337, sheets 3338, tasks 3339, slides 3340, chat 3341, people 3342).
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

Values: create an OAuth client in Google Cloud Console (type **Web application**, toggle **"Use this client for an AI-powered agent"** ON, redirect URIs per the table in the `google-workspace-setup` skill). The wrapper's `run.sh` sources this file automatically when `GW_CLIENT_ID`/`GW_CLIENT_SECRET` are not already in the environment (override the location with `GW_SECRETS_FILE`; the `auth.sh` re-auth script uses `GW_OAUTH_ENVFILE`).

Restart VS Code after filling the file - the Google sign-in opens in your browser automatically when a service starts. Manual re-auth anytime: `bash <plugin>/mcp/auth.sh`.

## Token cache (shared with the zcode harness)

Tokens are cached in `~/.mcp-auth/` (mcp-remote's standard cache, permission hardened by the launcher). The cache is **shared with the zcode harness's google-workspace plugin**: one browser sign-in covers both harnesses, and re-auth in one refreshes the tokens the other uses.

Client credentials are written per-service to `~/.config/google-workspace/<service>-client.json` (0600, atomic write) - the secret never appears in the process list.
