# Daily bar store (story S84, issue #124)

Raw daily bars from 2016 for SPY, the 11 sector ETFs and the 288 stocks of `config/universe_history.yaml`, with a
table of splits and dividends, kept under `data/daily`. Prices are adjusted when they are read, as of a decision
date: signals read adjusted prices, orders and costs read raw prices. This repairs audit finding E4 (bars
split-adjusted as of the download date, cost floors applied to back-adjusted prices, no dividends in the strategy
or in the SPY benchmark). **Live data too** (audit 3, D-18): since the multi-day path went live the engine reads this store every evening for its decision and its daily-data checks, so a fetch, a check and a fix here are live-trading changes.

## The one command (on the Mac, from the repo root)

```
./scripts/fetch_daily.sh
```

| | |
|---|---|
| What it does | downloads the bars and the corporate actions, then runs the offline checks |
| Time | about 7 minutes for today's 300 symbols (about 17 minutes while the engine runs); the checks take 1-2 minutes more |
| Size | about 180 MB of transfer, 50 MB on disk |
| Basis of both numbers | an estimate, not a measurement: about 620 requests, and file sizes measured on synthetic data of the same shape |
| The point-in-time S&P 500 (story S83, #847) | every other company of the index since 2016 is added, as of a date inside its life, the list built from the membership itself (`--pit-universe`); expect roughly double |
| The store's own keys (#1124) | a full run also asks every SYMBOL@ASOF key the store holds whose series is still alive, under that key, so a member added by a newer checkout (the runner's `--key` jobs) stays current even when the fetch runs on an older release; ended keys, holes and plain keys are not added |
| Resumable | stop with Ctrl-C and run it again: finished symbols are skipped |
| Requests | two per symbol plus a few dozen for the corporate actions, at 120 a minute (40 while the engine runs); Alpaca allows 200 |
| Other forms | `./scripts/fetch_daily.sh --status` (what is stored), `./scripts/fetch_daily.sh --check` (checks only, no keys) |

The keys are read from `~/Projects/kaibot-secrets/.env` (or `KAIBOT_ENV_FILE`) and never printed. Logs:
`logs/fetch_daily.log`, `logs/fetch_daily_check.log`. **After the first run, send `data/daily/check/summary.txt`
to the Data team**: it answers the open questions listed under "Not verified" below.

Run it again whenever fresh data is wanted. Raw bars of the past never change, so a symbol is downloaded again
only when a new session may exist; a delisted series is never downloaded twice. A session is stored once it is
complete (20:15 New York time: extended-hours trades still add to the day's volume until 20:00).

For a hand-picked list: `.venv/bin/python scripts/fetch_daily.py --symbols NBIS,CRWV` (SPY plus exactly these), or
`--no-universe --symbols-file some.csv` (only the lines of that file). All options: `--help`.

## What is stored

```
data/daily/bars/symbol=<KEY>.parquet      raw bars of one company, one row per session
data/daily/bars/symbol=<KEY>.empty        asked, nothing usable came back (JSON says why)
data/daily/holes.csv                      the hole log: every key without usable bars
data/daily/ref_all/symbol=<KEY>.parquet   Alpaca's own adjusted close and volume as of the same fetch (check only)
data/daily/corporate_actions.parquet      splits, stock dividends, cash dividends; spin-offs and name changes as information
data/daily/check/                         what the checks found (see "The checks")
```

`KEY` is the ticker (today's company with that ticker), or `TICKER@YYYY-MM-DD` for a ticker requested as of a date.
The second form comes from `--symbols-file`, a CSV with the header `symbol,asof_date` (the contract with story
S83, #123). It is needed because a ticker can belong to different companies over time: `DOW@2017-06-30` is the
old Dow Chemical, `DOW` is the company listed in 2019. If Alpaca does not know the ticker on that date it answers
for the ticker alone, which may be another company; the fetcher detects this (no bar within 10 days of the date)
and logs a hole (`asof_not_covered`) instead of storing the wrong company.

**Bars** (`bars/`): `date` (session date, New York), `o h l c` (raw prices, as traded), `v` (raw shares),
`n` (trades), `vw` (volume-weighted price), `available_ts` (UTC, 20:15 New York time of the session: when the
complete bar can first be known).

**Corporate actions**: `key`, `symbol`, `type` (`forward_split`, `reverse_split`, `stock_dividend`,
`cash_dividend`, `spin_off`, `name_change`), `ex_date`, `ratio` (new shares per old share: 4.0 for a 4-for-1
split, 0.1 for a 1-for-10 reverse split, 1.05 for a 5% stock dividend), `cash` (dividend per share), `special`,
`foreign`, `process_date`, `record_date`, `payable_date`, `cusip`, `id`, `dup`, `raw` (the row as Alpaca sent it).

- An action is tied to a key when the ticker matches and the ex-date lies inside that key's bars.
- Alpaca sometimes lists one payment twice (two ids, often two CUSIPs). A row with the same key, type, ex-date,
  amount and special flag as an earlier row gets `dup = true` and is skipped by the reader. Nothing is deleted.
- A record of Alpaca's that is not an action of that share gets `dup = true` too, by a reviewed line with its evidence
  in `src/kaibot/ingest/corporate_action_refused.csv` and never without one (R17-QA-1: RJF, a 30% stock dividend of
  13 Apr 2023 that never was). Each fetch prints it. The line holds the refused ratio: a ratio Alpaca corrects
  under the same id is applied again. One cash dividend listed under two ids with another `special` flag has a line
  too, with its cash and the company's own source (R18-ENGINE-3: TDG, $90, 2 Sep 2025); the live engine reads it as
  well. Two equal payments can be real (F, 18 Feb 2025), so none is left out without a line. Actions Alpaca lacks are in `corporate_action_fixes.csv`.
- Spin-offs and name changes are stored but not applied to prices (see "Known limits").

## Reading it

```python
from kaibot.ingest.daily_store import DailyStore

store = DailyStore("data/daily")
raw = store.panel(symbols, "2016-01-01", "2026-11-11")   # (sessions x symbols) arrays: o h l c v, split, div
sig = raw.adjusted("total")                              # splits, stock dividends and cash dividends removed
sig_split = raw.adjusted("split")                        # splits and stock dividends only
then = raw.adjusted("total", as_of="2020-06-30")         # the history as it looked after that day's close
spy = store.total_return("SPY")                          # date, close, dividend, split, ret, index
```

The rule, for a session t on or before the decision date D:

```
adjusted[t] = raw[t] x the factor of every action with  t < ex-date <= D
    split or stock dividend:  1 / ratio            (volumes: x ratio)
    cash dividend:            1 - cash / (last raw close before the ex-date)      ("total" only)
```

- **No look-ahead.** An action that goes ex after D is not applied, sessions after D are not visible, and the
  price on D is the raw price of D. The view as of D is computed from data up to D only (a property test changes
  everything after D and requires an identical result, bit for bit).
- **Why a fast harness may still adjust once.** The series adjusted as of the last session, cut at D, equals the
  series as of D times one constant per symbol (also a property test). Returns, price over its average and any
  other ratio are therefore identical. Levels are not: divide an adjusted level by `sig.factor[i, j]` to get the
  tradable price of session i.
- **Total return** of a session is `(close x split + dividend) / previous close - 1`: the dividend counts on its
  ex-date and is reinvested at that close, as in a total-return index. `raw.total_return("SPY")` gives the daily
  series aligned with the panel; `store.total_return("SPY")` a table with the index.
- **Positions** live on raw prices. `raw.carry(i, j, qty)` returns the shares now held and the cash dividend of a
  position held at the previous close; `raw.hold(j, i_entry, i_exit, qty)` does it for a whole trade. A position
  bought on the ex-date does not get that dividend; one sold on the ex-date does.
- `source="auto"` (see the checks) uses Alpaca's own factor for the keys whose table failed the check.

## Hand-off to Backend-quant: `multiday.py` (#113) and `multiday_core.py` (#127)

Both modules read one `DailyBars` (o, h, l, c, v, c1555, v_first, v_last) built by `multiday.load_or_build_daily`
from the minute history, which is split-adjusted as of its download and has no dividends; `multiday_core` imports
`DailyBars`, `Engine`, `Indicators` and `closes` from `multiday`, so both change in the same place. The store gives
the same fields twice, once per side:

```python
minute, _ = load_or_build_daily(data, symbols, start, end)        # unchanged: the only source of the 15:55 price
panel = DailyStore(data / "daily").panel(symbols, start, end, intraday=minute.to_frame())
adj = panel.adjusted("split", source="auto")                      # "total" only after a prereg amendment, below
raw = DailyBars.from_frame(panel.to_frame(), symbols)             # market side: orders, costs, stops, filters
sig = DailyBars.from_frame(adj.to_frame(), symbols)               # signal side: scores, averages, returns
f = adj.factor                                                    # adjusted level / f[i, j] = raw level of session i
keep = np.isfinite(raw.c[:, raw.col(spy)])                        # SPY's session calendar, as today
raw, sig, f = raw.keep_sessions(keep), sig.keep_sessions(keep), f[keep]
spy_tr = panel.total_return(spy)[keep]                            # cut every panel array with the same mask
```

- `o h l c v` come from the store (official open and close, full-day volume). `c1555`, `v_first`, `v_last` exist
  only inside the day, so they come from the `intraday` frame and are put back on the raw basis; a day whose
  minute close is more than 5% from the stored close is dropped (`panel.notes`). Without minute data (former
  index members) `c1555` is NaN, so a rule that decides at 15:55 cannot trade them, and the official close never
  stands in for a 15:55 price; `v_first` and `v_last` are then 2% of the day's volume (the number
  `DailyBars.make` already uses).

**One rule for both files: anything compared over time reads `sig`; anything that becomes an order, a cost, a
share count, a stop or a dollar filter reads `raw`.** An `Indicators` for the engine is built from `sig` and
converted: `ind = indicators(sig)`, then `ind.atr / f` (raw dollars of that session); `sigma` and `ret` are ratios
and stay; `adv` is computed on `raw` (`raw.c * raw.v`; a split leaves dollar volume unchanged, a dividend
adjustment would understate it).

`multiday.py` (the engine and the four first-look rules):

| Where | Reads | Why |
|---|---|---|
| `Engine(bars=...)`: `enter`, `sell`, `adjust`, the gap and stop checks in `step`, `half_spread`, `buy_px`, `sell_px`, `cost_parts`, `sell_fees`, whole shares, `max_position_pct` | `raw` | the price the order would have met (audit E4, next paragraph) |
| `Engine(ind=...)`: `ind.atr` for the initial and trailing stop, `ind.sigma` for impact, `ind.adv` for caps | the converted `ind` above | a stop in adjusted dollars is wrong by the factor; a 1-for-10 reverse split would put it 10x too far |
| the rules in `multiday_rules.py`: new highs, averages, momentum ranks, `ret` | `sig` | a split in `raw` reads as a 75% loss and triggers every filter |
| `MIN_PRICE`, `MIN_ADV` | `raw` | the filters are about tradable dollars |
| corporate actions on open positions, at the start of `Engine.step(i)`, for every open position | `qty, cash = panel.carry(i, j, qty)`: add `cash` to the account; divide the stop, `hi_close`, the fill and the last mark by `panel.split[i, j]` | without it a held position shows a split as a loss and earns no dividend; with it "the trades explain the equity" still holds if the dividend is booked as its own line (`dividends`) next to `pnl` |
| `spy_buy_and_hold` | `panel.total_return(spy)[i0:i1 + 1]` (the price-only version stays as `spy_price_only`) | the benchmark gains about 1.2 points a year (audit E4) |
| `equal_weight_benchmark` | `raw` prices, plus `panel.carry` for the dividend of each held stock | the same cost model on the same prices as the rules |

`multiday_core.py` (`trend_momentum`, `mom_12_1_band`, the random control, Gate B):

| Where | Reads | Why |
|---|---|---|
| `Signals(bars, ind, ...)`: `closes`, `regression_score`, `momentum_score`, `below_avg` (100-day average), `big_move` (15% move in 90 sessions), `market_on` (SPY over its 200-day average) | `sig` and `indicators(sig)` | a 2-for-1 split is a 50% "move" on `raw` and would bar the stock for 90 sessions |
| `Signals.ok` (`c >= MIN_PRICE`, `adv >= MIN_ADV`) | `raw.c`, the raw `adv` | as above |
| `Signals.atr20` and `Signals.c` inside `target_shares` | `atr20 / f` and `raw.c` (or compute both from `sig` and divide by `f[k, j]`) | `shares = equity x atr_risk / ATR(20)` must use the dollars of session k; on `sig` an old bar of a later-split stock gives up to 40 times the shares |
| `run_rule` and `matched_random_control` | `Engine(raw, converted ind, ...)`, `Signals(sig, ...)` | the control must use the same prices as the rule it is matched to |
| `gate_b` mark 2 | `panel.total_return(spy)` as `spy`; drop the "price only until S84" detail and `mark2_price_only` becomes the verdict against total return | the prereg's mark 2 is "SPY total-return CAGR" |
| `RESIZE_BUFFER` and `plan` (current against target shares) | held shares after `panel.carry` | otherwise a split makes every held name look 4 times over target |

**Prereg note (before a real-data run on the store).** Both preregs (`docs/prereg/trend_momentum.md`,
`mom_12_1_band.md`, item 1) define the close as "the last regular-hours minute, split-adjusted, no dividends". The
store's `c` is the official close (normally the closing auction, a few basis points away) and `adjusted ("total")`
also removes dividends. To stay inside the frozen construction use `adjusted("split")` for the signals; where the
prereg's minute close matters, keep the minute-derived `minute.c` as the signal close (it is split-adjusted as of
its download, so it equals the store's split-adjusted series up to one constant per symbol, except for the sessions
check 1 lists as "another split basis"). Switching the signal side to the official close or to `"total"`
(dividend-adjusted momentum) is a change of the construction and needs a prereg amendment first. The benchmark
change to total return is already registered ("total return once S84 has landed") and needs none. Dividends
credited to held positions are an accounting fix, not a rule change.

- **Keys to leave out**: `store.adjustment_report()`; for a key with `split_basis_days > 0` the table and
  Alpaca's bars disagree about a split, so its share count cannot be carried through that date (the check prints
  these keys as a warning).
- **Former members** (S83) appear as `TICKER@DATE` keys; `store.keys()` lists everything that has bars and
  `store.holes()` what Alpaca could not serve.

**Why costs must use raw prices (audit E4).** The cost model has absolute floors: `half_spread = max(1 bp of the
price, $0.005)` (`replay/sim.py`) and `min_spread = max(..., $0.01)` (`broker/shadow_costs.py`). NVDA traded near
$100 in early 2017. Its two later splits (4-for-1, then 10-for-1) put that bar at about $2.50 in a back-adjusted
series. Half a cent is 1 bp of $100 but 20 bp of $2.50, on each side, and the per-share fee is charged on forty
times as many shares. That is the 30 to 60 bp per round trip, instead of about 5, of the audit. On `raw` the
floors apply to the price the order would really have met, so the distortion disappears with no change to the
cost functions themselves.

## The XLC hole (audit E3)

XLC, the communication-services sector ETF, was launched in June 2018 (the check prints its first bar). The
intraday features need the sector ETF on the same dates, so the 18 stocks mapped to XLC produce no candidate
before about mid-July 2018. Those stocks did not lack a sector before that: the sector did not exist yet. It was
formed from the old telecom sector plus selected technology and consumer-discretionary companies, and the
matching changes to XLK and XLY took effect after the close of 21 September 2018 (launch announcement of the
fund). Until then each of the 18 stocks was in one of those older sectors.

| Treatment | What it means | Verdict |
|---|---|---|
| Use the sector each stock really had on each date (XLK or XLY before the reshuffle, XLC after) | exact, and also repairs "the sector map is today's, fixed" | correct; needs a dated sector map, which belongs with the point-in-time universe (S83) |
| Continue XLC backwards with SPY before its first bar | sector-relative features become market-relative for those stocks until June 2018 | simple and honest; recommended now |
| Build a synthetic sector index from the 18 members | keeps a sector-like series | adds today's membership to the past; not recommended |

Inside Data's folders: `panel.spliced_close("XLC", "SPY")` returns XLC's close with the sessions before its first
bar filled from SPY's moves and joined at that bar without a jump (use an adjusted panel; the filled levels are
synthetic, so use them for returns, betas and relative strength only). The check prints XLC's first bar.
**Hand-off:** the gap itself is in `src/kaibot/replay/features.py` (minute bars of the sector ETF). There the
same fallback is one substitution: for sessions before XLC's first bar, pass SPY's bars as the sector series of
those 18 stocks.

## Revised bars and the hold (#1236, #1526, #2024)

Every stored value a later answer changes is a row of `data/daily/revisions.csv`; the run's totals are in
`data/daily/check/revisions.json`. More than 20 changed values that **count** hold the store: no fetch-complete marker, no
multi-day decision, one Healthchecks `/fail` ping, until a person has looked at `revisions.csv` and runs
`./scripts/fetch_daily.sh --confirm-revisions`. Nothing confirms a hold by itself.

- **Counts,** on a bar of the last 630 days: every open, high, low or close, whatever the size; any value of a bar older
  than the 10 newest stored sessions; a volume that changes by more than 20 % or a vwap by more than 0.1 %; a value that cannot be compared.
- **A download that stops early** (an HTTP error, the engine's 45-minute limit) leaves its count in
  `data/daily/check/revisions_pending.json`; the next run judges it with its own (#2029). Over the limit already: the
  hold opens at the stop (exit 4). A finished run and a confirmation empty the count.
- **Routine, does not count:** a smaller change of volume or vwap on one of the 10 newest stored sessions. Alpaca
  settles these every night (15 to 22 Dec 2026: about 500 values a night, volume by up to 12.4 %, vwap by up to 0.022 %).
  `revisions.json` has `values` (all), `routine`, `counted` and `counted_keys`.
- **A bar more than 630 days old does not count** (owner, 31 Dec 2026): the live path reads 600 days. Two exceptions still
  count: a close, and a volume that Alpaca's adjusted series did not follow (raw / adjusted of that day moved by more than
  0.1 %), because the split check reads the whole file. Left out means: recorded, in `routine`, no hold. It can change a
  later test on past prices. The case: 30 Dec 2026, 2,730 values of 9 Oct 2019, 25 Oct 2021 and 26 Jan 2022 stopped the
  weekly decision.
- **The tickers of the owner's own lists do not count** (audit 8, D9-1): the live path never reads them. Their changes are
  rows of `revisions.csv` and a line in the log, no more; a count of theirs an older release left is under `hand_picked`.

What a volume is used for: the multi-day rules buy only stocks whose 20-day average of price x volume is at least $50
million. One day's change moves that average by a twentieth of it for an average day (12.4 %: about 0.6 %; 20 %: 1 %), so
it can only decide for a stock already that close to $50 million. The daily vwap is stored and used by no rule.

### While the store is held (audit 8, D8-2, D8-3)

- **What you see:** Home and Safety say "The daily prices are held for your check" as soon as the hold is open; the
  engine's note, `multi_day_waiting`, `multi_day_data_late` (with `held: true`, at 03:30 ET) and a side run's note name
  the same reason and the confirmation. The prices are in: another `./scripts/fetch_daily.sh` ends with exit 4 again.
- **What goes on:** only new decisions wait. A decision already taken is sent, sales and buys, also by an engine that
  restarted since; the pre-send checks (a move over 10 % from the sizing close holds a buy back) apply as always.
- **What to do:** look at the newest rows of `data/daily/revisions.csv` (key, date, field, old, new). Compare a few with
  a second source. Right: `./scripts/fetch_daily.sh --confirm-revisions`. Wrong: do not confirm, tell the Data team.
- **After it:** a running engine starts one fetch within a minute, that fetch writes the fetch-complete marker, and the
  rule decides if the send window (15:50 ET) has not opened yet. Without a running engine run `./scripts/fetch_daily.sh`.
- **The engine starts no fetch while the store is held**, so a hold uses none of its six tries for the session.

## The fetch-complete marker, the lock and shorter answers (#848, audit 3 D-7, D-14)

- **The marker.** A full run of `scripts/fetch_daily.py` (the universe and the point-in-time members, with the
  corporate actions: what `fetch_daily.sh` and the engine's own fetch ask) ends by writing
  `data/daily/fetch_complete.json`: `{"through": <the last complete session>, "keys": …, "finished_at": …}`. A run
  for `--symbols`, `--key` or without the actions does not write it. Once the store has the marker, the live loader
  decides on session k only when the marker says k. Before that the decision waits ("the daily fetch for k has not
  finished"), and the engine's fetch is started again. A store without the marker (filled before #848) is read as
  before, and the next full run writes it.
- **A live stock without the session's bar** (halted, or just delisted; #1235, audit 8 D8-4). The first run that lacks
  it writes no marker (exit 1) and the next asks again. Still no bar at the second ask 3 hours later (the night job's
  01:45 ET run), or at the third ask whenever: the marker is written and names it under `missing` with the reason. A
  stock the last marker named with the same last bar is named at its first ask. More than 1 % of the live stocks (at
  least 5) without a bar is a vendor that is late: never recorded, no marker. The log, the marker and each decision's
  record (`fetch.missing`) name every stock left out; the daily-data checks block a buy of it.
- **One lock for every writer.** `fetch_daily.sh` and the engine's fetch run under `data/fetch_daily.lock` and pass
  `--lock-held`. Any other run of `fetch_daily.py` (the documented repair, a runner job) takes the lock itself. While
  another fetch holds it, the run asks nothing and says "Another daily fetch is running". Temporary files carry the
  writer's process id, so two writers never share one.
- **A shorter answer is refused.** When Alpaca's answer for a key lacks a stored session, the file is kept as it is and
  the line says `REFUSED a shorter answer`. The new bars of that answer are not taken either, so the key has no bar of
  the session and is treated like a stock without one (above; audit 8, D9-2): the first run ends with 1 and writes no
  marker; the second ask 3 hours later writes it and names the key under `missing` with the reason ("Alpaca's answer
  lacks 1 stored session(s)"). Buys of it are blocked that day. From the next night on it is known: its new bars are
  added beside the stored ones, and the marker names it under `kept` (audit 8, D10-1). Not when Alpaca serves none of
  its last ten stored sessions: that can be another company under the old ticker, so nothing is added, the marker names
  it under `missing` and buys stay blocked until the weekly full download. More than
  1 % of the live stocks (at least 5) is a fault at Alpaca: never recorded, no marker, run again later. A key that
  holds the session already (the holiday night asks again) blocks nothing and is named under `kept`.
  - **It ends by itself** at the key's weekly full download, once that has as many sessions as the file, not
    counting the withdrawn ones kept beside new bars; the log then says which stored session is gone.
  - **To take Alpaca's history at once**, after a check against a second source, run the command the log names:
    `fetch_daily.py --refresh --allow-shorter --symbols TICKER`, or `--key SYMBOL@DATE` for a dated key. Then
    `./scripts/fetch_daily.sh`, if the store has no marker yet.
  - **SPY and the sector funds never lose a stored bar.** SPY's bars are the sessions every check counts by: without its
    bar of a day all other bars of that day fail the hard check and no price can be used. So when Alpaca withdraws one,
    it stays as stored and the new bars are added, at every night's run, at the weekly full download and with
    `--allow-shorter`. The marker is written, the log and the marker's `kept` name the bar. Nothing to do.
  - **A wrong stored bar of SPY or a sector fund** (audit 8, D10-2). Look the day up at a second source first.
    1. Alpaca serves the right bar now: `.venv/bin/python scripts/fetch_daily.py --refresh --symbols SPY` takes it, and
       `revisions.csv` lists the change. A bar of the last ten sessions is corrected by the next night's run anyway,
       an older one by the weekly full download.
    2. Alpaca serves no bar of that day: it stays. No command removes or overwrites it, on purpose. Without SPY's bar the
       whole day is unusable for every stock, while one wrong close moves SPY's 200-day average by a 200th of the error.
       If the error is large, tell the Data team: a price typed in by hand needs a second pair of eyes.
    Never delete the file: the next run would build SPY without that day.
  - A run by hand for single keys still ends with 1 on a shorter answer.

## The checks (`./scripts/fetch_daily.sh --check`, offline)

1. **Minute history against the daily bars**, for 20 fixed symbols (splits, large dividends, spin-offs, renamed
   and reused tickers) and 10 drawn with a fixed seed. Every session of `data/bars_1m` is turned into one bar the
   way the harness does it and compared with Alpaca's daily bar on the same split basis. Nothing is corrected on
   either side. Expected: the open matches on most days; the close differs on most days by a few basis points
   (the minute bars stop at 15:59, the daily close is the last trade of the day, normally the closing-auction
   print); the 09:30-15:59 minutes hold less than the daily volume (closing auction and extended hours). A close
   more than 5% apart is not an auction effect but another split basis (minute files downloaded before a later
   split, or a split missing from the table); those sessions are counted and listed separately.
2. **The corporate-actions table against Alpaca's own adjusted bars**, for every key. The ratio of Alpaca's
   `adjustment=all` series to the raw series is the factor Alpaca applies; it is compared step by step with the
   table's. Verdict per key: `ok`, `mismatch`, `noisy` (rounding too coarse to verify), `no_reference`.
3. SPY's dividends per calendar year (fewer than four is called out) and XLC's first bar.

| File in `data/daily/check/` | Content |
|---|---|
| `summary.txt` | the findings in plain words (also printed) |
| `minute_vs_daily.csv` | every compared session: difference of open, high, low, close in basis points, volume ratio |
| `minute_vs_daily_summary.csv` | per symbol: how often each price differs, median, 95th percentile, largest |
| `adjustment.csv` | per key: verdict, number of differing steps, days on another split basis |
| `adjustment_steps.csv` | every differing step: date, the factor Alpaca applies, the factor the table gives, class |

Step classes: `missing_in_table` (Alpaca adjusts, the table has nothing), `spin_off` (the table lists a spin-off
there), `dropped_duplicate` (the table has a row there that was flagged as a repeat), `factor_differs`.
`adjusted(source="auto")` uses Alpaca's factor for every `mismatch` key and the table for the rest, and records
which in `adj_source`.

## When the bar integrity check fails (#169, #230)

`./scripts/fetch_daily.sh` (and the nightly job, `logs/fetch_daily.log`) ends with a line like
`Bar integrity: 741 keys: 688 clean, 53 warn, 0 error.` The details are in `data/daily/check/integrity.csv`,
one row per finding (`key, date, severity, kind, detail`), and in `integrity_summary.csv`, one verdict per key.

**Exit code.** 0: no error inside the engine's 600-day window. Warnings and older errors ("Old findings") are only
listed. 3: at least one error inside that window. Anything else: the download or the check stopped.

**Warnings** (`missing_sessions`, `stale`, `jump`, `zero_volume`, `off_stamp`) never block anything. A `jump`
with no corporate action is usually real news, or a spin-off or split missing from the table: compare the date
with `adjustment_steps.csv`. Fix the table, not the bars.

**What the engine does with errors** (only with `KAIBOT_MULTIDAY=on`, on the keys the evening's view loads, over
its 600-day look-back). The heartbeat's `multi_day.note` says which case applies.

| Case | Engine | Heartbeat |
|---|---|---|
| One stock (up to 1% of the view) with `bad_price`, `ohlc_order`, `bad_volume` or `not_a_session`, **not held** | left out of tonight's view (never bought), the rule decides on the rest | `decided without X: daily prices failed the check (...)` |
| The same in a stock the rule **holds** | the position is kept exactly as it is (not sold, not resized) and the rule decides the rest (#1523); event `multi_day_held_kept` | `kept X as held: daily prices failed the check (...)` |
| A stock whose raw close stepped by a **split ratio** in its last 5 bars with no split in the corporate-actions table (#850: whole ratios 2-200, fractional forward splits from 5-for-4; a rise only at a whole reverse ratio) | left out of tonight's view; a rule that **holds** it keeps that position as it is (no "gap" sale on a wrong adjusted series) for at most 5 sessions and decides the rest (#1523). Not held at all when a second witness says it is a real move: the step day traded at 3x or more its usual dollar volume (a split leaves dollar volume as it was) and Alpaca's adjusted series, if it covers the day, shows no split there; then the rule judges the fall itself. After 5 sessions a real fall is the rule's to judge, and buys stay blocked for 60 sessions (`split_not_applied`). **A split**: add it to `src/kaibot/ingest/corporate_action_fixes.csv` (with its source); it clears at the next fetch. **A real move** the witness missed: add `KEY,DATE` (the step's bar) to `src/kaibot/ingest/real_moves.csv`; from the next evening the rule judges that stock again. Never add a fake split for a real move | `... split_not_applied: close ratio 0.667, no split in the table (dollar volume 1.0x usual); kept as is up to 5 sessions. Real move: KEY,DATE in ingest/real_moves.csv; ...` |
| SPY or a sector ETF, any structural error (`duplicate_date`, `unsorted`, `early_available`), more than 1% of the stocks, or a bars file that cannot be read | no rule decides; positions are kept, pending sales and the book's own run end still work | `no decision today: daily prices failed the check (...)` |

Live, `early_available` means a bar stamped before 20:15 ET of its session, which is the stamp the store itself
writes. The live session calendar is SPY's own bars, not the rule-based `nyse_sessions`.

**Repair one key** (on the Mac, from the repo root). Download it again:

    .venv/bin/python scripts/fetch_daily.py --env ~/Projects/kaibot-secrets/.env --refresh --symbols KEY
    ./scripts/fetch_daily.sh --check

If Alpaca serves the same bad bar again (a vendor print), tell the Data team with the `integrity.csv` row. For a
stock that is not held, nothing else is needed: the gate leaves it out every evening until it is repaired.

**Quarantine.** Do not move or delete a bars file to get rid of a finding. A held stock that is missing from the
store is sold by the daily path ("not in the daily view"). If a held stock's bars cannot be repaired, decide with
Product whether to close the position by hand. Until then that position is kept as it is and the rule decides the rest.

## The two outside comparisons and their alarm (#1237, #1238, #1526, #2051)

After every download the night job compares the last session's closes and volumes with Massive's, and the membership
with the IVV fund's holdings. Both only report: no price, marker or decision changes. Each night's two verdicts are in
`logs/fetch_daily.log`, after `== second source check` and `== index holdings check`.

| Verdict | Message |
|---|---|
| WARN: a close differs by over 0.5 %, over 10 % of the volumes by over 2 %, or the median volume by over 0.5 % | once that night |
| WARN: a stock is in one list and not in the other for 2 sessions | once a night until `sp500/supplement.csv` is right |
| UNAVAILABLE / UNREADABLE: the source did not answer | on its third night in a row, then every 28 days while it lasts. It counts as said only when the ping was delivered (not without `HEALTHCHECKS_PING_URL`, not after a failed send); until then it is tried every night. An outage ends when the source answers, not when the Mac misses a night |

Volumes from 0.5 % on are listed in `check/second_source.json` and do not count one by one: Alpaca itself settles them for days
(#2024). `tests/unit/test_quiet_nights_2051.py` plays eight ordinary nights around the index change of 21 Dec and
Christmas. They are modelled on the measured figures, not recorded.

## Custom-list tickers (#1015)

A ticker the owner adds to a custom list (Strategy -> Focus -> My lists) is not in the night's download. When a list
with new tickers is saved, the dashboard asks "Download 10 years of history for backtesting?". Yes queues the tickers
in Supabase (`kaibot.history_request`, migration 0062; `kb_request_history`). The night job drains the queue right
after `./scripts/fetch_daily.sh`, under the same lock: `scripts/service_run.sh daily` -> `scripts/fetch_custom_history.py`
(log `logs/custom_history.log`; `KAIBOT_CUSTOM_HISTORY=0` skips it). Nobody starts anything by hand.

- Same fetch as the index names: `daily_bars.fetch_key` from 2016 (raw bars, each with its availability time 20:15 ET,
  plus Alpaca's adjusted reference), then holes.csv, the manifest (keys.csv), the corporate actions of every key, and
  `scripts/check_pit_store.py` (its verdict goes into the log).
- A ticker the index download already holds (the universe file, or a current S&P 500 member's `SYMBOL@ASOF` key) is
  `ready` under that key at once and never fetched twice. Every other ticker is stored under its plain ticker. Such a
  key denotes no company of the point-in-time membership, so the live view never reads it. It is listed in
  `data/daily/hand_picked.csv`, and `fetch_daily.py --check` lists its integrity findings on a line of their own
  without failing the night.
- Statuses on the dashboard: queued, downloading, ready (with a note for a short or delisted history), failed with the
  reason (a ticker Alpaca does not know, or one delisted before 2016). When Alpaca cannot be reached, the requests wait
  for the next night. A request fails after 3 such nights, and Yes queues a failed ticker again.
- The nightly run keeps every ready hand-picked ticker current (a fresh key costs no request).
- `python scripts/fetch_custom_history.py --status` lists the requests (reads Supabase only).

Research on a list: `python -m kaibot.engine.research --strategy <rule> --universe list --tickers NBIS,CRWV,...
--end 2024-12-31`. The report, its summary and its trial rows carry **hand-picked list: hindsight and survivorship
bias** (`universe_mode: hand_picked`). Each list is a configuration of its own (`list-<sha8>` in the trial id), so it
counts in the trial registry. `scripts/gate_v3_rescore.py` lists such runs apart and never scores one as its rule's
verdict.

## Alpaca parameters

Checked against docs.alpaca.markets on 12 Nov 2026 (bars reference, corporate-actions reference, market-data FAQ,
plan table):

- `GET https://data.alpaca.markets/v2/stocks/{symbol}/bars`: `timeframe=1Day`; `adjustment=raw` (the default;
  `split` adjusts price and volume, `dividend` and `spin-off` price only, `all` applies the three); `feed=sip`;
  `limit` up to 10000 a page with `next_page_token` / `page_token`; `start` and `end` inclusive; `asof=YYYY-MM-DD`
  finds the company that had the ticker on that date (default: today; if the ticker is not found on that date the
  answer is for the ticker alone).
- SIP history is free when `end` is at least 15 minutes old; history since 2016; 200 calls a minute.
- Daily bars are built from trades, stamped with midnight New York time. Extended-hours trades add to the daily
  volume but not to open, high, low or close; "official open / close" prints change nothing.
- `GET https://data.alpaca.markets/v1/corporate-actions`: `symbols`, `types` (among them `forward_split`,
  `reverse_split`, `stock_dividend`, `cash_dividend`, `spin_off`, `name_change`), `start`, `end` (inclusive,
  default today), `limit` up to 1000, `page_token`. Not sent, so their defaults apply: `region=us`,
  `data_quality=complete`, `sort=asc`. Results are sorted by `process_date`. Other documented types
  (`unit_split`, mergers, `redemption`, `worthless_removal`, `capital_gains_distribution` and more) are not requested.
- Re-checked on 12 Nov 2026: both reference pages show the parameters above but no response schema; the FAQ
  pages fetched do not state the 2016 start of history or the 200 calls a minute (taken from the plan table and
  `config/sources.yaml`).

**Not verified** (the documentation is silent or the page shows no schema; the first run settles each):

| Question | What the code assumes | How the first run answers it |
|---|---|---|
| Field names of the corporate-actions response | `corporate_actions.<type>s[]` with `symbol`, `ex_date`, `process_date`, `new_rate` / `old_rate` (splits), `rate` (dividends), `special`, `foreign`; `source_symbol` (spin-offs), `old_symbol` / `new_symbol` (name changes); `cusip` and `id` if present. Sources: a July 2024 example on Alpaca's forum (splits), a third-party client library (dividends, stock dividends, spin-offs), an Alpaca changelog entry (the `<type>s` list names); not the reference page | rows by type and the ex-date range are printed; another shape stops with a clear error; a field under another name shows as rows "left out" or as `missing_in_table` steps |
| Does the free plan serve `/v1/corporate-actions`? | yes (project research; `scripts/smoke_test_keys.py` probes it) | HTTP 403 stops the run and says so; the bars stay |
| How far back do corporate actions go? | to 2016 | the first ex-date is printed; `missing_in_table` steps and "fewer than 4 SPY dividends" show a shorter history |
| Do `start` / `end` filter on the process date, may `end` lie in the future, is there a maximum range? | one request from 2016 to today + 120 days | a 400 or 422 switches to one calendar year per request, automatically |
| Meaning of `stock_dividend.rate` | settled (R17-QA-1): `rate` is the total (1.05 for 5%), `additional_rate` the extra (0.05); `common.stock_dividends.stock_dividend_ratio` | Alpaca's changelog of 12 Dec 2026, <https://docs.alpaca.markets/us/changelog/2026-12-12-additional-rate-6d2e88d>. Not the check against Alpaca's adjusted bars: those apply no stock dividend (CBSH, 1 Dec 2022, 2 Dec 2025, 1 Dec 2026) |
| Are actions booked under a former ticker returned for today's ticker (META / FB, ELV / ANTM)? | not relied on | `missing_in_table` steps before the rename date for those keys; `source="auto"` covers prices meanwhile |
| What `asof` returns for a delisted ticker (the page describes renames only) | the old company's bars | holes with `asof_not_covered` in `holes.csv` |
| How Alpaca rounds adjusted prices, and its exact dividend formula | none assumed: the check tolerates rounding and 25% of a dividend's size | `noisy` verdicts |
| Field names of the bars response (`bars`, `t o h l c v n vw`, `next_page_token`) | as `scripts/fetch_history.py` has used them since M0 | - |

## Known limits

- **Spin-offs** are not applied by the table: the parent shows the loss of the spun-off value on the ex-date. In
  signals `source="auto"` removes it (Alpaca's factor); a simulated position is not credited the new shares, which
  understates the return of the few affected names. Mergers and delistings are not in the table: the last bar is
  the last price (terminal returns for holes are story S83).
- A dividend is credited on its ex-date, not on its pay date. When a dividend and a split share an ex-date the
  dividend is taken per share held before the split. An action lands on the first bar on or after its ex-date.
- Two genuinely separate payments with the same ex-date, amount and special flag would be read as one (the
  repeat flag); the check reports them as `dropped_duplicate` if Alpaca's own bars apply both.
- Capital-gains distributions (a type Alpaca added in August 2026) are not requested: none are expected for
  stocks, SPY or the sector ETFs. If Alpaca's bars adjust for one, the check shows it as `missing_in_table`.
- The corporate-actions table is rebuilt on every run; an action Alpaca adds late appears with the next run.

## Corporate actions by company, the volume bound (#851, audit 3 D-9, D-21)

- **Actions joined by company.** Alpaca's rows carry only a ticker. A key that denotes an index member is now
  joined by its company's ticker periods (`sp500_pit.Membership.ticker_periods`, from `ticker_map.csv`): the fetch
  asks the actions of every ticker the company was listed under, and a row goes to the key when its symbol was the
  company's ticker on the row's date. ELV holds ANTM's dividends of 2016-2022, BALL the 2017 split listed under BLL,
  BNY BK's dividends before 2026-05-20; META no longer holds the dividends of the ETF that used the ticker META
  before Meta Platforms. Name changes and spin-offs may sit 10 days either side of a rename. Keys of no member (SPY,
  the sector ETFs) are joined by their ticker, as before. The next full fetch rewrites the table; research re-runs
  then differ slightly from the runs on record (more dividends credited to renamed names).
- **A bound on volume.** A bar whose volume is more than 50 times the median of the key's previous 60 bars (at least
  20; splits and stock dividends of the table taken out) is flagged, never deleted (D6-3, #1524): both readers
  (`DailyStore.bars`, `panel`) keep the bar and its prices, read its volume as unknown (so a false print cannot
  inflate the 20-session dollar volume), log a warning, and `panel` names it in `notes["volume_flagged"]`. Only
  earlier bars set the median (point in time). The nightly check lists each as `volume_bound` (a warning: it never
  fails the run); the live gate's checks read the stored volume. Why not drop it: 50x is what a real collapse or
  takeover trades (SIVB on 9 Mar 2023 about 60x). Until D6-3 the readers dropped those days, so a held name in a
  crash was not rankable and sold for "rank" instead of on its real price, a false 50x print on a held name's
  decision bar sold a healthy holding, and research skipped the worst days of failing companies. A wrong price is
  the integrity and envelope checks' business, not the volume bound's.
