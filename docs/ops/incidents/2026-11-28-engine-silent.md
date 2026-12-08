# Incident: the engine silent for 44 hours, 28-29 Nov 2026 (third audit E-4 / O-19, #827)

**Status:** the engine is back. Recorded on 5 Dec 2026, from a read-only reading of the production database by QA-Ops;
amended on 8 Dec 2026 with the scheduled nightly shutdown (see "Amendment, 8 Dec 2026").
**Cause:** an **orderly stop** of the Mac's processes at 00:56 UTC on Saturday 28 Nov. The engine wrote its
`engine_stop` five seconds after its last beat. Something ended it cleanly, as a logout, a macOS shutdown or
restart, or `service.sh stop` does. A power cut, a crash or a kernel panic writes no `engine_stop`. Which of these
it was is the owner's to say (see "Still open"). The power log on the Mac would show a shutdown or restart.
**Impact:** none on the book. 28-29 Nov is a weekend: no session was missed, and the run held its six stocks under
their broker-held stops. The 27 Nov daily bars were fetched only at the restart, on Sunday evening. Times are UTC, with
Berlin (CET) in brackets.

## Timeline

| When (UTC) | Berlin | What the database shows (`kaibot.event`, `kaibot.heartbeat`) |
|---|---|---|
| Fri 27 Nov 18:00:10 | 19:00 | `session_end` of 27 Nov (the 13:00 ET early close): no trades, not halted. |
| Fri 27 Nov 21:11:09 | 22:11 | `daily_note` of 27 Nov: holding 6 stocks, equity $95,208.75. The engine is up and idle. |
| Sat 28 Nov 00:56:10 | 01:56 | The engine's last heartbeat (`engine_gap` of 29 Nov, `since`). The watchdog's and the price stream's beats end within four seconds of it (read live by the third audit). |
| Sat 28 Nov 00:56:15 | 01:56 | **`engine_stop`** (event 217, `positions: []`): the engine's own clean-stop record. |
| 28-29 Nov | | Nothing. No planned-stop row (`kaibot.planned_stop` holds none before 4 Dec). The night fetch of 27 Nov's daily bars does not run. |
| Sun 29 Nov 21:17:52 | 22:17 | `engine_start` (event 218, code `d3ad7a51`, unpinned `main`) and `engine_gap`: 44.36 h (159 701 s) since 00:56:10 on 28 Nov. |
| Sun 29 Nov 21:17:56 | 22:17 | `data_entry_block` `benchmark_bar_missing` (no SPY bar for 27 Nov), then `daily_fetch` started, then `data_entry_unblocked` 15 s later. |
| Sun 29 Nov 21:20:04 / 21:20:25 | 22:20 | `engine_stop`, then `engine_start` on the first release, `rel-20261130-1@06b4ad87` (#828). |
| Sun 29 Nov 21:20:42 | 22:20 | `daily_fetch` `finished`, exit 0, session 2026-11-27 (Friday's prices; #830). |
| Mon 30 Nov 14:30:23 | 15:30 | `session_start` of 30 Nov, on time. Done-when of #827: heartbeat fresh before 09:00 ET on Monday. Met. |

## What the record corrects

The audit's E-4 reads "all three processes on the Mac stopped at 00:56 UTC on 28 Nov **without a clean stop**". The
event table has the clean stop: `engine_stop` at 00:56:15, five seconds after the last beat. As on 24 Nov (see
[2026-11-24-mac-sleep.md](2026-11-24-mac-sleep.md), "Correction"), the engine did not die. It was stopped. Three
processes ending within four seconds of each other, each in order, fits the Mac's user session ending (a logout, or a
shutdown or restart, which also ends the launchd agents) better than one process failing.

## Why it stayed silent

- **Nothing started it again.** After an orderly stop outside a session, the service waits for the next calendar
  start (`always_on.md`, "Recovery"). After a restart, a Mac with FileVault on waits at the unlock screen, and the
  agents start only when someone logs in. The FileVault or automatic-login choice is #853 (owner step 3 of
  `owner_steps_dec.md`), still not recorded in `always_on.md`.
- **Nobody was told.** On 28 Nov the dead-man's Healthchecks address was not yet in Vault (added 29 Nov 21:27 UTC),
  the outside heartbeat watcher did not exist (#852), and the engine's own check pings only from the Mac. Since then
  the dead-man pings every minute (#829), and the watcher runs on GitHub Actions. The watcher is not yet set up: its
  two repository secrets, owner step 9.

## Closed open points (7 Dec 2026, Product)

1. **The cause:** an orderly stop of the engine on the Mac at about 01:56 Berlin on Saturday 28 Nov. Whether the Mac
   was shut down, restarted or logged out is not recorded, and the owner chose not to hold this record for it. The
   lesson stands either way: a clean stop outside a planned pause must raise an alarm (the dead-man alarm and the
   always-on checks of M21 and M28 cover it from 4 Dec).
2. **The second silence (1 Dec 21:36 UTC to 4 Dec 09:24 UTC)** is not on record as a planned pause, so it is counted
   as an incident of its own. Its likely cause is now known: see "Amendment, 8 Dec 2026" below. It needs no separate
   fix beyond the one there.

## Amendment, 8 Dec 2026 (QA-Ops, #827): a scheduled nightly shutdown

**Found:** the Mac had a repeating `pmset` schedule that shut it down at **22:30 Berlin (21:30 UTC) on weekdays**.
The owner removed it on the morning of 8 Dec with `sudo pmset repeat cancel`; `pmset -g sched` is now empty. Nothing
in the repository set it, and when it was added is not recorded (Mon 30 Nov had no stop at 21:30 UTC, so probably
between 30 Nov and 1 Dec; the owner's to confirm, not needed for this record).

**Likely cause of the 1-4 Dec and 7-8 Dec silences.** A scheduled shutdown ends the user session in order, so the
engine writes a clean `engine_stop` and no `planned_stop` row, which is what the database shows each time:

| When (UTC) | Berlin | What the database shows (`kaibot.event`) |
|---|---|---|
| Tue 1 Dec 21:36:55 | 22:36 | Clean `engine_stop` (event 240), no `planned_stop` row, minutes after 22:30 Berlin. No scheduled wake followed. |
| Fri 4 Dec 09:24 | 10:24 | The engine is back: `engine_gap` (event 242), 59.8 h. The sessions of 2 and 3 Dec were missed. |
| Fri 4 Dec 21:30:03 | 22:30 | Clean `engine_stop` (event 329), no `planned_stop` row. Starts at 22:18 and 22:22 UTC when the Mac was switched on for the release install; the weekend stop (decision 22) followed. |
| Mon 7 Dec 21:30:11 | 22:30 | `daily_note`, then a clean `engine_stop` (event 387), no `planned_stop` row. |
| Tue 8 Dec 06:42:12 | 07:42 | `engine_start` (event 389) and `engine_gap` (event 390): 9.2 h since the last beat at 21:29:59 on 7 Dec. No session was missed. |

**The 28 Nov stop does not fit.** It was at 00:56 UTC (01:56 Berlin) on a Saturday, not 22:30 Berlin on a weekday.
Its cause stays "not recorded" (item 1 above).

**What the schedule cost.** On every night it fired, the Mac was off at 03:15 Berlin, so the `com.kaibot.daily` night
jobs (log rotation, backup, the daily bar fetch, the Alpha Vantage batch; [always_on.md](../always_on.md)) did not
run then, and neither could the 00:45 Berlin new-listing watch (`collect_alt.py`, [listings.md](../listings.md)).
launchd catches up a calendar job missed during sleep, not one missed while the Mac was off, so each of those nights
was skipped and only a later run fills it in. No session was missed apart from 2 and 3 Dec.

**Follow-up.** #853 makes `scripts/run_engine.sh --check` fail when `pmset -g sched` lists any scheduled shutdown,
sleep, restart or repeating power event, and prints the fix (`sudo pmset repeat cancel`). Before, it read only
`pmset -g` and `pmset -g custom` and passed with the schedule in place.
