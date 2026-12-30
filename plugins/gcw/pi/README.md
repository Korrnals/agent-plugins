# GCW IT-Team — Pi channel

Pi-package form of the gcw hub plugin (skills-only). This is an **agent-less**
package: it ships the 129-skill GCW workflow library under `skills/` and
declares `pi.skills` only — no `pi.subagents.agents`, no extensions. GCW
subagent definitions (61) and slash commands (9) are not part of this channel
package: pi requires its own subagent declaration and tool grammar, so the
honest package ships skills only.

## Install

Primary (works today, from a clone of the hub):

```bash
pi install ./plugins/gcw/pi
```

An npm form (`pi install npm:…`) is not published: wrapper packages of the
hub are distributed from the repository. Local packages are loaded from the
resolved path without copying and are identified by the resolved absolute
path.

## MCP server

GCW ships no MCP server — nothing to wire.

## Skills

The full 129-skill GCW workflow library, byte-identical to the zcode-channel
sibling. Pi loads package skills 1:1 from the Agent Skills spec
(`skills/<name>/SKILL.md`); `allowed-tools` frontmatter is parsed but ignored
by Pi.

## Updating

`pi update --extensions` reconciles package installations. Note: packages that
provide only skills (no extensions) do **not** appear in Pi's "Extension
Updates" changelog UI — bump the version and run the update command
explicitly.
