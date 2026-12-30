# Google Workspace MCP — Pi channel

Pi-package form of the google-workspace hub plugin (skills + MCP reference).
This is an **agent-less** package: it declares `pi.skills` only — no
`pi.subagents.agents`, no extensions.

## Requirements

- bash + any Node.js runtime on `PATH` with `npx`/`npm` (the `mcp-remote`
  bridge is **not vendored** in this channel package; `mcp/run.sh` resolves
  `npx-cli.js` from `PATH` and runs `npx -y mcp-remote@0.17.2` — the first
  launch downloads the bridge).
- A browser for the first Google sign-in; ports 3334–3342 free at sign-in
  time (one OAuth-callback port per service).

## Install

Primary (works today, from a clone of the hub):

```bash
pi install ./plugins/google-workspace/pi
```

An npm form (`pi install npm:…`) is not published: wrapper packages of the
hub are distributed from the repository. Local packages are loaded from the
resolved path without copying and are identified by the resolved absolute
path.

## Credentials

Pi has no per-plugin configuration UI, so the launcher reads the house
secrets env-file `~/.secrets/google-workspace-oauth.env` (override:
`GW_SECRETS_FILE`) when `GW_CLIENT_ID` / `GW_CLIENT_SECRET` are not already
in the environment:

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

A Pi package **cannot declare MCP servers** (there is no `pi.mcp` key — MCP
configuration lives only in `~/.pi/agent/mcp.json` (user) or `.pi/mcp.json`
(project, after project trust)). The `mcp.json` in this directory is a
**reference artifact** in Pi-native form: merge its `mcpServers` block into
your `mcp.json` by hand.

The reference manifest declares all nine servers (`gmail`, `drive`,
`calendar`, `docs`, `sheets`, `slides`, `chat`, `tasks`, `people`); each
entry passes its service name to `mcp/run.sh` through a self-locating
`bash -c` chain (`${PLUGIN_ROOT}`, then
`~/.pi/agent/plugins/google-workspace` and
`~/.pi/plugins/google-workspace`). Merge the `mcpServers` block into
`~/.pi/agent/mcp.json` as-is. Manual re-auth helper `mcp/auth.sh` is carried
over from the zcode sibling; the primary flow in this channel is the
automatic browser sign-in on first server start after filling the env-file.

## Skills

`google-workspace-setup` — full Google Cloud Console walkthrough (APIs,
consent screen, OAuth client, redirect URIs) and diagnostics. Pi loads package skills 1:1 from the Agent Skills spec; `allowed-tools`
frontmatter is parsed but ignored by Pi.

## Updating

`pi update --extensions` reconciles package installations. Note: packages that
provide only skills (no extensions) do **not** appear in Pi's "Extension
Updates" changelog UI — bump the version and run the update command
explicitly.
