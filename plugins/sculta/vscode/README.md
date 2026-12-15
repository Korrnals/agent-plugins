# Sculta 3D Modeling

**Headless 3D modeling for your VS Code Copilot agents**, powered by the upstream [Sculta](https://github.com/wrong-nebula/sculta) engine (npm package `sculta-3d`) — a pure-Rust headless 3D modeling engine for AI agents, an independent alternative to headless Blender.

## Attribution

- Upstream project: [wrong-nebula/sculta](https://github.com/wrong-nebula/sculta) — Rust headless 3D modeling engine, licensed **GPL-3.0-or-later**.
- npm package: [`sculta-3d`](https://www.npmjs.com/package/sculta-3d).
- This hub plugin is a **thin wrapper**: it contains no upstream code and no upstream documentation text. The MCP server is fetched from npm by `npx` at launch and stays under its own license. The wrapper itself is licensed **Apache-2.0** (see `LICENSE`).

## What you get

- **MCP server `sculta`** (stdio), launched on demand as `npx -y -p sculta-3d sculta-mcp` — no install step, no credentials. First launch downloads the public npm package; later launches reuse the npm cache. Four tools:
  - `eval` — evaluate modeling operations in batched calls;
  - `inspect` — part inspection and model lint checks;
  - `tx` — transactional edits with delta-first observation;
  - `export` — batched export to file paths.
- **Skill**: `sculta-setup` (runtime check, first connection, health check).

## Requirements

- **Node.js >= 18** with `npx` on this machine (the upstream package declares `engines: node >=18`). Nothing else: no Python, no credentials, no environment variables — VS Code Agent Plugins have no per-plugin config store, and this server needs none.

## Setup (2 minutes)

1. Check the runtime: `node --version` must report v18.0.0 or newer. The `sculta-setup` skill (installed with this plugin) walks through the check and the smoke test.
2. Install the plugin from the marketplace (`.github/plugin/marketplace.json` of this repository), then restart VS Code.
3. The server starts on first use; the first call may take a moment while `npx` fetches the package.

## Health check

Ask the agent to `inspect` a trivial part or `eval` a constant expression — a structured result over the MCP channel means the stdio server is up. If the server fails to start, the usual cause is a missing or outdated Node.js runtime; see the `sculta-setup` skill.

## Documentation

- Upstream README: <https://github.com/wrong-nebula/sculta>
- Machine-readable doc index (`llms.txt`): <https://raw.githubusercontent.com/wrong-nebula/sculta/main/llms.txt>

## Updating

`npx` resolves the package per launch, so server updates follow the npm registry (subject to the local npm cache). This wrapper is versioned in lockstep with the upstream npm package — wrapper 0.4.7 corresponds to `sculta-3d` 0.4.7.
