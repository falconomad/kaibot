# Linux units for the cloud VM (audit 4 O-7, #1256)

The systemd counterparts of every launchd job the Mac installs, for the move in
[cloud_move.md](../cloud_move.md). Nothing installs them: on the VM the owner copies them to `/etc/systemd/system/`,
then `sudo systemctl daemon-reload` and `sudo systemctl enable --now kaibot-watchdog.service kaibot-engine.timer
kaibot-daily.timer kaibot-collect-alt.timer kaibot-earnings-calendar.timer`. Every timer is in New York time
(`OnCalendar=... America/New_York`), so daylight saving needs no second rule, and `Persistent=true` stands in for
launchd's run-at-load catch-up. The units assume `/opt/kaibot` (checkout for building images), `/data` (the durable
disk), a `kaibot` user (uid 1000) and the rendered secrets in `/run/kaibot/*.env` (cloud_move.md sections 1 and 2).

| launchd job (Mac) | Installed by | Linux unit(s) | Note |
|---|---|---|---|
| `com.kaibot.engine` | install_service.sh | `kaibot-engine.service` + `.timer` | the promoted image (compose `engine`); restart on failure after 60 s |
| (watchdog, started by run_engine.sh) | run_engine.sh | `kaibot-watchdog.service` | compose `watchdog`; always on, independent of the engine unit |
| `com.kaibot.daily` | install_service.sh | `kaibot-daily.service` + `.timer` | `service_run.sh daily` (logs, backup, bars, both earnings fetches); needs the host venv |
| `com.kaibot.collect-alt` | install_service.sh | `kaibot-collect-alt.service` + `.timer` | shadow collector |
| `com.kaibot.earnings-calendar` | fetch_earnings_dates.sh --install-daily | `kaibot-earnings-calendar.service` + `.timer` | |
| `com.kaibot.av-earnings` | (retired: a step of the daily job since #891) | none | |
| `com.kaibot.auto-release` | install_auto_release.sh | none: releases on the VM are by hand | see "Releases" below |
| `com.kaibot.research-runner` | install_runner.sh | none: the research runner leaves the trading host | cloud_move.md section 3 |

`tests/unit/test_linux_units.py` keeps this table whole: a new launchd label in `scripts/` without a row here fails.

## Releases on the VM

`scripts/auto_release.py` is tied to launchd (`launchctl print`) and to `scripts/service.sh`. Position (QA-Ops,
12 Dec 2026; the owner or Product may change it): **on the VM releases are by hand** with the four commands of
cloud_move.md section 4, outside 09:30-16:00 ET, until auto_release.py has a systemd back end (`systemctl is-active
kaibot-engine`, `systemctl restart`) and its tests. The Mac keeps its unattended job until the cut-over.

## Not checked yet

The units have not run on a Linux machine. Audit 3's 15.1 asked for one rehearsal on a throwaway VM that completes
one paper session; that is the owner's step (it needs the cloud account) and is recorded in
`docs/ops/drill_records/` when done. `service_run.sh daily` has Mac defaults (`~/Library/Logs`, overridden here by
`KAIBOT_LOG_DIR`); the rehearsal is where its Linux run is proven.
