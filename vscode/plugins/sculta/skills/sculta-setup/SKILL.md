---
name: sculta-setup
description: Verify the Node.js >= 18 runtime for the sculta plugin, connect the stdio MCP server (npx -y -p sculta-3d sculta-mcp) and run a first health check. Apply when the sculta MCP server fails to start, node or npx is missing or older than 18, or the user asks to set up headless 3D modeling.
---

# sculta-setup — connect the Sculta 3D modeling MCP plugin

The plugin is a **thin wrapper**: it vendors nothing, needs no credentials
and exposes no configuration fields. The MCP client starts the upstream
server on demand with `npx -y -p sculta-3d sculta-mcp` (stdio); `npx`
fetches the public `sculta-3d` npm package on first use and reuses the
npm cache afterwards. The only real failure sources are a missing Node.js
runtime and a version older than the upstream `engines` floor.

## When to apply

- The sculta MCP server fails to start, or the log shows `npx` / `node`
  not found.
- Node.js is older than 18 (the upstream package requires `node >=18`).
- The user asks to connect Sculta 3D modeling for the first time.

## Procedure

1. **Check the runtime** (upstream requires Node.js >= 18):

   ```bash
   node --version   # expect v18.0.0 or newer
   npx --version
   ```

   If either is missing or too old, install or upgrade Node.js LTS
   (system package manager or <https://nodejs.org>), then re-check.

2. **Optional smoke test outside the agent session** — resolve the
   package and confirm the server binary exists:

   ```bash
   npx -y -p sculta-3d sculta-mcp < /dev/null
   ```

   A stdio MCP server started without input exits or idles waiting for
   MCP messages on stdin; either way, a clean startup (no
   `command not found`, no engine-version error) confirms the launch
   contract works. Any `EBADENGINE` warning means step 1 is not done.

3. **Restart the session** so the MCP client reconnects. The server
   starts on first use; the very first call may take longer while npm
   downloads the package.

4. **Health check**: ask the agent to use the `inspect` tool on a
   trivial part or `eval` on a constant expression. A structured result
   over the MCP channel means the server is alive. The full tool set is
   four tools: `eval`, `inspect`, `tx`, `export`.

## Links

- Upstream repository and README: <https://github.com/wrong-nebula/sculta>
- Machine-readable doc index: <https://raw.githubusercontent.com/wrong-nebula/sculta/main/llms.txt>
- npm package: <https://www.npmjs.com/package/sculta-3d>

## Notes

- The wrapper is versioned in lockstep with the npm package (wrapper
  0.4.7 == `sculta-3d` 0.4.7); server-side updates arrive through npm.
- Licensing: upstream is GPL-3.0-or-later and is fetched separately by
  `npx`; this wrapper carries no upstream code and is Apache-2.0.
