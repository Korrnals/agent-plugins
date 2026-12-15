---
name: bathys-setup
description: Install Bathys (the local deep-research MCP server behind the bathys plugin) with the official one-liner installer, verify it with bathys-doctor, and get the plugin's MCP connection working. Apply when the bathys MCP server fails to start, the launcher reports "bathys binary not found", or the user asks to set up / update Bathys.
---

# bathys-setup — install the Bathys server for the plugin

The **bathys plugin does not vendor the server**. Its launcher
(`mcp/run.sh`) only resolves an already-installed `bathys` binary: the
env override `BATHYS_BIN` → the official venv
(`~/.local/share/bathys/venv/bin/bathys`) → `PATH`. This skill installs
the missing piece with the official installer and verifies the result.

## When to apply

- The bathys MCP server fails to start; the VS Code log (MCP output
  channel) shows the launcher's «bathys binary not found» message.
- The user asks to install, update, or diagnose Bathys.
- After a Bathys version change (`bathys-doctor` reports a mismatch).

## Procedure

1. **Install with the official installer** (Python ≥ 3.10; creates a
   private venv at `~/.local/share/bathys/venv`, no sudo, safe to re-run
   as an update):

   ```bash
   curl -fsSL https://raw.githubusercontent.com/Korrnals/bathys/main/install.sh | bash
   ```

   Manual alternative: `pip install bathys` (then the `bathys` binary
   lands wherever your PATH points it — the plugin launcher finds it
   too).

2. **Verify with the doctor**:

   ```bash
   bathys-doctor
   ```

   It checks the config, the search backend (external SearXNG →
   docker/podman → native mode — started automatically on first search,
   nothing to install by hand), the cache and the headless-browser
   stack. Fix whatever it flags before going further.

3. **Do NOT run `bathys setup` / `bathys install` for the editor.** The
   plugin already registers the MCP server and ships the agent and
   skills:
   - agent: `bathys-researcher` (in the plugin's `agents/`);
   - skills: `bathys-deep-dive`, `bathys-source-audit` (in the
     plugin's `skills/`).

   Running the harness registration again would only create a
   duplicate `bathys` server entry — the plugin version takes
   priority, so skip that step.

4. **Restart VS Code** (the MCP server starts on first use, and VS
   Code reads plugin MCP configs at startup). Check the connection:
   ask the agent to run a trivial `web_search("bathys deep research")`
   — a footer with cache and engine info means the pipeline is live.

## Output

Report: installer run (or already installed), `bathys-doctor` verdict,
whether the plugin's MCP connection answered after the restart. If the
binary still is not found, set the `BATHYS_BIN` environment variable
(full path to the executable, visible to the VS Code process — e.g.
exported in the shell profile that launches VS Code) as the explicit
override.

## Anti-patterns

- Pointing `BATHYS_BIN` at the venv's `python` instead of the `bathys`
  console script.
- Editing the plugin's `mcp/run.sh` to hardcode a path — use the
  `BATHYS_BIN` env var; the launcher is updated with the plugin.
- Running `bathys uninstall --purge` to "fix" a broken install without
  warning: it deletes the venv, cache and data.
