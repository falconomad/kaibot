# Service levels, who acts on an alarm, and the incident log (audit 4 O-15, #1271)

Fine for one user on paper; written down so that the numbers exist before a second user or real money. **A proposal
by QA-Ops (12 Dec 2026) until the owner confirms it** (the owner's box below). Recovery objectives (what may be lost,
how long a part may be away): [recovery.md](recovery.md); channels: [monitoring.md](monitoring.md).

## Service levels (measured, not promised)

| Level | Target | Measured by | Where it shows |
|---|---|---|---|
| Heartbeat age during a session | at most 180 s, every pass | `kaibot.engine_liveness()` (0057): `stale` above 180 s | dead-man ticks (every minute), Healthchecks |
| A stale or failing engine reaches a phone | within 5 minutes during a session | the dead-man's tick (every minute) and Healthchecks' grace | Healthchecks notification |
| The same outside a session | within the outside watcher's real cadence: **up to about 17 hours today** (GitHub starts its 5-minute schedule 10-17 hours late, O-5 #1254), so outside a session the Mac's own missed pings are the faster path | heartbeat_watch.yml, Healthchecks | Healthchecks |
| Send window done | every trading day the engine is on: the day's sends finished before the close | the engine's send events and the daily report | Report and Health pages |
| A release on main reaches the engine | not a level today: one to two days (O-6, #1255) | release tags, heartbeat `code_sha` | Health page (once #1255 lands) |

A missed target is an incident (below), not a page by itself; the pages come from the channels in monitoring.md.

## Who acts

- **Primary: the owner**, for every page (Healthchecks: the dead-man, the engine's own check, the outside watcher).
- **When the owner is away** (travel, no phone): there is no second person. The rule until there is one: before going
  away, `./scripts/service.sh hold` outside market hours if the absence is longer than one trading day, or accept that
  pages wait. Held shares then move with the market: today's rule has no stop, so none rests at Alpaca, and the watchdog
  runs on the same Mac and sells no multi-day position. With the Mac off only the database's dead-man is left: it cancels
  open buys and raises the alarm, and sells nothing of today's rule ([failsafe.md](failsafe.md)).
- Agents never act on a page by themselves: they may read, diagnose and open an issue; the owner restarts, holds or
  flattens.

## The incident log

Every page that needed a human, and every missed level above, gets one file in `docs/ops/incidents/`
(`YYYY-MM-DD-<slug>.md`: what happened, when it was noticed and by which channel, what was done, what changes).
Two files exist (24 Nov Mac sleep, 28 Nov engine silent). A drill is recorded in `docs/ops/drill_records/`, not here.

## Owner decision

- [ ] Confirm or change the levels and the away rule above (one reply on #1271 is enough); name a second person
  before a second user or real money.
