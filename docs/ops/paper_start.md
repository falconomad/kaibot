# Starting the trend_momentum paper experiment

> **After the move** ([one_kaibo_folder.md](one_kaibo_folder.md), not before): `~/Projects/kaibot` below is
> `~/Library/Kaibo/engine`, and `falconomad/kaibot` is `falconomad/kaibo`. Secrets and backups stay where they are.

For the stakeholder, on the Mac. Decision: `docs/decisions/15_engine_v3.md` section 11 (13 Nov 2026). Issue #133.

**What this is.** `trend_momentum` **failed the ten-year test** (Gate B). You decided to run it on **paper only**, as a
labelled experiment, to see how the engine handles a book held for weeks. It never trades real money. A good paper
result does not change the Gate B verdict, and it does not count as Gate C.

**Exposure caps** (the share of the paper pot the rule may hold): Careful 30%, Balanced 60%, Hunter 100%.
**The engine stops the experiment itself** when the rule's own book is 13% (Careful), 21% (Balanced) or 27% (Hunter)
below its peak. You decided this on 13 Nov 2026 ("option A, as tested"). When that happens the engine writes a
`book_drawdown` halt and a `multi_day_book_ended` event, cancels the rule's open orders, sells every `trend_momentum`
position at market, and **retires the rule**: it trades in no later run either, until you re-enable it yourself
(step 9). The intraday rule and the run carry on. The
level's intraday run-drawdown end (4% / 8% / 12%) is unchanged. Once the rule trades, it is measured without the
rule's own result, and when it is reached it still ends the whole run and sells everything.

**Limits** (confirmed as tested): at most 30 names, at most 40% in one sector, at most your level's position size per
name (10% / 15% / 20%), a 3% cash reserve, never leverage.

## The one command

On the Mac, **outside 09:30-16:00 New York time** (15:30-22:00 Berlin), in Terminal:

```
cd ~/Projects/kaibot
./scripts/go_live_paper.sh
```

It does steps 1 to 7 below in order and stops with a plain message at the first thing that is not right. It is safe
to run again: every step checks first and changes only what is not yet as it should be.

1. Gets the latest code (`git pull --ff-only`). If the engine is pinned to a release (`data/RELEASE`,
   `./scripts/release.sh --show`), it does not pull: the pinned release must contain the go-live
   (`allow_overnight: true`), or it stops and asks you to run `./scripts/release.sh main` first.
2. Turns shorting off on the Alpaca paper account (`./scripts/alpaca_no_shorting.sh`). If Alpaca does not confirm
   (for example the keys are rejected), it stops here and changes nothing.
3. Sets `KAIBOT_MULTIDAY=on` in `~/Projects/kaibot-secrets/.env`. It adds or replaces that one line, keeps a copy
   `.env.bak.<date-time>` next to it, and never prints the file.
4. Stops an engine already running on this Mac, because two engines must never run at once. If one you started
   by hand does not stop, it asks you to press Ctrl-C in that terminal window and run it again. The service is
   unloaded until step 6, so it cannot start a second engine meanwhile; if the command stops after this step, the
   engine stays stopped until you run it again.
5. Makes the code and its packages ready (`./scripts/run_engine.sh --prepare`: the pinned release or `main`, then
   the install; no engine runs after step 4), then runs `./scripts/run_engine.sh --check` as the service will run
   it. The check is read-only (#832) and must end with `ALL GOOD` and show `KAIBOT_MULTIDAY` on, overnight allowed
   and the rule loaded. Otherwise nothing is installed.
6. Installs the always-on service (`./scripts/install_service.sh`). The engine then starts at every login (and at
   boot, if this user logs in automatically: System Settings, Users & Groups) and is restarted after a crash, and the daily bars are refreshed every night and at every login.
7. Prints a short summary: shorting off, multi-day on, overnight allowed, your level and the rule's cap, the stop
   line, the next decision evening (a Tuesday after the close) and the first possible buys (that Wednesday, sent
   from 15:50 New York), and how to stop: `./scripts/service.sh hold`.

**The Mac switched off at the weekend is fine.** On Monday the engine starts by itself when you log in, and the
daily-bar refresh also runs at login, so Friday's bars are in long before the rule needs them (it decides on Tuesday
evenings). A Saturday-morning refresh missed while the Mac was off changes nothing.

The sections below explain each step, for reference or to do it by hand.

## 1. Stop the engine

- Started by hand: press Ctrl-C in its window.
- Always-on service: `cd ~/Projects/kaibot && ./scripts/service.sh stop`.

**Nothing sells or stops the held shares until the engine is back**: today's rule has no stop, so none rests at Alpaca
([failsafe.md](failsafe.md)).

## 2. Get the latest code

```
cd ~/Projects/kaibot
git status                         # must say "nothing to commit"; if not, tell Product before going on
./scripts/run_engine.sh --prepare  # the pinned release, or main; then its packages. Starts nothing
```

No `git pull` by hand in this folder ([always_on.md](always_on.md#new-code-reaches-the-engines-folder-only-at-a-start-832)):
`--prepare` gets the code and refuses while an engine runs (step 1 stopped it). If you pinned a release
(`docs/ops/always_on.md`), ask Product which tag to pin first.

## 3. Database (Product does this; you only confirm)

`docs/ops/migrations_pending.md`. 0014-0018 were applied by Product on 13 Nov 2026, and **0019 on 13 Nov 2026 at
about 18:55 CET** (one dead-man job, `kaibot_deadman`; its checks passed). What is left for you:

1. **You: turn Shorting off on the Alpaca paper account.** In Terminal:

   ```
   cd ~/Projects/kaibot
   ./scripts/alpaca_no_shorting.sh
   ```

   It reads your paper keys from `~/Projects/kaibot-secrets/.env` and never prints them. It refuses anything but the
   paper account. It must end with `OK: shorting is off on the paper account`, after `no_shorting = true` and
   `shorting_enabled = false`. If it says `NOT CONFIRMED` or `FAILED`, do it by hand: Alpaca dashboard, switch to
   the **paper** account, Account Configurations, **Shorting: off**, Save. Either way, this stops a late stop order
   from ever opening a short.
2. That is all: 0019 is applied. Shorting off and 0019 together are what make holding over the close safe. Without
   0019 the off-box dead-man would sell every position at 15:56 if the engine went quiet, the multi-day ones
   included.

## 4. Switch multi-day rules on (the engine's environment)

Open `~/Projects/kaibot-secrets/.env` in a text editor and add one line:

```
KAIBOT_MULTIDAY=on
```

Exactly `on`. Anything else (`true`, `1`, `yes`) counts as off. Only `trend_momentum` comes on. `mom_12_1_band` stays
off (`config/profiles.yaml`, `multi_day.rules`).

## 5. Allow overnight holding (the level limits)

Done in the repository: Product set `all_levels.allow_overnight: true` on 13 Nov 2026. It has an effect only with
`KAIBOT_MULTIDAY=on` (step 4), which stays your one switch. With the flag off the engine trades nothing: since
M10 ticket 1.19 (#444) the retired intraday rule is off the live loop (`intraday.enabled: false` in
`config/profiles.yaml`), so the passages below about "the intraday rule" describe that path only when it is
switched back on. Do not edit `config/profiles.yaml` by hand on the Mac: the start script could then no longer pull new
code.

## 6. The daily bars (automatic with the always-on service)

The rule decides on **daily bars**, the same daily store the ten-year test used (`data/daily`, written by
`./scripts/fetch_daily.sh`, free Alpaca data). The engine never downloads it itself. Alpaca's daily bar is complete
at **20:15 New York time**, and the engine reads nothing before that.

1. **First time (once, by hand):** run `./scripts/fetch_daily.sh` with `data/universe/former_members.csv` in place,
   as for the ten-year test (`docs/ops/daily_bars.md`). The rule's universe is the S&P 500 as of each day, so the
   store needs the former members too.
2. **From then on it is automatic** if the engine runs as the always-on service (`./scripts/install_service.sh`,
   `docs/ops/always_on.md`). If you installed the service before this change, run `./scripts/install_service.sh`
   once more so it picks up the new schedule. The nightly job refreshes the store every Tuesday to Saturday at
   **03:15** Mac time, then again at **07:45** to catch up if the first run failed. In New York that is 21:15 or
   22:15 (the two clocks change on different dates) and 01:45 or 02:45, so always after the day's bar is complete
   and well before the next open, all year. Its output goes to `logs/fetch_daily.log` in the kaibot folder. A failed
   refresh sends the usual alarm when alarms are set up. The Mac must be on and logged in. A run missed while it
   slept starts when it wakes, and the job also runs at every login and boot (a Mac switched off at the weekend
   catches up on Monday).
3. **Without the service:** run `./scripts/fetch_daily.sh` yourself after 20:15 New York time, before the next open.
4. **If the refresh is missed:** the rule decides nothing for that session and sends no `trend_momentum` orders.
   Held positions are kept. The engine's heartbeat says it in plain words
   (`detail.multi_day.note`: **`no decision today: daily store not refreshed`**), and a `multi_day_no_decision` event names the missing day.
   Nothing is bought on stale data. `trend_momentum` decides only once a week (on the evening before the first
   session from Wednesday on), so only that evening's refresh is critical.

The engine reads the store from `~/Projects/kaibot/data/daily` by default. Set `KAIBOT_DAILY_DATA=/path/to/folder`
in the `.env` only if your store lives somewhere else (the folder that **holds** `daily/`). When the engine runs in
Docker, `./scripts/run_engine.sh` hands it that folder read-only, so nothing else is needed.

The engine also checks that the refresh **finished**: if most stocks are still missing the day's bar (for example
the script stopped half-way), it waits and decides nothing, as if you had missed the evening.

**Missing the decision evening skips a week.** The rule decides only once a week (see below). If the store is not
refreshed before the open of that session, there is no decision that week: nothing new is bought, and a held name the
rule would have sold is kept until the next week's decision.

**What happens each day** (New York time):

- After the close, once the bars are in the store: the rule decides for the next session. The decision is written to
  the engine's journal (`multi_day_decision` event). `trend_momentum` decides once a week (the first session from
  Wednesday on) and re-sizes every second week.
- Next session, from 15:50 until 15:57: the engine sizes the decision against the run's equity at the last close
  (the portfolio builder: whole shares, 3% cash reserve, at most 40% in one sector, at most 30 names, within your
  level's caps) and sends **DAY market orders** to Alpaca paper (`multi_day_orders` event). Since #337 it no longer
  uses closing-auction (`cls`) orders: Alpaca paper runs no auction and let most of them expire unfilled. The
  orders normally fill within a minute or two, before 16:00. Each fill is booked once (`multi_day_fill`). Shares an
  order still had left at 16:00 expire and are reported (`multi_day_unfilled`): a buy's rest waits for the rule's
  next decision, a sale's rest is sent again at the next session.
- Sales always go out. Buys wait while entries are blocked (paused, daily stop, the book not matching Alpaca), but
  only until 15:57. A buy still blocked then is dropped for that day, and the next weekly decision decides again.
- If the daily stop fires, the engine cancels the rule's buy orders that have not filled yet. Its sales stay.
- The 15:55 flatten of the intraday rule never sells `trend_momentum` positions.
- The intraday rule leaves alone any stock `trend_momentum` holds or has an order in that day. Alpaca refuses an
  order while an opposite one is open in the same stock, and both books share one position per stock.
- On an early-close day (for example the day after Thanksgiving, 13:00 close) the orders go out from 10 minutes
  until 3 minutes before the close (12:50-12:57).
- No buys while Alpaca says shorting is on for the paper account (step 3). The engine says so
  (`multi_day_shorting_on` event).
- The rule has no stop of its own, and since #1867 (21 Dec 2026) no fail-safe gives it one. An emergency stop left
  from before that is taken over and cancelled before the rule's next orders go out.

## 7. Check, then start

```
cd ~/Projects/kaibot
./scripts/run_engine.sh --check
```

The check is read-only (#832): it tests the code and packages that step 2 made ready and changes nothing. It must
end with `ALL GOOD`, and the `multi_day` line must show:

- `"KAIBOT_MULTIDAY": "on"`
- `"allow_overnight": true` (still `false` until step 5 is merged)
- `"rules_loaded": ["trend_momentum"]`
- `"overnight_cap_pct"`: 30, 60 or 100 for your level (0 while `allow_overnight` is false)
- `"experiments"`: one entry with `"label": "Experiment: failed the ten-year test"`, `"evidence": "failed_gate_b"`,
  `"real_money": false`, and your level's `max_exposure_pct` and `retire_drawdown_pct`
- `"daily_store"`: its `path`, and a `last_session` that is the last trading day (step 6)

Pick the level when you start the run on the dashboard (Careful, Balanced or Hunter), as usual. Then start the engine:

- By hand: `./scripts/run_engine.sh`
- Always-on service: `./scripts/service.sh start`

Start at least 30 minutes before the open.

## 8. See that it is running

- **Dashboard, Health:** Engine is green, and its code version is the one you pulled.
- **The experiment label:** the engine writes it in every heartbeat (`detail.experiments`) and in each day's
  `session_start` event. The dashboard does not show the label yet. Frontend adds it (it reads
  `heartbeat.detail.experiments[].label` and `.evidence`). Until then, step 7's `--check` is the way to see it.
- **Positions:** the rule decides after the close and buys or sells near the next session's close (DAY market
  orders sent from 15:50 to 15:57 ET). Its positions show on the Live page under `trend_momentum`.
- **No stop while the engine runs.** The rule as registered has no stop ("No fixed stop" in
  `docs/prereg/trend_momentum.md`), so the engine places none and the position rows say the stop is `none_by_design`
  (`missing` before migration 0028). That is expected.
  If the engine goes quiet, the watchdog (on the Mac) and the off-box dead-man cancel the rule's buy orders that have not filled, and raise the
  alarm. **Nothing sells or stops the held shares until the engine is back** (since #1867; the interim state of #2089,
  the owner's choice is open).

## 9. Stopping the experiment

- **When the book's drawdown end is hit** the engine has already sold the rule's positions and **retired** the rule
  (see the top). The heartbeat says, for example, `trend_momentum retired: book fell 21.3% from its peak on
  2026-11-20`. A restart or a new run does not bring it back. To end the experiment, also remove
  `KAIBOT_MULTIDAY=on` as below.
- **Re-enabling a retired rule** (only if you decide to, after talking to Product): copy the exact line the engine
  shows for it (heartbeat `multi_day.rules.trend_momentum.reenable`, and in the `multi_day_retired` event), add it
  to the `.env`, and restart the engine. It looks like this, with the retirement's own id after the colon:

  ```
  KAIBOT_REENABLE=trend_momentum:2026-11-20.a1b2c3
  ```

  The engine reads it once at start-up and records it (`multi_day_reenabled` event). Any other value, the date
  alone included, is refused (`multi_day_reenable_refused` event) and the rule stays retired. Remove the line again
  afterwards. Left in place it does nothing, because it names that one retirement only. A later retirement, even
  on the same day, gets a new id. Then start a new paper run: the run whose book reached its end stays ended (`multi_day.book`),
  so it buys nothing more, also with the rule switched back on.
- **One bad price does not retire the rule:** the book's drawdown must be past its end on two checks at least a
  minute apart.
  A price that is old (a bar more than 5 minutes back) or far from the last close (more than 10%) counts only when
  Alpaca's own price for the position agrees with it; after 15 minutes without a new bar Alpaca's price counts
  alone. A holding whose share count differs from Alpaca's, or that has a split or similar action that day, is
  counted at its last close until that is cleared; the other holdings are still checked (M9 ticket 1.1). The
  events `multi_day_book_unchecked` and `multi_day_book_unconfirmed` name a holding the check cannot see today.
  The run whose book hit its end keeps its book closed: the rule trades again from the next run on (dashboard,
  new run), not in that run.
- **Stop it for good** (you decide): dashboard, **Flatten and stop**. This first cancels the rule's orders that have
  not filled, then sells everything, the multi-day positions included. Do it outside 15:50-16:00 New York time if you
  can: in those minutes the rule's own orders are going out and filling, so one may fill before it can be
  cancelled. Check the Live page the next morning. Then remove `KAIBOT_MULTIDAY=on` from the
  `.env` (or set it to `off`) and restart
  the engine. With the flag off the engine refuses to load the rule.
- **Pause new buys only:** dashboard, **Pause entries**. Held positions are kept; the rule's sales still go out. A buy
  order already sent that day is not cancelled by a pause and still fills (normally within minutes of 15:50).
- **Engine off for a while:** `./scripts/service.sh hold` (or Ctrl-C). The watchdog and the dead-man keep the
  multi-day positions and place no stop for them: they move with the market. Both cancel open buys at once,
  and at the close they sell only intraday shares. When the engine starts again it picks up where it left off: a decision already taken
  is not taken again, and an order already sent is not sent twice.

Real money is never switched on from this rule. If a rule passes Gate B one day, real money is a separate decision
(Gate D), and it stays yours.
