# Sculta 3D Modeling

**Headless 3D modeling for your VS Code Copilot agents**, powered by the upstream [Sculta](https://github.com/wrong-nebula/sculta) engine (npm package `sculta-3d`) — a pure-Rust headless 3D modeling engine for AI agents, an independent alternative to headless Blender.

## Attribution

- Upstream project: [wrong-nebula/sculta](https://github.com/wrong-nebula/sculta) — Rust headless 3D modeling engine, licensed **GPL-3.0-or-later**.
- npm package: [`sculta-3d`](https://www.npmjs.com/package/sculta-3d).
- This hub plugin is a **thin wrapper**: it contains no upstream code and no upstream documentation text. The MCP server is fetched from npm by `npx` at launch and stays under its own license. The wrapper itself is licensed **MIT** (see `LICENSE`).

## What you get

- **MCP server `sculta`** (stdio), launched on demand as `npx -y -p sculta-3d sculta-mcp` — no install step, no credentials. First launch downloads the public npm package; later launches reuse the npm cache. Four tools:
  - `eval` — build + verify in one call, with a fused `out[]` (PNG + GLB in the same call, `view: iso|quad`);
  - `inspect` — compiled CAD facts and lint: mounts, bores/bosses with axis/radius, wall thickness;
  - `tx` — checkpoints before exploratory edits (strict `eval` already auto-rolls back);
  - `export` — batched `paths[]` + `view`.
- **Skill**: `sculta-setup` (runtime check, first connection, health check).

## Requirements

- **Node.js >= 18** with `npx` on this machine (the upstream package declares `engines: node >=18`). Nothing else: no Python, no credentials, no environment variables — VS Code Agent Plugins have no per-plugin config store, and this server needs none.

## Setup (2 minutes)

1. Check the runtime: `node --version` must report v18.0.0 or newer. The `sculta-setup` skill (installed with this plugin) walks through the check and the health-check probe.
2. Install the plugin from the marketplace (`.github/plugin/marketplace.json` of this repository), then restart VS Code.
3. The server starts on first use; the first call may take a moment while `npx` fetches the package.

## Health check

Deterministic two-line stdio probe: pipe an `initialize` request and a `tools/list` request to `npx -y -p sculta-3d sculta-mcp` — PASS when the second response's `result.tools` lists exactly `eval`, `inspect`, `tx`, `export`. The first `npx` run downloads the package, so give the probe a generous timeout. Exact command lines are in the `sculta-setup` skill; if the server fails to start, the usual cause is a missing or outdated Node.js runtime.

## Native binary alternative (Path B)

Heavy workflows should prefer the native `sculta-mcp` binary: point the MCP client at the absolute path of the binary unpacked from an upstream release archive (Linux / macOS / windows-x64; SHA-256-verified since v0.4.7) with `args: []` — same four tools, local-filesystem loads and ~4 ms renders versus the WASM path. Windows MCP clients often need the npx launch written as `cmd /c npx`; the clean fallback there is the SHA-256-verified native windows-x64 archive.

## Documentation

- Upstream README: <https://github.com/wrong-nebula/sculta>
- Machine-readable doc index (`llms.txt`): <https://raw.githubusercontent.com/wrong-nebula/sculta/main/llms.txt>
- Language reference (in-band): `npx -y -p sculta-3d sculta spec` (~485 tokens); formal GBNF grammar: append `--gbnf`.

## Updating

`npx` resolves the package per launch, so server updates follow the npm registry (subject to the local npm cache). This wrapper is versioned in lockstep with the upstream npm package — wrapper 0.4.7 corresponds to `sculta-3d` 0.4.7. Note: list-of-mesh syntax and the native release archives require `sculta-3d` >= 0.4.7.
