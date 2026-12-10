<div align="center">

<img src="assets/icons/gcw.svg" width="96" alt="GCW — General Coding Workflow"/>

# GCW — General Coding Workflow

A full IT-team inside your coding agent: 51 specialist agents and 136 workflow skills in a single agent plugin.

`v0.51.0` · MIT · [Korrnals](https://github.com/Korrnals)

Agents: 51 · Skills: 136 · Slash skills: 9

</div>

GCW (General Coding Workflow) is a senior engineering team as file-based agent
configuration: an entry-point dispatcher plus senior specialists for backend,
frontend, QA, security, DevOps, data, product, design, research and docs —
backed by a shared workflow-skill library. The plugin is built from the
canonical GCW repository.

## Install

1. Open **VS Code**.
2. Command Palette (`Ctrl+Shift+P`) → **Chat: Open Customizations** → **Plugins**.
3. **Configure Marketplaces** → **Add Marketplace** → add:
   `https://github.com/Korrnals/vscode-plugins`
4. Find **gcw** in the marketplace list → **Install**.
5. Start a fresh chat session: the agents appear in the agent picker as `GCW: …`.

## What's inside

| Kind | Count | Notes |
|---|---|---|
| Agents (`agents/`) | 51 | Copilot custom agents (`gcw-*` files); the dispatcher is `gcw-concierge` |
| Skills (`skills/`) | 136 | 127 workflow skills that agents apply by name and 9 slash skills (below); one `<name>/SKILL.md` each, deduplicated by name |

Entry point: **GCW: Chief of Staff** (`gcw-concierge`) — describe the task in
plain text and it routes to the right senior, as a subagent invocation or an
advice-only recommendation.

## Slash skills

| Skill | Purpose |
|---|---|
| `/gcw:gcw-checkpoint` | Save a checkpoint of the current project and session state without ending the session. |
| `/gcw:gcw-docs` | Run the documentation workflow for the requested target and report what changed, why, how to verify it, and the risks. |
| `/gcw:gcw-execute` | Execute a concrete implementation task through the GCW executor workflow and report Focus / Output / Next. |
| `/gcw:gcw-handoff` | Prepare execution-ready handoff context for the next session or developer. |
| `/gcw:gcw-research` | Run a focused research workflow on a topic and return evidence-backed findings with assumptions and confidence. |
| `/gcw:gcw-review` | Run the GCW code-review workflow for the current changes — security, architecture, quality, performance and tests. |
| `/gcw:gcw-session-start` | Run the session bootstrap and return a compact project status brief. |
| `/gcw:gcw-tasks` | Operate the engineering backlog through the Task Manager — status, list, create, update, close or drop tasks. |
| `/gcw:gcw-troubleshoot` | Run hypothesis-driven troubleshooting for a problem and return the likely root cause and remediation steps. |

These are the GCW workflows that other harnesses ship as prompt files. VS Code
runs prompt files only in Local harness sessions and marks the Local harness
deprecated, with removal planned for February 2027, so the plugin ships them as
skills. In a plugin VS Code prefixes a skill with the plugin name: type `/gcw:`
in the chat input, pick the skill, and add its arguments after the name. Every
skill whose `user-invocable` is `true` (the default when the key is absent)
appears in the same menu.

## Coexistence with a flat install

GCW can also be installed flat, as files in your user profile. VS Code looks
through personal files before plugin files and keeps the first match, so a
same-name flat copy silently shadows the plugin's copy:

| Kind | Flat copy | Collides by |
|---|---|---|
| Skills | `~/.copilot/skills/<name>/` | the `name` in `SKILL.md` |
| Agents | `~/.copilot/agents/<stem>.agent.md` | display name — both copies get listed |

To move a machine from the flat install to the plugin:

1. Back up `~/.copilot/agents`, `~/.copilot/skills` and `~/.copilot/prompts`.
2. Remove the flat copies **by name**: the GCW agents, the skill names listed
   in this plugin's `skills/`, and the `gcw-*.prompt.md` prompt files (they run
   in Local sessions only — the plugin ships those workflows as skills). Do not
   wipe the folders — they may hold agents and skills that are not GCW.
3. Leave `~/.copilot/instructions/` alone: instruction files never come with
   the plugin.

The exact commands are in the GCW repository, `docs/en/vscode_plugin_integration.md`
(Russian: under `docs/ru/`).

## Optional MCP dependencies

The plugin declares no MCP server. A few agents list tools of servers that
exist only where they are configured; an unavailable tool is ignored.

| Server | Used by | Without it |
|---|---|---|
| `vesma/*` | most agents — the shared memory layer | no persistent memory across sessions |
| `a2a-orchestrator/*` | orchestrators and specialists — agent-to-agent routing | hand tasks over in the chat |
| `blender/*` | the 3D Animator and the 3D Artist | 3D tasks are unavailable |

## Update

The plugin is rebuilt from the canonical GCW repository; its version tracks
the GCW release version. After the marketplace repository is updated, refresh
in VS Code: **Chat: Update Plugins**.

## Notes

- No agent pins a model: each agent uses the model selected in the picker.
- Agent frontmatter carries only keys VS Code documents for custom agents.
- Instruction files (`.instructions.md`) are not part of the plugin: the plugin
  format used here has no documented way to ship rules. Agents reference some
  of those rules by name; without them an agent relies on its own body and skills.

## License

MIT — see [LICENSE](LICENSE). Third-party credits and the license texts of
the sources the design skills were distilled from:
[docs/en/third-party-credits.md](docs/en/third-party-credits.md).
