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

2. **Health check** — a deterministic two-line stdio probe. Pipe one
   `initialize` request and one `tools/list` request to the server:

   ```bash
   printf '%s\n' \
     '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"sculta-probe","version":"0.0.0"}}}' \
     '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
     | npx -y -p sculta-3d sculta-mcp
   ```

   PASS = the second response's `result.tools` array lists exactly
   `eval`, `inspect`, `tx`, `export`. The FIRST `npx` run downloads the
   package — give the probe a generous timeout (two minutes is safe);
   later runs reuse the npm cache and finish in seconds.

3. **Restart the session** so the MCP client reconnects. The server
   starts on first use; the very first call may take longer while npm
   downloads the package.

## Tool semantics at a glance

- `eval` — build and verify in ONE call: batched modeling operations
  plus a fused `out[]` array, so a PNG render and a GLB export land in
  the same call (`view: iso|quad` picks the camera view).
- `inspect` — compiled CAD facts and lint for the current scene:
  mounts, bores and bosses with axis and radius, wall thickness.
- `tx` — take checkpoints BEFORE exploratory edits only. Strict `eval`
  already auto-rolls back on failure, so `tx` guards exploration, not
  normal runs.
- `export` — batched `paths[]` plus `view` for renders.

## Language notes and gotchas

- **Scene rule.** Without `scene: true` (CLI: `--scene`) only the
  last-modified part is exported or rendered. Multi-part work must
  always pass `scene: true`.
- **Strict mode.** `strict: true` auto-rolls back the ENTIRE scene on
  any non-manifold (approximate-boolean) result — including parts the
  operation did not touch. To inspect a borderline result, run with
  `strict: false` and check the `boolean_approximate` field in the
  eval/lint JSON (`asset.extras.boolean_approximate` in a GLB).
- **Units.** Numbers are in model units, default metres; switch with
  `units("mm")`. `.glb` output is always scaled to metres (glTF is
  metres); `.stl`/`.obj` keep model units.

## Language reference (in-band)

No documentation is vendored — pull the reference in-band when needed:
`npx -y -p sculta-3d sculta spec` prints the concise language reference
(~485 tokens); `npx -y -p sculta-3d sculta spec --gbnf` prints the
formal GBNF grammar for constrained decoding.

## Native binary alternative (Path B)

Heavy workflows should prefer the native `sculta-mcp` binary over the
npx/WASM path: it loads models from the local filesystem and renders in
milliseconds (~4 ms). Fetch a release archive from upstream (Linux /
macOS / windows-x64; archives are SHA-256-verified since v0.4.7), unpack
it, and point the MCP client at the absolute binary path with an empty
args array — same four tools:

```json
{ "command": "/absolute/path/to/sculta-mcp", "args": [] }
```

## Windows notes

Windows MCP clients often need the npx launch written as `cmd /c npx`
(args unchanged: `-y -p sculta-3d sculta-mcp`); the clean fallback is
the SHA-256-verified native windows-x64 archive (v0.4.7+) from the
section above.

## Links

- Upstream repository and README: <https://github.com/wrong-nebula/sculta>
- Machine-readable doc index: <https://raw.githubusercontent.com/wrong-nebula/sculta/main/llms.txt>
- npm package: <https://www.npmjs.com/package/sculta-3d>

## Notes

- The upstream package is ESM-only on Node.js >= 18 — use `import`,
  never CommonJS `require`.
- List-of-mesh syntax and the native release archives require
  `sculta-3d` >= 0.4.7.
- The wrapper is versioned in lockstep with the npm package (wrapper
  0.4.7 == `sculta-3d` 0.4.7); server-side updates arrive through npm.
- Licensing: upstream is GPL-3.0-or-later and is fetched separately by
  `npx`; this wrapper carries no upstream code and is MIT.
