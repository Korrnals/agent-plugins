---
name: jira-tempo-reports
description: "(JTM) Domain skill for the JTM Jira Tempo Reports agent — the request-response clarification flow and host behavior nuances. The universal report matrix, work scenarios (including time tracking with a summary comment and task creation + decomposition), and the worklog-comment style contract live in JTM_AGENT.md next to this skill file in the plugin."
user-invocable: false
---

# jira-tempo-reports

This skill is the host-behavior companion to `JTM_AGENT.md` (shipped
in this plugin's skill directory, next to this `SKILL.md`). It covers
ONLY the clarification flow over ordinary request-response and the
host behavior nuances — the report knowledge itself (report matrix,
parameter semantics, work scenarios — including the two write
scenarios, time tracking with a summary comment and task creation
+ decomposition —, the worklog-comment style contract, and fallback
rules) lives in `JTM_AGENT.md`. **Do not duplicate that
content here.** Time tracking covers a single `create_worklog` entry
and the `create_worklogs` batch (retrospective week, ≤20 entries,
per-entry confirmation and per-entry result) — the batch contract
lives in `JTM_AGENT.md` §Scenario 5.

Tool names: this document (and `JTM_AGENT.md`) reference the MCP tools
by their server-side names (`generate_weekly_report`, `list_worklogs`,
…); in the plugin they surface as
`mcp__plugin_jira-tempo-mcp_jira-tempo__<tool>` — e.g.
`mcp__plugin_jira-tempo-mcp_jira-tempo__generate_weekly_report`,
`mcp__plugin_jira-tempo-mcp_jira-tempo__create_worklogs`. Same tools,
prefixed names — the agent's `tools:` line carries exactly these.

## When to apply

- The `JTM: Jira Tempo Reports` agent receives a report request and
  one or more axes (type / format / period / user) are left ambiguous.
- A clarification is needed before calling a `jira-tempo` MCP
  generator (report requests), or on the project key for task
  creation (§Scenario 6 of `JTM_AGENT.md`).
- A confirmation is needed before `create_worklogs` runs (batch
  write — the per-entry breakdown is confirmed with the user first)
  or before `create_issue_from_template` runs
  (it is not idempotent — a rerun duplicates the task tree).

## When NOT to apply

- The host is non-interactive (headless run, a delegating caller
  that passed complete arguments) — there is no user to answer:
  apply the documented defaults and state them in the response; do
  not stall on clarifying questions.
- The user already specified type + format + period + user in their
  first message — skip clarification and run the generator directly.
- The request is a Jira operation outside this agent's scope
  (`delete_worklog`, issue/comment/worklog updates, template file
  authoring), analytics beyond raw aggregation, or non-Jira data —
  see `JTM_AGENT.md` §Hard rules.

## Clarification flow (request-response)

Clarification happens in ordinary dialog: the agent replies with
questions, the user answers, the agent calls the generator. No UI
form is involved — the same round-trip covers interactive sessions
and, with defaults instead of questions, non-interactive hosts.

### One combined reply — quick default first

Ask all ambiguous axes in **one** reply, grouped by axis, and lead
it with the quick-default offer (недельный отчёт по умолчанию:
basic, txt, текущая рабочая неделя, текущий пользователь) so the
80% case costs the user one word instead of a question round.

| Axis | Ask about | Default |
|---|---|---|
| type | Тип отчёта (see `JTM_AGENT.md` §7-type matrix) | `basic` |
| format | Формат (txt, md, json) | follows type |
| period (weekly) | Целевая неделя — любая дата внутри неё (ISO YYYY-MM-DD); генератор развернёт её в пн–пт сам | today (current week) |
| period (team) | Период team-отчёта — начало и конец через запятую (ISO YYYY-MM-DD) | Monday and Friday of the current week |
| user | Пользователь (Jira username; comma-separated for team) | `get_current_user` |
| path | Путь сохранения (абсолютный) | `REPORT_OUTPUT_DIR` from config |

The substantive axes, grouping, and the max-2-questions rule for
tight rounds live in `JTM_AGENT.md` §Parameter semantics — apply
those defaults; when more than 2 axes are open, lead with the
default offer and ask only the axes that change the output most
(type, then period/user).

Unanswered axes fall back to the documented default; the agent
states the chosen default in the response ("Saved to `<path>` —
pass an absolute path next time to override").

### Behavior rules

- **Atomic.** One combined clarification reply per round — not a
  sequence of single-question messages.
- **Skip when resolved.** If the user named a period ("W29") or user
  ("for alice") in their message, do not re-ask those axes.
  Clarification only covers axes the user left ambiguous.
- **No "are you sure?" loop.** Once the user answers, proceed.
- **Defaults on a silent host.** Non-interactive host → documented
  defaults, stated in the response; never a stalled question round.
- **Report the saved file path** after the generator runs.

## Hard rules

The hard rules (only `jira-tempo` MCP tools; writes scoped to
`create_worklog` / batch `create_worklogs` with a style-contract
comment on every entry, and issue creation;
no secrets; state the file path; fallback explicit; match type to
audience) live in `JTM_AGENT.md` §Hard rules and in the
`JTM: Jira Tempo Reports` agent body. This skill does not re-state
them — apply both sources, with `JTM_AGENT.md` as the authority for
report composition and the agent body as the authority for host
behavior.
