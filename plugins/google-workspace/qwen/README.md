# Google Workspace MCP — Qwen Code channel

Native qwen-extension form of the google-workspace hub plugin:
`qwen-extension.json` + `skills/` + `mcp/run.sh` and the `mcp/auth.sh`
helper. Qwen Code loads this shape natively — the manifest declares the nine
stdio MCP servers and the skills directory; `commands`/`agents` keys are
omitted because this package ships neither (no dead declarations).

## Requirements

- **Qwen Code** with Node.js **>= 22** and tool grammar v0.29+.
- bash + any Node.js runtime on `PATH` with `npx`/`npm` (the `mcp-remote`
  bridge is **not vendored** in this channel package; `mcp/run.sh` resolves
  `npx-cli.js` from `PATH` and runs `npx -y mcp-remote@0.17.2` — the first
  launch downloads the bridge).
- A browser for the first Google sign-in; ports 3334–3342 free at sign-in
  time (one OAuth-callback port per service).

## Install

From a clone of the hub (local-path install of the extension directory):

```bash
qwen extensions install ./plugins/google-workspace/qwen
```

Requires Node.js **>= 22** for Qwen Code itself, and tool grammar v0.29+
(names of the 0.28 generation are rejected at runtime). The marketplace
selector (`qwen extensions install <marketplace-github-url>:<plugin>`) — the
per-plugin install path from one monorepo — **requires a hub-side
`marketplace.json`**, a follow-up once the upstream marketplace schema is
verified (the docs postulate Claude Code Marketplace compatibility but do
not spell out the exact fields). A plain
`qwen extensions install vesmaro/agent-plugins` would NOT work — a git
install always takes the repository root, and the hub root carries no
`qwen-extension.json`.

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

`mcpServers` in `qwen-extension.json` loads at startup: nine stdio servers
(`gmail`, `drive`, `calendar`, `docs`, `sheets`, `slides`, `chat`, `tasks`,
`people`), each running `mcp/run.sh <service>` through a self-locating
`bash -c` chain (`${PLUGIN_ROOT}`, then
`~/.qwen/extensions/google-workspace` and
`~/.qwen/extensions/installed/google-workspace`); `discoveryTimeoutMs:
120000`.

Caveat: relative `command` resolution inside an installed extension is **not
documented by Qwen Code**; if the server fails to start, the documented
fallback is the `${extensionPath}` token, which expands to the absolute
install path:

```json
"command": "${extensionPath}/mcp/run.sh",
"args": ["gmail"]
```

## Secrets

To pass a user variable through to the stdio server, declare a whole-value
passthrough in the server's `env` block — the Qwen-documented form is
`"NAME": "$NAME"` (e.g. `"GW_CLIENT_ID": "$GW_CLIENT_ID"`). Literal
credentials in the manifest are forbidden (the validator fails them). The
launcher already reads the secrets env-file above; tokens stay locally in
`~/.mcp-auth/` (700).

## Skills

`google-workspace-setup` — full Google Cloud Console walkthrough (APIs,
consent screen, OAuth client, redirect URIs) and diagnostics — byte-identical
copy of the zcode-channel sibling. Extension skills load namespaced — e.g.
`google-workspace:google-workspace-setup`.

## Updating

```bash
qwen extensions update google-workspace     # or: qwen extensions update --all
```

For a local-path install the update re-reads the directory; the manifest
`version` field is cosmetic for non-npm sources (a git install always treats
HEAD as the latest version).
