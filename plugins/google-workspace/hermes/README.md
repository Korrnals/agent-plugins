# Google Workspace MCP — Hermes channel

Portable Agent Plugins v1.0.0 form of the google-workspace hub plugin:
`plugin.json` + `skills/` + root `mcp.json` (stdio) + `mcp/run.sh` and the
`mcp/auth.sh` helper. The portable adapter covers exactly these components —
this instance intentionally ships **no `agents/` and no `commands/`** (no
Hermes channel equivalent).

## Requirements

- bash + any Node.js runtime on `PATH` with `npx`/`npm` (the `mcp-remote`
  bridge is **not vendored** in this channel package; `mcp/run.sh` resolves
  `npx-cli.js` from `PATH` and runs `npx -y mcp-remote@0.17.2` — the first
  launch downloads the bridge).
- A browser for the first Google sign-in; ports 3334–3342 free at sign-in
  time (one OAuth-callback port per service).

## Install

Direct git distribution from the hub (subdirectory install — Hermes downloads
only that folder):

```bash
hermes plugins install vesmaro/agent-plugins/plugins/google-workspace/hermes
hermes plugins enable google-workspace
```

`install` prompts `Enable 'name' now? [y/N]` (defaults to no); use `--enable`
or `--no-enable` for scripted installs. Local fallback: copy this directory
into `~/.hermes/plugins/google-workspace/` and run `hermes plugins enable google-workspace` (self-cloned
dirs can be tracked with `hermes plugins adopt google-workspace`). Validate a local tree
headlessly with `hermes plugins validate <path>` or
`hermes plugins doctor <path> --ci`.

## Credentials

The launcher reads the house secrets env-file
`~/.secrets/google-workspace-oauth.env` (override: `GW_SECRETS_FILE`) when
`GW_CLIENT_ID` / `GW_CLIENT_SECRET` are not already in the environment:

```bash
mkdir -p ~/.secrets && chmod 700 ~/.secrets
cat > ~/.secrets/google-workspace-oauth.env <<'EOF'
GW_CLIENT_ID=…apps.googleusercontent.com
GW_CLIENT_SECRET=GOCSPX-…
GW_DISABLED_TOOLS=trash_*,mark_*_spam,create_filter
EOF
chmod 600 ~/.secrets/google-workspace-oauth.env
```

Create the OAuth client per the `google-workspace-setup` skill (type Web
application, redirect URI `http://localhost:3334/oauth/callback` for gmail,
toggle "Use this client for an AI-powered agent" ON). Destructive tools stay
disabled by default (`trash_*,mark_*_spam,create_filter`); `GW_DISABLED_TOOLS`
replaces the mask.

## MCP server

The root `mcp.json` loads when the package is **enabled**: nine stdio servers
(`gmail`, `drive`, `calendar`, `docs`, `sheets`, `slides`, `chat`, `tasks`,
`people`), each running `mcp/run.sh <service>` through a self-locating
`bash -c` chain (`${PLUGIN_ROOT}`, then
`~/.hermes/plugins/google-workspace` and
`~/.hermes/agent-plugins/google-workspace`; `timeoutMs: 30000`).

Caveat: relative command resolution inside a portable package is **not
documented by Hermes**; if the server fails to start, the verified fallback
is a native entry in `~/.hermes/config.yaml`:

```yaml
mcp_servers:
  gmail:
    command: "bash"
    args: ["<installed-plugin-path>/mcp/run.sh", "gmail"]
```

## Secrets

Portable MCP `env` values are visible package data — **do not place
credentials in `mcp.json`** (Hermes documents this explicitly). Keep
`GW_CLIENT_ID` / `GW_CLIENT_SECRET` in the secrets env-file above (600),
never in the manifest; tokens stay locally in `~/.mcp-auth/` (700).

## Skills

`google-workspace-setup` — full Google Cloud Console walkthrough (APIs,
consent screen, OAuth client, redirect URIs) and diagnostics — byte-identical
copy of the zcode-channel sibling.
