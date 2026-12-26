# Alpha Vantage earnings backfill (free tier, research only; #797, decision 20)

> **After the move** ([one_kaibo_folder.md](one_kaibo_folder.md), not before): `~/Projects/kaibot` below is
> `~/Library/Kaibo/engine`, and `falconomad/kaibot` is `falconomad/kaibo`. Secrets and backups stay where they are.

Research data only: the engine never reads it. Free tier only (stakeholder, 26 Nov 2026): 25 requests a day and
5 a minute per key, shared with the owner's other uses of the key. The backfill spends at most **20 a UTC day**
(`--budget`, never above 23), **13 s apart**, and stops at the first rate-limit answer. 500 symbols: about 25 days.

## Owner setup (once, about 2 minutes)

1. Add one line to **`~/Projects/kaibot-secrets/data.env`** (create the file with mode 600 if it does not exist
   yet; it is the data-only key file of #712, see [secrets.md](secrets.md)):

   ```bash
   ALPHAVANTAGE_API_KEY=<your key>
   ```

2. Check it (prints "configured (not shown)", never the key; sends no request):

   ```bash
   cd ~/Projects/kaibot && ./scripts/fetch_av_earnings.sh --check-key
   ```

   No `git pull` in `~/Projects/kaibot` (#832): it is the engine's folder, and its code changes only at an engine
   start ([always_on.md](always_on.md#new-code-reaches-the-engines-folder-only-at-a-start-832)). If the script
   is missing or older than this page, restart the engine outside market hours first.

3. Nothing to schedule. Since #891 (audit 3 O-9) the nightly batch is a step of the service's daily job
   (`scripts/service_run.sh daily`, `com.kaibot.daily`, 03:15 Tuesday-Saturday), once a day, after the daily bar
   refresh. It runs with the service's `PATH` and logs to `logs/av_earnings.log`. Its exit code is part of the daily
   job's Healthchecks ping: `/fail` ("kaibot daily job failed: av_earnings") when it fails, which the catch-up run
   at 07:45 tries again. It installs nothing: it runs on the checkout's `.venv` as it is, and a missing `.venv` is a
   failure that says so. The old separate agent `com.kaibot.av-earnings` of `--install-daily` is removed by the
   daily job itself on its next run, and by `uninstall_service.sh`. To leave the batch out:
   `KAIBOT_AV_EARNINGS=0` in the `.env`.

   Check the morning after: `tail -n 20 logs/av_earnings.log` ends without `FAILED`, and
   `select max(fetched_at) from kaibot.earnings_calendar;` is that night's time.

The research runner also has the script on its allow-list (`ops/runner/allowed.yaml`, heavy so the quiet window
defers it) and a first queued batch (`av-earnings-2026-11-27`, results on #797). The runner and the daily job count
against the same daily total (`data/earnings/alphavantage/state.json`), so together they never pass 20 a day.

## What it does

`scripts/fetch_av_earnings.py` asks `function=EARNINGS` for each symbol of the engine universe (the 500 current
S&P 500 members), alphabetically, skipping symbols already cached. Only when every symbol is cached are cached
symbols older than 100 days re-read, oldest first.

| Answer | What happens |
|---|---|
| quarterly rows | stored as received in `data/earnings/alphavantage/raw/<SYMBOL>.json` |
| `Information` or `Note` (rate limit) | not stored; no more requests until the next UTC day; exit 0 |
| `Error Message` about the key | stops for the UTC day; exit 2, also at the later runs of that day: check the key |
| `{}` or another `Error Message` | recorded as "no data" in `state.json`, asked again after 14 days (#877, D-17), before any 100-day refresh |
| network/HTTP error | the request counts; the run stops; exit 1 |
| no key anywhere | `WARNING`, no request, exit 0 |

The key is read (that name only) from `data.env`, else from the `--env` file, else the environment. It goes out as
the `apikey` query value, which the HTTP layer redacts in every log line. `./scripts/fetch_av_earnings.sh --status`
shows progress (cached n/500, requests used today) without sending anything.

## Upcoming earnings on Home (display only, migration 0054)

Before the backfill, once a UTC day, the script spends **one** request of the same daily budget on
`function=EARNINGS_CALENDAR&horizon=3month` (one CSV of every US symbol's next reports), so the backfill gets the
other 19 (it always keeps that one request free while the calendar has not run that day, also with
`--no-calendar`). It keeps the engine universe's rows, caches the CSV as `data/earnings/alphavantage/calendar/<day>.csv`
(a month kept), and writes them through 0054's upsert-and-prune (upsert by symbol and fiscal quarter, then delete past
report dates). **Who writes (#838, migration 0058):** signed in as the helper (`helper.env`,
[helper_role.md](helper_role.md)) through `public.kb_helper_calendar_refresh`, as soon as that works; until then
(no `helper.env` yet, 0058 not applied, the helper not registered) with the `.env`'s `SUPABASE_SERVICE_KEY` (that
name and `SUPABASE_URL` only, never printed) through `kaibot.earnings_calendar_refresh`, as before, with a `WARNING`
that says why. So the card never goes stale while the setup waits, and the first run on which the helper's path
works uses it and nothing else (`calendar written (helper)`). A `helper.env` that holds a service key is refused and
never worked around.
Home's "Upcoming earnings" card (`kb_upcoming_earnings`, owner only) shows the held stocks' reports in the next 30
days, with "Data: Alpha Vantage" and a "last updated" note when the data is more than two days old.

- Neither path working (no helper and no service key, or 0054 not applied): a `WARNING`, the CSV stays on disk, and
  the next run writes it without a new request. The card shows nothing before 0054.
- Rate limit or key error on the calendar: same rules as the backfill (nothing stored, the day stops).
- **Display only.** The engine never reads the calendar. The pre-earnings filter of decision 20 (section 3) must pass
  gate v3.1 and get the stakeholder's approval before any decision uses report dates.

## Reading it

`kaibot.data.av_earnings.AVEarnings(...).known_as_of(symbol, date)`: only reports usable at that date's open, by
the conservative rule (from the open of the first session after `reportedDate`). EPS values are split-adjusted;
`surprise_pct` is not affected by splits. Details: [decision 20](../decisions/20_earnings_surprise_drift.md).

**Licence:** personal, non-commercial. Flag to the stakeholder before any multi-user exposure.
