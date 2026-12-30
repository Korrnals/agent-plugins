# ADR 0011: Hook-first freshness — release events drive the train, not the schedule

## Status

Accepted — 2026-12-30 (owner directive 2026-12-30: «крон-путь не корректен для
нашего кейса!! Мы не должны и не можем ко времени привязываться! Мы должны
настроить ХУКИ! чтобы при появлении нового тег-релиза, наш хаб выпускал свой
релиз, с обновленными версиями плагинов!»). Amends ADR-0008 in the timing
model only — its gates, mv-only scope, three-way conflict rule, merge authority
and rollback discipline stay in force unchanged. Completes ADR-0010
(«хаб должен обновляться всегда») by making every enrolled plugin reachable
event-to-event from the audit.

## Context

The 29–30.12 shift proved the schedule is not a reliable freshness mechanism:
the GitHub scheduled-runner skipped BOTH daily runs on 2026-12-30 (audit
06:00 UTC, train 06:30) and delivered them hours late on the 29th, and the
event chain was silently half-dead. Facts (audited 2026-12-30):
`vesmaro/GCW` never carried `notify-hub.yml` (zero Actions runs ever) while
upstream shipped v0.59.0/v0.59.1/v0.60.0; `Korrnals/jira-tempo-mcp` notify DID
fire on every release but died because its sealed `HUB_NOTIFY_TOKEN` was the
dead old-scope PAT (the earlier «account-level, workflows do not start»
diagnosis was wrong — runs exist, they failed at the hub-write check); the
audit→train hand-off was only a documented future emitter. Net effect: the hub
served stale pins (`gcw 0.58.2`, `jira-tempo-mcp 0.11.1`) days after upstream
releases — owner-visible product staleness.

## Decision

1. **Detection follows through immediately.** `upstream-currency-audit.yml`,
   right after upserting a `[currency-drift]` issue, POSTs
   `event_type: auto-train` `{plugin, version}` for every plugin enrolled in
   the ADR-0010 catalog — on the notify-event trigger AND on the daily sweep.
   Manual `workflow_dispatch` runs (version-override tests included) never
   auto-emit.
2. **The daily guard is a deferral, not a failure.** A guard-blocked apply
   raises `TrainDeferred` (subclass of `TrainUncertain`): exit 0, a machine
   comment `DEFERRED, retry after <last_train+24h>` on the drift issue, no
   branch, no red run. The next upstream release event or the next sweep
   re-trains. Red stays reserved for genuine gate failures (ADR-0008 §7
   unchanged).
3. **The hook plumbing is repaired to truth.** `notify-hub.yml` deployed to
   `vesmaro/GCW`; `HUB_NOTIFY_TOKEN` resealed to a working hub-scoped token on
   all six carriers (vesma, GCW, bathys, a2a-orchestrator, jira-tempo-mcp,
   sculta fork — at its moved home `vesmaro/sculta`); the old-scope dead PATs
   are retired from this chain.
4. **Schedules become safety nets.** The 06:00 sweep and 06:30 train stay
   enabled, but freshness no longer depends on the GitHub scheduler firing:
   the sweep is the retry loop for missed hooks and deferred trains, not the
   delivery mechanism.

## Consequences

- An upstream release reaches hub pins and a hub release object within
  minutes, modulo the 24h per-plugin guard window — zero humans, zero clock
  dependency.
- Nothing gets lost silently: the drift issue accumulates the trail
  (re-detection + deferral comments) and every retry path is itself event-
  or sweep-driven.
- Failure becomes visible where it used to be quiet: a red notify run means a
  secret/scope regression on that carrier; a day with no audit run AND no
  event is an ops incident worth an operator dispatch.
- Acceptance protocol: per carrier, simulate one `upstream-released` dispatch
  (audit run → auto-train dispatch → green train-or-deferral), then observe
  one natural release end-to-end; gcw's natural proof is its first post-
  deploy release.
