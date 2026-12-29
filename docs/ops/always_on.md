# Always-on engine on the Mac mini (issue #121)

> **After the move** ([one_kaibo_folder.md](one_kaibo_folder.md), not before): `~/Projects/kaibot` below is
> `~/Library/Kaibo/engine`, and `falconomad/kaibot` is `falconomad/kaibo`. Secrets and backups stay where they are.

Until now someone had to type `./scripts/run_engine.sh` every trading day and leave the terminal open. Once
positions are held overnight, "engine off" is a risk, not just a missed day. This page sets the Mac up to run the
engine by itself, restart it after a crash, raise an alarm when something is wrong, and keep a nightly backup.

**Starting by hand still works exactly as before.** Nothing on this page is needed for `./scripts/run_engine.sh`.

## One-time setup (stakeholder, about 15 minutes)

1. **Create the free alarm.** Sign up at <https://healthchecks.io> (free plan, no card). "Add Check":
   - Name: `kaibot engine`. Schedule: **Simple**, Period **10 minutes**, Grace **10 minutes**.
   - Under Integrations, keep e-mail on (add the phone app or Telegram if you like push).
   - Copy the **ping URL** (looks like `https://hc-ping.com/1b2c…`).
2. **Add it to the secrets file.** Open `~/Projects/kaibot-secrets/.env` in a text editor and add one line:
   `HEALTHCHECKS_PING_URL=https://hc-ping.com/…` (paste yours). Nothing else in that file changes.
3. **Mac settings for an unattended Mac mini.**
   - System Settings > Users & Groups > Automatically log in as: your own user (launch agents only run while you are
     logged in). **Not possible with FileVault on**: see [Restarts: updates and FileVault](#restarts-updates-and-filevault-853).
   - System Settings > Energy: "Start up automatically after a power failure" on; "Prevent automatic sleeping when
     the display is off" on.
   - Never sleep on power (24-25 Nov 2026: the Mac fell asleep at 23:45 Berlin and the engine was off for 17 hours;
     [incidents/2026-11-24-mac-sleep.md](incidents/2026-11-24-mac-sleep.md)). In
     Terminal: `sudo pmset -a sleep 0 disksleep 0 autorestart 1` (`-a`: every power profile, #853; `-c` set the mains
     profile only). `./scripts/run_engine.sh --check` shows the settings and prints a FAILED line (and exits 1) while
     system sleep is not 0 under any profile, or the Mac would not start again after a power failure.
   - No scheduled power events (8 Dec 2026: a weekday 22:30 Berlin `pmset repeat` shutdown kept the Mac off every
     night and stopped the engine with no planned stop; [incidents/2026-11-28-engine-silent.md](incidents/2026-11-28-engine-silent.md),
     "Amendment, 8 Dec 2026"). `pmset -g sched` must list nothing. `./scripts/run_engine.sh --check` prints a FAILED
     line (and exits 1) for any repeating power event and for any scheduled shutdown, sleep or restart. Fix:
     `sudo pmset repeat cancel` (repeating events), `sudo pmset schedule cancelall` (one-off ones). A one-off wake set
     by macOS or an app is listed and not failed.
   - macOS updates: download only. System Settings > General > Software Update > Automatic updates: "Install macOS
     updates" off (download stays on); install them by hand outside market hours. `--check` warns while they may
     install by themselves.
   - Docker mode only: Docker Desktop > Settings > General > "Start Docker Desktop when you sign in" on.
4. **Install once**, outside 09:30-16:00 New York time (15:30-22:00 Berlin), with no engine running in a terminal:
   ```
   cd ~/Projects/kaibot
   ./scripts/install_service.sh          # or --docker / --python to choose, as with run_engine.sh
   ./scripts/service.sh status
   ```
   It starts the engine at once, and that start gets the code (the pinned release, or `main`): no `git pull` by
   hand in this folder ([below](#new-code-reaches-the-engines-folder-only-at-a-start-832)). Within 15 minutes the
   Healthchecks.io check turns green.
5. Optional, recommended: pin a release (next section) so the engine stops following `main`.

## What runs, and when

| Agent (`~/Library/LaunchAgents`) | When | What |
|---|---|---|
| `com.kaibot.engine` | at login, every weekday at 13:00 Mac time (07:00 or 08:00 New York; audit 6 O6-11), and about a minute after a crash | `scripts/service_run.sh engine` → `scripts/run_engine.sh` (Docker or Python, chosen at install). The engine itself waits for the broker's session (holidays and early closes come from Alpaca's calendar), so starting early is harmless. It keeps running overnight and over the weekend; `caffeinate -i -s -w <engine pid>` keeps the Mac awake while it runs (next section). |
| `com.kaibot.daily` | 03:15 Tuesday-Saturday (after each US session is complete) | rotate logs, back up local files, refresh the daily bar store (`scripts/fetch_daily.sh`; skip with `KAIBOT_DAILY_FETCH=0` in the `.env` or the plist; only 0 or 1 counts); the Alpha Vantage batch once a day (#891, `KAIBOT_AV_EARNINGS=0` leaves it out; [alphavantage.md](alphavantage.md)); last, it installs or updates `com.kaibot.collect-alt` when that agent is missing or differs (#376) |
| `com.kaibot.collect-alt` | 00:45 and 08:15 every day, Mac time, and at login (once per day) | the new-listing watch (#376): `scripts/service_run.sh collect-alt` → `scripts/collect_alt.py --source listings` (log `logs/collect_alt.log`; a Healthchecks `/log` ping, never `/fail`; `KAIBOT_COLLECT_ALT=0` turns it off). A shadow collector: the engine never reads it ([alt_data.md](alt_data.md)) |

**Keeping the Mac awake.** For each engine run the service holds power assertions, `caffeinate -i -s -w <pid of
run_engine.sh>`, in their own process group: they start with the run (so they also cover the release checkout and
the install or image build) and end when the engine exits, cleanly or not, or with the service. `-s` ("prevent
system sleep") is the one that matters on a Mac mini: it holds back system sleep itself, and macOS honours it only on
AC power, which a Mac mini always is. `-i` ("prevent idle sleep") only holds back the idle timer, but on any power
source, so it still holds if a UPS ever tells macOS it is on battery. The nightly job holds the same pair for its
own run. Neither stops a sleep chosen from the Apple menu, so the `pmset` setting above stays the first guard; the
assertions are the second (`service.sh logs`: "keeping the Mac awake while the engine runs"). A start by hand keeps
its own `caffeinate -is`.

**When the engine was off anyway** (a sleep, a power cut, a crash) for more than an hour, the engine says so once,
as an `engine_gap` event (Health page, severity warn, with `gap_s`, `since` and `until`) and an `engine gap: ...`
line that sends a Healthchecks.io fail ping. It looks at every start (the last heartbeat is more than an hour old and
was not a clean stop's: `service.sh stop` and `hold` are clean, so they never count) and while it runs (two loop
passes more than an hour apart: the Mac slept with the engine running and has just woken). `src/kaibot/engine/gap.py`.
Until the next kb_health migration lists it (`event_names.PENDING`), the event is in the database and the log only.

Never two engines: the service checks for an engine started by hand (`engine_guard.sh`), keeps a pid lock
(`data/live/service.pid`), and the engine's database lease refuses a second engine on any machine. If you start one
by hand while the service runs, `./scripts/run_engine.sh` refuses at once and says to use `./scripts/service.sh restart`
(#613; `--check` is still allowed). One watchdog per data folder too: a watchdog refuses to start while another live
kaibot watchdog of this machine holds `data/live/watchdog.lock` (#613). If the service finds one started by hand, it stands by and takes
over about a minute after that one stops.

Beside the engine, in its own process group and never able to stop or restart it: the ticker-check worker
(`scripts/run_ticker_checks.py`, on unless `KAIBOT_TICKER_CHECKS=0`) and, only with `KAIBOT_PRICE_STREAM=on` in the
`.env`, the price relay (`scripts/price_stream.py`, 20 Nov 2026): during market hours (Alpaca's clock) it streams the
held stocks' IEX trades (one Alpaca websocket, at most 30 stocks, the largest by value) and broadcasts at most one
message a second on the private Supabase Realtime channel `kb:prices`, which only the owner can read (migration 0032).
It sends no order and writes only its heartbeat (`process = 'price_stream'`). IEX is one exchange: its prices can
differ from the consolidated price by a few cents. Without it, or when it is silent for 5 s, the dashboard polls every
10 s as before. `./scripts/service.sh status` shows both.

Logs, in `~/Library/Logs/kaibot/`: `engine.log`, `watchdog.log` (both modes: in Docker mode `run_engine.sh` copies `docker logs -f kaibot-watchdog` into it, audit 6 E36-5, and replaces the container at every start, O6-8),
`daily.log`, `healthcheck.log`, `ticker_checks.log`, `price_stream.log`. Each is rotated at 10 MB and every night, 14 gzipped copies kept.

## Everyday commands

| I want to… | Command |
|---|---|
| see what is going on | `./scripts/service.sh status` / `./scripts/service.sh logs` |
| test keys, connections and the Mac's sleep setting | `./scripts/run_engine.sh --check` (read-only: at any time, also beside the running engine) |
| run newer code | `./scripts/release.sh --latest` (when you pin), then `./scripts/service.sh restart`, outside 09:30-16:00 New York. Never `git pull` in this folder |
| stop for today | `./scripts/service.sh stop` (clean stop, as Ctrl-C: lease released). Nothing sells or stops the held shares while it is off: today's rule has no stop at Alpaca. It starts again next weekday at 13:00 or at the next login. |
| stop until I say so | `./scripts/service.sh hold` (survives reboots), later `./scripts/service.sh unhold` |
| start now | `./scripts/service.sh start` |
| go back to starting by hand | `./scripts/uninstall_service.sh`, then `./scripts/run_engine.sh` as before |

A clean stop also stops the pings, so Healthchecks.io e-mails "down" after about 20 minutes. That is expected; pause
the check on the website if you stop on purpose for longer.

## New code reaches the engine's folder only at a start (#832)

`~/Projects/kaibot` is the folder the running engine reads its code from, and it imports lazily (about 33 imports
inside functions): a file that changes on disk while it runs is loaded later, next to older modules already in
memory, for example at the 15:50 send. So the code in this folder and the packages in its `.venv` change in two
places only:

- **At an engine start.** `run_engine.sh` checks out the pinned release (with nothing pinned, the newest verified
  release, which it pins: #841; it pulls `main` only with `KAIBOT_FOLLOW_MAIN=1`), installs its packages and starts
  the engine on them. To run newer code:
  `./scripts/release.sh --latest` when you pin, then `./scripts/service.sh restart`, outside 09:30-16:00 New York.
- **With `./scripts/run_engine.sh --prepare`, while no engine runs.** The same checkout and install, and nothing is
  started (a first setup; `go_live_paper.sh` uses it before its check). It refuses while the service or an engine
  runs, before it touches anything.

**Never `git pull`, `git checkout` or `pip install` by hand in this folder.** When a runbook names a script that is
missing here or older than the page, the engine's code is older than the page: restart the engine outside market
hours (pin the newer release first, when you pin) and the script is there.

**`./scripts/run_engine.sh --check` is read-only** (audit 3, O-4; until #832 it pulled `main` into this folder,
rewrote `data/live/running_commit` and ran `pip install` into the live `.venv`). It fetches, pulls, checks out,
installs and builds nothing and writes no file of the checkout or of `.venv` (not even git's index or a `.pyc`), so
it may run at any time, also beside the running engine. It tests the code and the packages as they are on disk, and
says first how they stand, from what is on disk:

```
code on disk (--check fetches, pulls, checks out and installs nothing):
  checked out: rel-20261130-1 (abc1234)
  last start:  abc1234 (rel-20261130-1@abc1234 2026-11-30T14:00:02Z): the checkout has not moved since: ok
  pinned:      rel-20261130-1 (abc1234): checked out: ok
```

| Line | Meaning |
|---|---|
| `last start: …: the checkout has not moved since: ok` | The folder is at the commit the last engine start recorded (`data/live/running_commit`). |
| `WARNING: the checkout has moved since that start …` | Someone pulled or checked out here after the engine started. An engine still running from that start can mix old and new files. Outside market hours: `./scripts/service.sh restart`. The line is said again as the last line of the check. |
| `last start: none recorded here` | No engine start has written its record in this folder (a new folder, or after `--prepare` moved the code). |
| `pinned: <tag> (…): not checked out (… behind it …); the next engine start switches to it` | Normal after `./scripts/release.sh <tag>`: the running engine keeps its code until its next start. |
| `pinned: <tag>: not among the tags on disk …` | The tag has not been fetched yet; nothing is fetched by a check. The next engine start fetches it. |
| `pinned: nothing: the next engine start pins rel-… , the newest verified release (KAIBOT_FOLLOW_MAIN=0)` | Unpinned, the default since #841: the start pins it (see below). |
| `pinned: nothing: the next engine start pulls main (KAIBOT_FOLLOW_MAIN=1)` | Unpinned and following main (see below). |
| `WARNING: the engine's checkout … is not origin/main as reviewed: N commit(s) behind origin/main` | As of the last fetch, which is the last engine start: a check does not ask GitHub. |

Without a `.venv` (Python mode) or a `kaibot-engine` image (Docker mode) the check stops with one line that names
`--prepare`: it does not build one. The engine's own part of the check is unchanged: it still writes its
`engine-check` heartbeat row to Supabase (the write test) and opens the journal in `data/live` to report on it.
`./scripts/release.sh --show`, `--status` and `--verify <tag>`, and `./scripts/service.sh status`, only read too.

## Pinned releases

The engine should trade a **tagged release**, not whatever is on `main` (#121; audit 2 5.2, #682).

**Making a release (CI).** The release workflow (`.github/workflows/release.yml`) makes every `rel-YYYYMMDD-N`
annotated tag itself, twice a day after the nightly soak, and **only** from a proven commit: the newest nightly soak
on `main` green with 0 failed seeds (its `soak.json`), every required check and DST's `seeds` passed on the same
commit, at most one release a day, never older than the newest release. The tag's message records the commit, the
soak run and its seed count. Details, and the proposed tag ruleset for `rel-*`: [auto_release.md](auto_release.md).

**Auto-release (installed once by the owner).** `com.kaibot.auto-release` pins the newest verified release by
itself, only on a weekday 16:30-21:00 New York or at a weekend, restarts the engine, and re-pins the previous
release with a fail ping if the new one does not start healthy: [auto_release.md](auto_release.md). Off at once:
`touch data/AUTO_RELEASE_OFF`.

**Pinning it on the Mac (one command), outside market hours:**

```
./scripts/release.sh --latest         # pin the newest rel-* tag; refused 09:30-16:00 New York time unless --force
./scripts/service.sh restart          # switch now; otherwise it switches at the next start
```

Or a named tag: `./scripts/release.sh rel-20261126-1`. `release.sh` refuses a tag that is lightweight (not
annotated or signed) or whose commit is not on `main` (`origin/main`), at the pin and again at every start. At the pin
GitHub must also confirm that the release workflow made it ([auto_release.md](auto_release.md)); a tag pinned here
before on the same commit goes through without GitHub, any other only with `--force`.

- The pin is stored in `data/RELEASE` (not in git); `data/release_history.log` lists every promotion.
- At every start (never at a `--check`, #832) `run_engine.sh` checks out the pinned tag and records it: `Release: rel-20261126-1@abc1234` in the
  log, in `data/live/running_release`, and as `code_sha` on the `engine_start` event, every heartbeat and every
  risk-gate decision (`gate_run`). The full commit goes to `data/live/running_commit`.
- **The ticker-check worker and the price relay follow the same pin.** They run from the same checkout, and
  `service_run.sh` starts (and restarts) them only once that start's `running_commit` exists and equals the
  checkout's HEAD. If the tree moved under a running engine (a hand `git checkout` or `git pull`), they do not start
  on it: `ticker_checks.log` / `price_stream.log` say "not starting on code the engine does not run" once, until the
  next engine start. Their "started" line names the commit (`code abc1234`). A release older than #682 does not
  write `running_commit`: on such a tag the two helpers wait (said in their logs) and the engine runs normally.
- A tag that does not exist, is lightweight or is off main, or local edits in `~/Projects/kaibot`, stop the start with
  a message (nothing trades).
- `./scripts/release.sh --show` shows the pin, the follow-main setting, the newest `rel-*` tag and the history.
- With a pin, `~/Projects/kaibot` is on a detached HEAD. That is normal. Read newer code on GitHub or in another
  clone: a `git checkout main` here changes the files under the running engine (#832, the section above).

**Engine images: only the promoted build starts (M20 9.3, #727; the VM).** On a host that runs the engine as a
Docker image instead of from a checkout, the pin above is not enough: a container could run any image. So:

- **The image is built from the tag, never from the working directory:** `./scripts/build_image.sh rel-20261126-1`
  (or `--latest`). It refuses what `release.sh` refuses (lightweight, off main, no record of a green soak; `./scripts/release.sh --verify <tag>`
  asks the same question alone), builds from `git archive <tag>` (local edits and untracked files never reach it),
  and tags `kaibot-engine:<tag>` and `kaibot-engine:latest`. The image carries the release as `KAIBOT_CODE_SHA`
  (`rel-…@abc1234`, recorded in every heartbeat: `code_sha`, also in the "starting" and "error" beats) and the full
  commit as `KAIBOT_BUILD_COMMIT` and the label `org.opencontainers.image.revision`. CI builds the same way: the
  **image** workflow (`.github/workflows/image.yml`; Actions > image > Run workflow with the tag) builds a release
  from its tag and checks the start below; it also runs on every pull request that touches the image's files. It
  pushes nothing (a registry is the cloud move's, January).
- **The host's promotion is a file outside the engine's volume (#841, audit 3 O-22):** pinning a tag
  (`./scripts/release.sh <tag>` or `--latest`) also writes `data/promotion/promoted` (`<tag> <full commit>`);
  `main` and `--clear` remove it; `--show` prints it. Compose (and `run_engine.sh --docker`) mount `data/promotion`
  **read-only** at `/promotion`, apart from the read-write `/data` (`data/live`): the engine container can read its
  promotion and never write it (the image workflow checks that a write is refused). `data/live/promoted`, where it
  was before #841, is never read and is removed at the next pin.
- **The image's start checks it** (`scripts/engine_entry.sh`, the image's `CMD`; `run_engine.sh --docker` starts it
  too). With `KAIBOT_REQUIRE_PROMOTED=1` (the VM's `.env`; the process environment wins; default `0`, the Mac) an
  image whose commit is not the promoted one, or that was not built from a release (`docker compose up --build`
  builds one without a commit), **does not start: exit code 6**, a `REFUSED:` line naming both commits, no lease, no
  broker call. Anything but `0`/`1` is refused too, so a typo cannot switch the check off. `--check` (read-only) runs
  on any build. The watchdog's container is not checked (it trades nothing but protection).
- **Deploy:** `./scripts/release.sh --latest && ./scripts/build_image.sh --latest`, then restart the engine
  container. **Roll back:** `./scripts/release.sh <previous tag> && ./scripts/build_image.sh <previous tag>`, restart.
  Between the two commands a restart is refused (exit 6), never run on the other build. The drill is
  `tests/unit/test_release_promotion.py::test_deploy_and_rollback_drill`; on the VM it is a step of the cloud move's
  runbook.
- With migration 0103 applied, `release.sh` refuses a tag from before the run profiles: it cannot run on that schema.
  `--force` pins it anyway; when the level cannot be read it warns and pins.

**A release is a green simulation (#841, audit 3 T-2, O-22).** `release.sh` accepts a tag only when it is annotated,
on main, and its message is the release workflow's record for its commit: `commit: <full commit>`, `soak-run: <run>`
and `soak-seeds: <n> (0 failed)`. `.github/workflows/release.yml` writes it only after a green nightly soak and green
DST seeds, so a tag made by hand, or one claiming a red soak, is refused at the pin, at the start and by `--verify`,
and `--latest` takes the newest tag that passes. The one exception is `rel-20261130-1`, the code that last traded
before the workflow made releases, accepted by its name and commit only (`HAND_RELEASES` in `release.sh`).

**Unpinned: pinned is the default (#841, audit 3 O-2).** `KAIBOT_FOLLOW_MAIN` defaults to `0`: with nothing pinned
(no `data/RELEASE`, or after `--clear`), an engine start pins the newest verified release itself (it writes
`data/RELEASE`, the promotion and a `pinned at an unpinned start` line in `data/release_history.log`) and trades it;
with no verified release here it is refused (exit 1, a `REFUSED` line; the service retries every minute and alarms).
A pin of `main` (`./scripts/release.sh main`, `KAIBOT_RELEASE=main`) with `0` is refused. `KAIBOT_FOLLOW_MAIN=1` (the
`.env`, or the service's environment) brings back the behaviour before #841: an unpinned start pulls and runs `main`,
with three `WARNING: UNPINNED ENGINE` lines in `engine.log`; a crash restart can then start code nobody promoted,
also mid-session (the risk of #682). Only `0` and `1` count; any other value keeps the default and says so.

Back to following main (not recommended): `KAIBOT_FOLLOW_MAIN=1` in the `.env` and `./scripts/release.sh --clear`.

## Alarms (free, Healthchecks.io)

A small separate process (`scripts/healthcheck.py`) runs next to the engine. It only reads the engine's log file and
sends short pings (10 s timeout, in the background); it is not on the order path and never touches the broker.

| Ping | When |
|---|---|
| start | every engine start |
| success | every 5 minutes while the engine process is alive and not stalled |
| fail, with the log line | **every event the engine's registry marks `critical`** (#833, below): a halt (daily stop, drift, kill switch, …), an unclean paper account, a sale the broker refused all through the send window (`multi_day_sale_refused`), books that differ from the broker (`ledger_mismatch`, `reconcile_blocked`), a multi-day step that failed with no orders sent (`multi_day_error`), the multi-day book reaching its stop line, a start while the database was unreachable (`engine_degraded_start`), the watchdog flattening. Also: lease lost or refused, a refused session, an incomplete flatten, the watchdog cancelling entries, the engine exiting with an error, the engine not ticking for 10 minutes during the session, the nightly job failing, an engine gap of more than an hour (`engine gap:`), and M9's alerts: a row skipped by the replica (`replica poison`), a replica backlog of ten minutes, the engine's clock differing from the broker's (`clock skew`), a yearly calendar ending within 30 days (at most once per kind per 30 minutes) |
| log | the nightly job finished (shown on the check's page, does not change its state) |
| fail, `disk low: ...` | less than 10 GB free on the disk holding the repo (checked once a minute; again every 30 minutes while it lasts). No success ping is sent while it stays low, so the check stays red until there is room. `scripts/healthcheck.py disk` runs the same check once |

**Critical events are alarms, from the registry alone (#833; audit 3, O-18).** `src/kaibot/engine/event_names.py`
gives every event a severity. When the engine or the watchdog writes one marked `critical`, it first logs one line,
`critical event <name>: <the Health page's text> | <the event's detail>`, and the pinger turns every such line into
a fail ping named after the event (the same event name at most once per 30 minutes). Nothing else is kept in step:
an event raised to `critical` in the registry pages from its next occurrence, and
`tests/test_critical_event_alarms.py` fails if a critical event would not. Until #833 a critical event paged only
when a pattern had also been written for a log line near it: a sale the broker refused to the end of the send window
had none, and the watchdog's flatten had lost its own when its log text changed. What you see: Healthchecks.io marks
`kaibot engine` **down** with the line as the ping's body, for example
`kaibot multi_day_sale_refused: … critical event multi_day_sale_refused: The broker refused a sale all through the
send window: it is tried again next session | {"sales": [["trend_momentum", "XYZ", …]], "session": "2026-12-01"}`,
and **up** again at the engine's next alive ping (within 5 minutes), because the engine itself is running: read the
"down" message, and the event stays on the Health page. The weekly drill `refused sale alarm`
([drills.md](drills.md)) plays it end to end against a stand-in for Healthchecks.io.

**Checks of their own for the nightly job and auto-release (audit 6 O-3 #1551, O-10 #1558).** On the engine's check a
`/fail` from the nightly backup or from a failed roll-back was turned green by the watcher's next success ping, at most
5 minutes later, and a backup that stopped (iCloud signed out) sent only a `/log`. Make two more checks on
Healthchecks.io and add their URLs to the `.env` (one line each; nothing else changes):

| `.env` line | Check | Schedule | Pinged |
|---|---|---|---|
| `HEALTHCHECKS_DAILY_URL=https://hc-ping.com/…` | `kaibot daily job` | **Cron** (not Simple), expression **`45 7 * * 2-6`**, time zone **Europe/Berlin** (the Mac's own), grace **3 hours**: the job runs Tuesday to Saturday at 03:15 and 07:45, and the 07:45 run always answers. With "period 1 day" the check went red every Sunday about 10:50 and was still red on Tuesday, so a failure that morning told nobody (R3-OPS-3). A check made that way: open it on Healthchecks.io, Change Schedule, Cron | success only when the nightly job had no failure **and** the backup wrote and read back its encrypted off-box copy; `/fail` for anything else, a backup that is not set up included. Nothing else pings it, so it stays red until the next good night; a night the job does not run turns it red by itself at 10:45. The engine's check then gets a `/log` line only |
| `HEALTHCHECKS_RELEASE_URL=https://hc-ping.com/…` | `kaibot auto-release` | Simple, period **1 day**, grace **6 hours** | success after a healthy promotion and about once a day (every 20 hours at most) while nothing is wrong: the engine runs steadily on its release, or the owner put it on hold or switched auto-release off. `/fail` for a refused or rolled-back promotion, "ALSO FAILED" included. After a `/fail` the check stays red for at least 20 hours; the success that ends it names a release that is still refused, so a later `/fail` rings again (R3-OPS-2: without a success it rang only once) |

Without these lines both jobs ping the engine's check as before. A failed backup now runs again at the 07:45 catch-up
the same day. After an off-box copy has been written once, "not set up" (iCloud Drive signed out, the key gone) is a
failure, not a warning; give it up on purpose by deleting `~/Projects/kaibot-backups/.offbox-ok`.

No pings at all (Mac off, asleep, offline, service stopped) turns the check red after period + grace (about 20
minutes). Without `HEALTHCHECKS_PING_URL` the alarms are off: one line in `healthcheck.log`, and (audit 8 O8-4, #2042) the line
"The Mac's alarms are off" on the Safety page plus one `mac_alarms_off` event, repeated every 7 days while they stay off. A failed nightly job shows there too
("The Mac's nightly job failed", with what to do) and writes one `daily_job_failed` event. The service leaves
`mac_alarms.json` and `daily_job.json` in `data/live`; the engine puts them into its heartbeat (`mac`). Both need a
running engine, so they do not replace the ping address.
The dead-man in Supabase has a check of its own too, pinged from the database, not the Mac
([failsafe.md](failsafe.md#dead-man-alerts-audit-2-77-717)). The research runner has a check of its own ([research_runner.md](research_runner.md#one-time-setup-owner-on-the-mac)).
Every one of these pings from a known machine. The heartbeat watched from **outside** the engine's host (a scheduled
GitHub Actions workflow, not the Mac) is `scripts/heartbeat_watch.py`: [monitoring.md](monitoring.md) (#729, #852).
`./scripts/service.sh stop` and `hold` record a planned stop first, so those two do not page for it.

## Restarts: updates and FileVault (#853)

The third audit (O-19) found the engine silent from 28 Nov 2026 00:56 UTC: all three heartbeats stopped within four
seconds, with no `engine_stop`. That fits a restart (an overnight macOS update, a power cut) on a Mac that then
waited for someone at the keyboard. Two settings decide whether the Mac comes back by itself:

- **Updates.** "Download only" (above): an update restarts the Mac only when you install it.
- **FileVault or automatic login: one of the two, not both** (Apple: automatic login is turned off while FileVault
  is on).
  - **FileVault on** (the disk is encrypted at rest): after any restart the Mac waits at the unlock screen, and the
    engine, the watchdog and the runner start only when you unlock it. The alarms off the Mac (the dead-man's
    alert-only tick, the outside heartbeat watcher; [monitoring.md](monitoring.md)) page within minutes. During a
    session the dead-man acts on the account.
  - **FileVault off and automatic login on**: the Mac comes back by itself after a power cut or a restart. The disk is
    not encrypted, so the `.env` keys are readable to anyone with the Mac in hand.

`./scripts/run_engine.sh --check` prints which of the two is set (`mac_restart`), as a WARNING when the Mac would not
come back by itself. It never fails on it: the choice is the owner's. **The owner's choice (4 Dec 2026, decision 22,
[22_owner_decisions_4_dec.md](../decisions/22_owner_decisions_4_dec.md) rows 1-2):** **automatic login, not
FileVault**; macOS updates **download only**; the Mac is **off at weekends**, each weekend stop a planned stop
(`./scripts/service.sh stop`, `kaibot.planned_stop`), so the weekend alarms expect it. The restart check of #853
("after a restart with nobody at the keyboard the heartbeat is fresh within five minutes") is therefore made on a
weekday, outside 09:30-16:00 ET.

## Kill switches, strongest last

1. Dashboard: **Pause** (no new entries) or **Flatten and stop**.
2. `./scripts/service.sh hold`: the engine stops cleanly and is not started again.
3. Alpaca paper dashboard: cancel all orders and close all positions by hand.
Today's rule has no stop, so nothing sells its shares while the engine is off; the watchdog and the database's dead-man
cancel open buys and raise the alarm when the engine dies during a session (`docs/ops/failsafe.md`).

## Recovery

| Symptom | Do this |
|---|---|
| Healthchecks "down", no fail message | The Mac is off, asleep or offline, or the service is stopped. `./scripts/service.sh status`. After a power cut the Mac restarts, logs in and starts the engine by itself. |
| `kaibot engine exited with code N` repeating | `./scripts/service.sh logs`. Code 3 = the lease (another engine runs somewhere: `docs/ops/run_engine.md`, "Engine lease"). Code 1 at start = a key missing in `.env`, a missing, lightweight or off-main release tag, an unpinned start with `KAIBOT_FOLLOW_MAIN=0` (`./scripts/release.sh --latest`), or local edits. Code 4 = the journal (`docs/ops/ledger.md`). It retries every minute; fix and wait, or `hold` while you look. |
| `kaibot engine refused to start (exit code 5)` every ~6 minutes | The run holds multi-day shares and the engine has no daily path: set `KAIBOT_MULTIDAY=on` in the `.env` (`docs/ops/run_engine.md`, "When a start is refused"). The service waits 5 minutes between tries; the next one starts by itself once it is fixed. |
| `kaibot engine exited cleanly without a stop request inside a session` | The engine ended by itself (no `service.sh stop`, no logout) while the market was open, as on 24 Nov. Since #852 the service exits 1 for it, so launchd starts it again in about a minute; outside a session (weekdays 09:30-16:00 New York) a clean exit still stays stopped until the next calendar start. `./scripts/service.sh logs` for why it ended. |
| `kaibot halt: …` | Read the reason on the dashboard. Entries stay off for the session; positions are still managed. |
| `kaibot stalled` | Process alive but no tick for 10 minutes. `./scripts/service.sh restart`. |
| `kaibot engine_gap: engine gap: no engine heartbeat for …` | The engine was off or frozen for that long (usually the Mac asleep). `./scripts/run_engine.sh --check` (any FAILED mac_sleep line: `sudo pmset -a sleep 0 disksleep 0 autorestart 1`; any FAILED mac_schedule line: `sudo pmset repeat cancel`); check the dashboard for a late or missed multi-day decision and `logs/fetch_daily.log` for the nightly refresh (run `./scripts/fetch_daily.sh` by hand if it is missing: resumable, it skips what it has). |
| "waiting for Docker Desktop" in the log | Open Docker Desktop; the service starts within a minute after it is up. |
| A bad release | `touch data/AUTO_RELEASE_OFF` (so the auto-release job does not promote it again), then `./scripts/release.sh <previous rel-* tag> --force` and `./scripts/service.sh restart`. The previous tags are in `./scripts/release.sh --show` and `git tag --list 'rel-*'`. |
| Restore local files | Backups are encrypted in iCloud Drive's `kaibot-backups` (10 days). `./scripts/restore_drill.sh --offbox --ask-key --keep --into ~/kaibot-restore` rebuilds and checks them in that folder; copy back what you need with the engine stopped ([backup_restore.md](backup_restore.md)). The price-history cache is not backed up: it downloads again. |

## Backups

`scripts/backup_local.sh` (nightly from the daily agent, safe to run by hand) packs `data/live` (holder id, trial
log, running release, and any `*.sqlite` journal copied consistently with `sqlite3`), the release pin and history,
the research stores (`data/fundamentals` without its download cache, `data/listings`, `data/reports`, `data/alarm`,
`data/trials.jsonl`), the runner's `done.json` and the logs into
`~/Projects/kaibot-backups/kaibot-<date>-<time>.tar.gz` with a `MANIFEST.sha256`, copies it encrypted off the Mac and
then deletes it here (`KAIBOT_BACKUP_DIR`, `KAIBOT_BACKUP_KEEP_DAYS`; [backup_restore.md](backup_restore.md)). Once set up (`./scripts/backup_local.sh --setup`), an
age- or openssl-encrypted copy also goes to iCloud Drive or an external disk (`KAIBOT_BACKUP_OFFBOX_DIR`); a copy that
cannot be written fails the daily job. Until it is set up, the daily job ends with a WARNING and a Healthchecks
`/log`, not a `/fail` (with `HEALTHCHECKS_DAILY_URL`, a `/fail` on the nightly job's own check). Once a copy has
been written, losing the setup is a failure; with iCloud Drive a full iCloud (`brctl quota` under two copies) is too,
and the newest 3 off-box copies are never pruned (audit 6 O-3, #1551). The secrets file is never included: it needs its own second copy off the Mac.
`./scripts/restore_drill.sh` restores into a temporary folder and checks it. All of it:
[backup_restore.md](backup_restore.md).

## A second paper account as staging

To try a release candidate before promoting it, without touching the real paper run:
- Open a second free Alpaca paper account and a second free Supabase project (the lease and results are per
  database, so staging must not share the main one; apply the migrations there).
- Put its keys in a second file, `~/Projects/kaibot-secrets/staging.env` (same keys as `.env`; never in the repo).
- Run it on **another computer** (or the Mac while the main engine is on hold), in its own clone:
  `KAIBOT_ENV_FILE=~/Projects/kaibot-secrets/staging.env KAIBOT_RELEASE=<candidate tag> ./scripts/run_engine.sh`.
  On the same Mac the local guard refuses a second engine while the main one runs, by design.
- Promote with `release.sh` only after a clean staging session.

## A cloud host (option only, not built)

Decision 11 stands: the Mac first; moving is the stakeholder's call. The same image runs on any Docker host with
`docker compose up -d` (restart policy built in; `docs/ops/run_engine.md`, "Moving to a cloud VM later"). On a VM,
cron replaces the launchd agents (`scripts/service_run.sh daily` at 03:15 Berlin) and the same
`HEALTHCHECKS_PING_URL` works. Stop and uninstall the Mac service first: one engine at a time.
