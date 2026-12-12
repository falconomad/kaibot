# Monitoring that does not depend on the engine's host (M20 9.5, #729)

Today most alarms come from the machine the engine runs on. If that machine is off, asleep or offline, those alarms go
quiet, and they are noticed only because they are quiet. The 24-25 Nov 2026 sleep showed the gap
([incidents/2026-11-24-mac-sleep.md](incidents/2026-11-24-mac-sleep.md)). This page lists every channel and the host it
needs. It also gives the design that makes the heartbeat-absence alert independent of the host before the January
cloud move, and the steps for that move.

## Channels today

| Channel | Runs on | Says | Quiet when |
|---|---|---|---|
| `scripts/healthcheck.py watch` ([always_on.md](always_on.md#alarms-free-healthchecksio)) | the engine's host, next to the engine | start, alive every 5 min, `/fail` with the log line (every `critical` event of the engine's registry since #833: halts, a refused sale, books that differ; lease, refused start, stall, disk) | the host is off, asleep or offline: the check turns red only by its own silence |
| SQL dead-man alerts, 0051 and 0057 ([failsafe.md](failsafe.md#dead-man-alerts-audit-2-77-717)) | Supabase (pg_cron + pg_net) | every minute **at all hours** since 0057: success while the engine is alive or stopped as planned; `/fail` while it is down (stale, failing every pass, no row), while it acts on a silent engine, on a halt row, on missing Vault keys | Supabase is down: its check turns red by silence |
| Research runner check ([research_runner.md](research_runner.md)) | the runner's machine | its own ticks | that machine is off |
| **Heartbeat watcher** (this page, `scripts/heartbeat_watch.py`) | **GitHub Actions** (`.github/workflows/heartbeat-watch.yml`, every 5 min; free for a public repository) | success while the engine is alive or stopped as planned; `/fail` with the reason while it is down, or when the answer cannot be read | GitHub's scheduler stops: its own check turns red |

During market hours the SQL dead-man already notices a silent engine from Supabase, whatever the host. The watcher
adds the hours outside the session and a second path that does not run in the same database. It gives one plain
signal, "the heartbeat stopped", from a place that is neither the engine's host nor its database.

## "Alive" means a clean pass (audit 3 O-18, #852)

One rule, `kaibot.engine_liveness()` (migration 0057), is read by both channels that do not need the Mac (the dead-man's
ticks and this watcher):

| Verdict | When | Pages? |
|---|---|---|
| `alive` | the engine's heartbeat is at most 180 s old and not failing every pass | no |
| `error` | the heartbeat is fresh, but its state has been `error` ("loop error (will retry)") for 180 s or more: the engine is up and fails on every pass | **yes** |
| `stale` | the heartbeat is older than 180 s | **yes** |
| `planned_stop` | stale, but `scripts/service.sh stop` or `hold` recorded a planned stop (`scripts/planned_stop.py`, `kb_planned_stop`) within 10 minutes of the last beat, and it has not run out: `stop` until the next calendar start plus 30 minutes, `hold` until `unhold`. `start`, `restart` and `unhold` clear it | no |
| `missing` | no heartbeat row | **yes** |

A stop that is not made through `service.sh` (the Mac sleeps, restarts for an update, loses power) is never planned.
If `service.sh` cannot record the stop (no key, no network) it says so and stops anyway: the alarms then page.

## Design: the external ping

- **Every input is configuration, none is code.** `scripts/heartbeat_watch.py` reads `SUPABASE_URL`,
  `SUPABASE_PUBLISHABLE_KEY` (public; the project's is the default), `HEARTBEAT_MONITOR_KEY`,
  `HEALTHCHECKS_HEARTBEAT_URL` and `HEARTBEAT_STALE_S` from the environment or from one env file, and nothing else.
  It never names a host, a path of the Mac or launchd (a test checks this). Stdlib only.
- **A narrow key, not the service key (O-11).** The watcher calls one function, `public.kb_monitor_engine(key)`
  (0057), with the publishable key. It answers only the verdict, the heartbeat's age and state, for a key whose sha256
  is in `kaibot.monitor_key`. A lost monitor key reads one verdict: it cannot write, read the account or send a command.
  An unregistered key is a `/fail` whose message gives the key's sha256 (never the key) to register with
  `select kaibot.monitor_key_add('<sha256>');`.
- **One run, one ping.** Exit 0 alive or planned stop, 1 down, 2 unreadable or not configured. Without
  `HEALTHCHECKS_HEARTBEAT_URL` it still reads, and the exit code (a red workflow run) is the alarm.
- **Fail closed.** If it cannot read the answer, that is a `/fail`. The watcher never stays green by default.
- **Its own check.** `HEALTHCHECKS_HEARTBEAT_URL` is a separate Healthchecks.io check, not the engine's
  `HEALTHCHECKS_PING_URL` and not the dead-man's. A success ping from one must not hide another's silence.
- **Why GitHub Actions.** Free for a public repository, not the Mac, not the database. The one exception to "no job
  in CI has a secret" (`tests/unit/test_ci_supply_chain.py` names it): a scheduled job with a read-only token that
  checks out only `scripts/heartbeat_watch.py`, installs nothing and never runs on a pull request. GitHub may start a
  scheduled run late (often minutes, sometimes more) or skip one: the check's grace time allows for it. The fast path
  is the dead-man's alert-only tick (every minute from Supabase); this one is the second, independent path.
- **How often it really runs (measured, #852, 5 Dec 2026).** The `*/5` schedule gave 9 runs between 30 Nov 23:58 and
  5 Dec 17:05 UTC, about one every 12 hours, not one every 5 minutes: GitHub drops most scheduled runs of this
  repository. So the watcher is a twice-a-day check, and its Healthchecks check must not expect a ping every 5
  minutes (it would page "late" all day). A `/fail` still pages at once, whatever the period. The minute-by-minute
  alarm is the dead-man's (`kaibot_deadman_watch`, pg_cron `* * * * *`), which does not depend on GitHub.
- **Measured again 12 Dec 2026 (audit 4 O-5, #1254).** Scheduled runs on 9-12 Dec came at 00:08, 11:16, 01:35,
  15:58, 07:59 and 01:24 UTC: gaps of 10 to 17.5 hours, widening. Since #1254 the schedule asks for one run an hour
  (`17 * * * *`), which is the most GitHub delivers here; asking for 288 a day bought nothing. **Real cadence: one
  run every 10-18 hours.** The check's period 1 day and grace 1 day (Setup below) cover gaps up to 48 hours, so the
  watcher pages "late" only when GitHub skips it for two days; "Mac and Supabase both gone" outside a session is
  alarmed by the Mac's own missed pings first. The move to a clocked trigger (Cloud Scheduler with the January cloud
  move, [cloud_move.md](cloud_move.md) section 5) is what makes it a 5-minute check.
- **The weekly synthetic alert** is scheduled for Sundays 10:07 UTC with `HEARTBEAT_STALE_S=1`, so a `/fail` must
  reach the phone; the next run turns the check green. GitHub may drop that scheduled run too (see above), so the
  check that the path works is a run by hand: Actions > heartbeat-watch > Run workflow, tick "synthetic".

## Setup (the owner, once, about 5 minutes)

1. In Healthchecks.io (free plan), add a check "kaibot heartbeat (external)": period **1 day**, grace **1 day**
   (GitHub runs the schedule about twice a day, see above; a `/fail` pages at once). Connect the phone integration.
   Copy its ping URL.
2. On the Mac, in the repository (the gh CLI asks for the values; nothing is printed):
   ```bash
   gh secret set HEALTHCHECKS_HEARTBEAT_URL -R falconomad/kaibot          # paste the ping URL
   openssl rand -hex 32 | tr -d '\n' | gh secret set HEARTBEAT_MONITOR_KEY -R falconomad/kaibot
   ```
3. Start a run by hand (Actions > heartbeat-watch > Run workflow; the schedule may take half a day). It pings `/fail`
   "the monitor key is not registered (sha256 ...)". Product registers that sha256
   (`select kaibot.monitor_key_add('<sha256>');`, migration 0057's step); the next run by hand is green.

To rotate: set a new `HEARTBEAT_MONITOR_KEY`, register its sha256, then `delete from kaibot.monitor_key where sha256 =
'<old>';`.

## January (the cloud move)

The watcher moves with nothing: it runs on GitHub, not on the engine's host. The cut-over changes only which host
writes the heartbeat. Ticket 9.5's later target (a Cloud Monitoring alert on heartbeat absence, with Firebase push)
can be fed the same verdict.

What stays on the engine's host: `healthcheck.py`'s log alarms (halts, lease, disk). They need the log, so they move
with the engine (on the VM: `docker logs`, or the journald unit). They are the detail channel. The watcher and the
dead-man are the ones that say "the host is gone".
