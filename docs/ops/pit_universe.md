# Point-in-time universe: S&P 500 membership by date (story S83, #123)

> **After the move** ([one_kaibo_folder.md](one_kaibo_folder.md), not before): `~/Projects/kaibot` below is
> `~/Library/Kaibo/engine`, and `falconomad/kaibot` is `falconomad/kaibo`. Secrets and backups stay where they are.

**Live data, not research data only** (audit 3, D-18). The live engine reads this membership every evening: the multi-day
decision ranks the index members of that day, and the daily-data check `universe_stale` blocks every buy when the
change log has had no new row for 95 days. An edit of `src/kaibot/ingest/sp500/` is a live-trading change: it takes effect at
the next evening's load of the checkout the engine runs, so it goes through the same review as code (see "An index
change is a release step" below). Audit finding E3, why it exists: the research universe
(`config/universe_history.yaml`) is today's 288 large caps applied back to 2016. Today's large caps are the decade's
winners by construction, so that universe flatters every rule that buys strength. Holding all 288 equal-weight made
+246% against SPY's +209%. This story builds the universe as it was on each day: S&P 500 members on day T, including
the companies that later left the index, were taken over or failed.

## What the stakeholder runs on the Mac

No `git pull` in `~/Projects/kaibot`: it is the engine's folder, and its code changes only at an engine start
([always_on.md](always_on.md#new-code-reaches-the-engines-folder-only-at-a-start-832)). If a script named here is
missing or older than this page, restart the engine outside market hours first.

```bash
cd ~/Projects/kaibot
./scripts/fetch_daily.sh                                   # every key, the list built from the membership itself
.venv/bin/python scripts/fetch_sp500_history.py            # 2 seconds, offline: data/universe/former_members.csv
.venv/bin/python scripts/fetch_sp500_history.py --holes    # 1 minute, offline: data/universe/holes.csv
```

Since #847 `./scripts/fetch_daily.sh` builds its list of point-in-time keys from the checkout's membership
(`fetch_daily.py --pit-universe`, the same lines `fetch_sp500_history.py` writes into `former_members.csv`), so a
committed index change is fetched the next night and no rebuild of the CSV can be forgotten. The CSV is still written
for the research scripts that read it (`run_experiments.sh`); `KAIBOT_FORMER_MEMBERS=<csv>` makes the fetch ask that
file's lines instead. If the store already holds today's 300 symbols, only the 442 point-in-time keys are added.

| | Today's 300 only (#124) | Plus the 442 lines of this story |
|---|---|---|
| Requests | about 620 | about 1,550 |
| Time | about 7 min (17 min while the engine runs) | about 17 min (about 45 min while the engine runs) |
| Transfer | about 180 MB | about 450 MB |
| On disk | about 50 MB | about 120 MB |

These are estimates scaled from #124's numbers (two requests per key, at 120 a minute or 40 while the engine runs).
Companies that left the index early have shorter histories, so the real numbers should be lower. The fetch is
resumable. All of it is free: Alpaca's own budget in `config/sources.yaml`, SIP bars older than 15 minutes.

## The numbers (committed change log, as of 12 Nov 2026)

**714 distinct companies** were in the S&P 500 between 1 Jan 2016 and 12 Nov 2026. 500 are members today and
**214 have left** the index. `former_members.csv` has **442 lines**:

- 214 companies that left the index;
- 225 current members that are outside the 288;
- 3 of the 288 under their new ticker (BK is now BNY, MMC is now MRSH, EQR is now VMRK), as a second chance in case
  the old ticker returns no bars.

Every line is a ticker requested as of a date inside the company's last membership spell. That date is 7 days before
the last membership day, so it falls before any delisting.

Companies are counted one per company: GOOG, FOX, NWS, UA and DISCK are dropped as second share classes. The index
itself has 503-506 lines.

| Year | Companies on 1 Jan | On 31 Dec | Distinct in the year | Added | Removed |
|---|---|---|---|---|---|
| 2016 | 498 | 500 | 526 | 28 | 26 |
| 2017 | 500 | 499 | 527 | 27 | 28 |
| 2018 | 499 | 500 | 523 | 24 | 23 |
| 2019 | 500 | 500 | 520 | 20 | 20 |
| 2020 | 500 | 500 | 517 | 17 | 17 |
| 2021 | 500 | 500 | 519 | 19 | 19 |
| 2022 | 500 | 500 | 515 | 15 | 15 |
| 2023 | 500 | 500 | 515 | 15 | 15 |
| 2024 | 500 | 500 | 517 | 17 | 17 |
| 2025 | 500 | 500 | 520 | 20 | 20 |
| 2026 (to 12 Nov) | 500 | 500 | 519 | 19 | 19 |

Added and removed count companies entering and leaving the index. A ticker change (FB to META) is neither. Over the
ten years, 221 company additions and 219 removals replaced about 44% of the index.

**Today's 288 research names against the index:** 53 of the 288 were not members on 1 Jan 2016.

- 49 joined later: ABNB, ALB, AMD, ANET, BX, CARR, CDNS, CEG, CHTR, COIN, CTVA, DD, DELL, DLR, DOW, DPZ, DXCM, ETSY,
  EXR, FANG, FTNT, HLT, HOOD, IDXX, IQV, KKR, LIN, LVS, LYV, MRNA, MRVL, MTCH, NOW, NXPI, ODFL, ON, OTIS, PANW, PLTR,
  RMD, SBAC, SNPS, TMUS, TSLA, TTWO, UBER, ULTA, VICI, WDAY. Many joined *because* they had risen: TSLA in Dec 2020,
  AMD in 2017, PLTR in 2024, COIN in 2025.
- 4 were never members: ALLY, PINS, SNAP, SOFI.
- 9 of the 288 have since left the index: AAL, ETSY, IPG, MTCH, CTRA, EA, AVB, CTVA, WBD.

Reproduce the table with `.venv/bin/python scripts/fetch_sp500_history.py --report`.

## Hand-off to Backend-quant (research harness `src/kaibot/replay/multiday*.py`)

The rule: **on day T, decide only from companies that were members on T and pass the liquidity filter on T.**
Data provides the membership half. The liquidity half already exists (`ind.adv >= MIN_ADV` on T).

```python
from kaibot.ingest.sp500_pit import Membership
m = Membership.load()                                  # committed log; no network
member = m.mask(bars.dates, bars.symbols)              # (sessions x symbols) bool, False for ETFs / SPY / non-members
# multiday_core.Signals and multiday_rules: replace the column-only mask
#   ok = isfinite(c) & (c >= MIN_PRICE) & (adv >= MIN_ADV) & mask[None, :]
# with
#   ok = isfinite(c) & (c >= MIN_PRICE) & (adv >= MIN_ADV) & member
```

- **Columns.** Load the 288 plus the keys of `former_members.csv` (store keys `SYMBOL@ASOF`) into one `DailyBars`.
  `m.keys(company)` gives a company's keys, preferred first, and `mask` uses the first one present. A 288 name keeps
  its plain ticker, so today's-list runs are unchanged.
- **Exits.** A held name that leaves the index stops being `ok`. Each pre-registration should state whether the
  rule's normal exit sells it, or whether the rule holds it until its own exit triggers. Ranking only `ok` names
  sells it on the next decision day.
- **Holes.** Bars can stop while a position is held (see the hole policy below). Close the position at its last bar,
  with the return `kaibot.ingest.sp500_pit.terminal_return(company)` applied to that bar's close. `data/universe/holes.csv`
  lists every such case with the company id; `m.spells[c]` gives the spells.
- **Gate B mark 5** ("holds on the point-in-time universe") can then be computed. Run each candidate twice, on
  today's 288 and on the member mask, and report the gap. `gate_b` in `multiday_core.py` still marks it `CANNOT`
  until then.
- **Sectors.** The member mask needs no sector map. Rules that use sector ETFs (the variant A trades) would need a
  sector for former members. That is not part of this story.
- **`kaibot.universe_daily`:** drop it from the plan. Research membership is a committed file read offline, and the
  live engine trades its own list. Nothing needs a database table. Dropping the table is Backend-quant's call
  (migrations).

## Hole policy

A **hole** is a membership spell for which the store has no usable bars: Alpaca's `holes.csv` from #124, or bars
that stop early. `--holes` writes one row per affected spell to `data/universe/holes.csv`. The columns are company,
key, spell dates, first and last bar, kind, member-days lost and terminal return. There are three kinds:

- `no_bars`: no key of the company has bars in the spell. The company cannot be picked on those days. The universe is
  short by that name, and the row counts the days.
- `starts_late`: bars begin more than 10 days after the spell starts. The company cannot be picked before its first
  bar.
- `ends_early`: bars stop more than 10 days before the spell ends. A position held then is **closed at the last bar
  at a terminal return**:
  - **-100%** for the three bank failures (SIVB, SBNY, FRC);
  - **0%** (the last price) for takeovers with known terms (EA, AVB, WBD, KVUE);
  - **-30%** for everything else (`DEFAULT_TERMINAL_RETURN`). This default is deliberately harsh. A taken-over
    company usually trades to its deal price, and Alpaca staff say delisted symbols stay in its database, so most
    takeovers will not be holes at all.

Known outcomes are listed in `src/kaibot/ingest/sp500/outcomes.csv`. Add a row when a hole turns out to be a takeover
with a known price.

The hole log needs the Mac's store, so it is not in this PR. Run the third command above and send
`data/universe/holes.csv` (a few kB) to the Data team. We then add outcomes for the largest holes or fill them from a
second free source.

## Sources and their limits

| Source | Used for | Limits |
|---|---|---|
| [fja05680/sp500](https://github.com/fja05680/sp500), file "S&P 500 Historical Components & Changes (Updated).csv" (fetched 12 Nov 2026, last row 18 Aug 2026) | the full list on every date it changed | 1996-2019 is Andreas Clenow's list (from *Trading Evolved*). From 2019 the maintainer updates it from Wikipedia's change table and checks it against news. Some old tickers are relabelled with later names (BKNG for Priceline in 2016, KDP for Dr Pepper Snapple, TT/IR); these stay inside one company, so the set is right, but an as-of request under a later ticker may return nothing (a hole). Two duplicates were found and fixed: CPRI listed beside KORS in 2016-2018, and CCEP beside CCE in 2016 |
| S&P Dow Jones Indices press releases (press.spglobal.com) | changes 21 Sep to 21 Dec 2026 (`supplement.csv`) | entered by hand from six releases; each checked against a second source (tickericons.com/changes to 4 Nov; for 2, 4 and 21 Dec 2026 the releases' PR Newswire copies and stockanalysis.com / stocktitan.net reports); a member's ticker change after the upstream file's last date is entered in the same file (PSKY to SKYD on 6 Oct 2026, #844: see "An index change is a release step") |
| Wikipedia "List of S&P 500 companies" | not fetched directly (blocked from our network); it is fja's source from 2019 | its table is "selected changes"; renames are not changes |
| IVV holdings (iShares Core S&P 500 ETF) from SEC EDGAR: N-Q for 31 Dec 2016, N-PORT-P for 30 Sep 2019, 31 Dec 2021, 31 Dec 2023, 30 Jun 2026 | cross-check | ishares.com is blocked from our network; the SEC filings carry names and CUSIPs, no tickers, so matching is by issuer name (`ivv_names.csv`). Quarter-end dates only |
| Renames and reused tickers (`ticker_map.csv`, 40 rows) | linking FB to META, telling Dow Chemical (DOW to 2017) apart from Dow Inc. (DOW from 2019), and so on | hand-made from the change table; renames before 2019 inside Clenow's list are not visible there |

**Cross-check against IVV (five dates).** The result is an exact match on all five dates, after the two duplicate
fixes:

| Date | List | IVV stock lines | Only in the list | Only in IVV |
|---|---|---|---|---|
| 2016-12-30 / IVV 2016-12-31 | 505 | 505 | none (CPRI before the fix) | none |
| 2019-09-30 | 505 | 505 | none | none |
| 2021-12-31 | 505 | 505 | none | none |
| 2023-12-31 | 503 | 503 | none | none |
| 2026-06-30 | 503 | 503 | none | none |

Repeat it with `.venv/bin/python scripts/fetch_sp500_history.py --crosscheck <N-PORT primary_doc.xml> ...` (files from
`https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=S000004310&type=NPORT-P`).

What the cross-check does not prove:

- Exact change dates between the check dates. A change recorded a few days early or late would not show up.
- 2016 before December: CCE/CCEP was fixed from the company history, not from a holdings file.

**Remaining risks.** Alpaca's as-of lookup for retired tickers is not verified until the Mac run, and the hole log
will show how good it is.

## Which key a company is read from (#845, audit 3 finding D-3)

A company can have two keys in the store: its universe-file ticker (a plain key) and `SYMBOL@ASOF`. The preference
order is the plain key first. That alone went wrong for three members: the universe file lists **BK, MMC and EQR**,
which trade as **BNY, MRSH and VMRK** since 2026, the store holds bars under the old names (they stop on 2026-05-20,
2026-01-13 and 2026-08-17) and under `BNY@2026-11-05`, `MRSH@2026-11-05`, `VMRK@2026-11-05` (whole histories), and
the view read the dead files: no bar of the session, never bought, nothing said.

`Membership.choose_key` now looks at the stored bars (`sp500_pit.store_last_bar`, the footer of each bar file):

- a key without bars gives way to a key with bars;
- a key whose last bar is more than 10 days (`KEY_DEAD_DAYS`) before the last day the view needs gives way to a key
  that reaches further. That day is the earliest of the newest bar any of the company's keys holds, the view's end
  and the company's last membership day;
- among the keys left, the preference order decides. Keys a night apart never swap, and a company that left the
  index keeps its plain key.

So the live view (it ends today) reads BNY, MRSH and VMRK from their dated keys, and **a view that ends while the
retired ticker was alive reads what it read before**: every research window on record ends on 2024-12-31, before the
first of the three was retired, so no research result changes. A view of `daily_report.load_store` that reaches into
2026 no longer closes a held BK, MMC or EQR at the hole policy's -30%. The 15:50 minute targets
(`ingest/minute_pit.targets`) and the hole log choose the same way. The research harness's own loader
(`scripts/momentum_core.py`) chooses the same way since #851 (below). `./scripts/check_pit_store.sh` names every current member whose chosen key has no bar of the
store's last session (company, key, last bar) and ends with `FAIL: ... K current members have no bar of <session>
under the key the view reads`: the next rename of a universe-file name shows there the evening it happens. A member
without a trade that day (a halt) fails it too, for that day; the listed last bar tells the two apart. Every run
also lists the current members the store holds more than one key of, with the key the view reads and the others
(`  - BNY: reads BNY@2026-11-05 (last bar ...), not BK (last bar 2026-05-20)`), so one run (or the runner's job
`pit-store-check-845-...`) shows the choice on the engine's store.

**The universe file still lists BK, MMC and EQR.** Its own rule is "today's list", so they should read BNY, MRSH and
VMRK, but the file is also the key list of four stores, and renaming a ticker in it is a data migration, not an
edit:

| Reader of the file | What a rename to BNY, MRSH, VMRK changes |
|---|---|
| Nightly `fetch_daily.sh` | fetches the plain keys BNY, MRSH, VMRK (whole histories since 2016: checked at the vendor, 29 Nov 2026) and stops refreshing BK, MMC, EQR |
| Live daily view | from the first evening after that fetch the three are plain-ticker columns with the sectors XLF, XLF, XLRE: tradable, and inside the 40% sector cap. Sizing does not read the list (ATR and prices per stock); the sector cap and the plain-key names do |
| Research, daily store (`pit` and `today`) | the three companies are read from the new plain keys in every window: the same bars, but their cash dividends before the rename are no longer credited (corporate actions are joined by ticker string, audit 3 finding D-9: BK's dividends are listed under BK), so re-runs differ slightly from the runs on record |
| 15:50 minutes (`data/bars_1550`), minute history (`data/bars_1m`) | both hold the three under BK, MMC, EQR: the new keys have no minutes until `fetch_minute_pit.py` and `fetch_history.sh` run again |

It is not done in #845 for the research rows. Do it together with the fix of D-9 (actions by company), with the
two minute fetches queued in the same pull request.

## The universe guard (#843, audit 3 findings T-1 and D-4)

The live view matches the store's keys to the membership; a current member without a key is simply not a column.
#812 dropped 225 of 500 members that way with every test green, and a store missing every eighth member's key still
loaded 651 of 714 companies without a word. Three things now say it:

- **In the engine**: the daily-data check `universe_incomplete` (on by default, `docs/ops/switches.md`) counts the
  current members the store holds a key of (`ingest/universe_guard`, from the key names alone) whenever a buy is
  about to leave. With more than 1% missing (the 6th of 500) it blocks **every buy** and names them: `data check
  universe_incomplete: 63 of 500 current S&P 500 members have no key in the daily store (...): A, AAPL, ...`. The
  decision is still taken and its sales, exits and stops go out. Up to 5 missing members (an index addition before
  its first fetch, a rename the store has not caught up with) are held back and named, nothing more. The counts
  are in the heartbeat (`multi_day.data_checks.universe`: companies, current, with_key, missing).
- **After every fetch**: `./scripts/fetch_daily.sh` runs `scripts/check_pit_store.py` and writes its verdict into
  `logs/fetch_daily.log`; a `FAIL` is a `/fail` ping on the engine's Healthchecks check (`scripts/healthcheck.py`).
  The line before the verdict counts the keys (`Keys: 726 of 726 (complete)`, or what is missing). The verdict lets
  a former member without bars and a missing sector ETF pass (the live path loads without them);
  `./scripts/check_pit_store.sh --complete` also fails on those, which is #844's done-when (726 of 726, exit 0).
  Every run also prints the engine guard's own numbers, from the same function (`universe_guard.store_coverage`),
  so the store check and the heartbeat cannot disagree: `Universe guard (#843): 714 companies, 500 current members,
  500 with a key, 0 missing; buys allowed`. When the guard would refuse, the check fails too: `FAIL: live path would
  block every buy — universe guard refuses: ...`, with the names (#843).
- **From the research runner** (#843): the check is on the runner's allow-list (`scripts/check_pit_store.py`,
  `--json` and `--complete` only; read-only, no keys). A job in `ops/runner/queue.yaml` runs it on the engine's store
  (the runner's `data/daily` link) with `main`'s membership and posts the report on its issue, so a production check
  needs no hand run on the Mac. M23's checks are queued that way (`pit-store-check-<ticket>-...`).
- **In CI**: the committed universe loads to the same 714 companies and 726 keys at four run dates (the store day,
  14 days later, 2 Jan 2027, 110 days later), and the planted bug (every eighth member's key removed) is refused by
  name (`tests/unit/test_universe_guard.py`).

## Who names a key: the store (#846, audit 3 findings D-5 and D-6)

Until #846 the code recomputed every `SYMBOL@ASOF` key at each load, from `sp500_pit.STORE_DAY` and from today's date.
A removal or a rename of a member changed the key the code expected while the store still held the old one, and
`KeyMismatchError` stopped every rule's decision (new sales included) until the store was fetched again by hand; a
rename could not even be fetched again under the pinned date. A row entered before its date made keys drift daily.

Now the store names its keys:

- A key is written once, by the first fetch of the company, and from then on it **is** the company's key, whatever
  happens to the company later (a rename, a removal, a new `STORE_DAY`). Nothing is fetched again under another name.
- Each download writes `data/daily/keys.csv`, the manifest: one row per key the store holds (bars or a hole), in the
  order the keys were first written. `Membership.load(store=...)` reads it; the live loader, the store check, the
  minute targets, `fetch_sp500_history.py` and `fetch_daily.py --key` all answer with the store's own key.
- A store without a manifest (filled before #846) is read from its files alone, with the same result: nothing has to
  be downloaded or written first. A key the manifest does not list yet (written by an older checkout) is read too.
- A `SYMBOL@ASOF` key denotes the company that had that ticker on that date while it was an index member. A key that
  denotes nobody (`PSKY@2026-11-05`, asked before the log knew PSKY became SKYD) is no company's key.
- `STORE_DAY` only sets the as-of date a **first** fetch asks a current member under (7 days before it, or the day
  its last ticker began, if later). It never depends on today.
- A row of the change log dated after today is not in force: it changes nothing until its date (`Membership.pending`).
  The S&P change of 21 Dec 2026 may therefore be committed when it is announced.
- The live view never stops for a key: a removed member keeps its column and is no member from its date on; a member
  the store holds no key of is held back and named (`./scripts/check_pit_store.sh` lists it).

**The owner's one-time command** (the next night's download does the same by itself):

```bash
cd ~/Projects/kaibot && .venv/bin/python scripts/fetch_daily.py --write-manifest   # or ./scripts/fetch_daily.sh --write-manifest
```

Offline, no keys, seconds. It reads only the footers of the bar files and the hole markers and writes only
`data/daily/keys.csv`, through a temporary file and a rename, so the engine reading the store at the same moment sees
the old list or the new one, never a part of one. It runs under the fetch lock: while a download runs (the night job's
or the engine's own), it writes nothing and says so, and that download writes the manifest when it ends. An engine of
an older release ignores the file (it lies beside `bars/`, not in it).

**Seen in production without a hand run** (#846): every download writes the manifest, so the research runner's key job
(`daily-key-skyd-2026-11-30`) writes it too. `./scripts/check_pit_store.sh --manifest` then fails unless keys.csv
lists every key of the store (`Manifest: keys.csv lists all N keys of the store`, exit 0). The runner's job
`pit-store-check-846-...` runs it on the engine's store after the key job and posts the result on #846.

## Files

| File | What |
|---|---|
| `src/kaibot/ingest/sp500/changes.csv` | the compact dated change log: the full list on 1 Jan 2016, then 211 dated changes to 4 Nov 2026 (11 kB) |
| `src/kaibot/ingest/sp500/ticker_map.csv`, `supplement.csv`, `outcomes.csv`, `ivv_names.csv` | see above |
| `src/kaibot/ingest/sp500_pit.py` | reader: `Membership.members_on(d)` (tickers as listed), `companies_on(d)`, `spells`, `keys`, `mask`, `former_members`, `hole_log`, `crosscheck` |
| `scripts/fetch_sp500_history.py` | builder: default build, `--holes`, `--report`, `--crosscheck`, `--update` (Data team: re-download fja's file and rebuild the log) |
| `data/universe/former_members.csv`, `spells.csv`, `holes.csv` | generated on the Mac (`data/` is not in git) |

## An index change is a release step (#847, audit 3 findings D-4, E-8, D-18)

S&P rebalances the index every quarter (third Friday of March, June, September and December, effective the Monday
after) and changes it in between for mergers and spin-offs. The membership is read by the live daily path every
evening (the members of the decision day), so a missing row is a live-trading fault: PSKY became SKYD on 6 Oct 2026,
nobody entered it, and one of 500 members had no bars and `./scripts/check_pit_store.sh` was red (#844, audit 3
finding D-2). Each change is a pull request by the Data team:

1. Add the row to `supplement.csv` from the S&P DJI release (date = the first session it is in effect). A **ticker
   change** of a member is entered the way the upstream file writes one: the new ticker added and the old one removed
   on its first session, in the row of that date (one row per date), plus a `rename` row in `ticker_map.csv`
   (`OLD,<last day under the old ticker>,NEW,rename,<what happened and the source>`). Without the `rename` row the old
   and the new ticker are two companies. Run `scripts/fetch_sp500_history.py --update` and commit `changes.csv`. The
   tests check the log is the upstream file plus the supplement.
   **Ask the vendor, and record the answer** in the same pull request: for each new or renamed member, read Alpaca's
   daily bars for the ticker as of the date `Membership.request(company)` names (read-only market data) and add the
   row to `tests/fixtures/pit_members/alpaca_asof_2026-11-05.csv`. `tests/unit/test_pit_members_resolve.py` fails for
   a current member whose last ticker has no recorded bar within 10 days of its as-of date: that is the test PSKY
   would have failed on 6 Oct. Never fill the row from the membership itself.
2. Merge it **on or after its effective date**, before that evening's load: a row dated in the future still makes
   the keys of the members it removes drift every day until the date (D-6) until #846 is in. With #846 a row may be
   merged when it is announced: it changes nothing before its date.
3. **Once a release holds the merge** (the auto-release job promotes it, [auto_release.md](auto_release.md); by hand,
   outside 09:30-16:00 New York: `./scripts/release.sh --latest` and `./scripts/service.sh restart`; never `git pull`
   in this folder), the night after, `./scripts/fetch_daily.sh` fetches the new members by itself (the list comes
   from the membership); `./scripts/check_pit_store.sh` the next morning must end in `OK`. One key can also be
   fetched by the research runner (`scripts/fetch_daily.py --key SYMBOL@ASOF`, a job in `ops/runner/queue.yaml`), as
   `daily-key-skyd-2026-11-29` does for `SKYD@2026-11-05`.

   **And its sector** (#849): an added member the universe file does not list needs its row in
   `src/kaibot/ingest/sp500/sectors.csv` (company, the ETF of its GICS sector, the GICS sector's name). On the
   full-index view a member without a sector is held back (`multi_day_not_tradable`, "no sector"), and
   `tests/unit/test_wide_universe_849.py` fails until the row is there. A Custom profile's stock list may hold the new
   member once `kaibot.profile_stock` has it (0119): a new migration that adds the row; until then the save refuses it.

A rename also changes what other readers ask for: the Alpha Vantage earnings universe
(`scripts/fetch_av_earnings.py`) is the current members' last tickers, so it asks for SKYD, no longer PSKY. The IVV
cross-check matches issuer names (`ivv_names.csv`): a cross-check on a date after a rename needs the fund's name for
the new ticker added there first.

**The log expires.** From **45 days** of age the engine writes `calendar_expiring` for the change log at every
session start, with the day the block begins. From **95 days** `universe_stale` (on by default, `docs/ops/switches.md`)
blocks every buy, never a sale. Before #847 the only limit was 120 days, with no warning: the 21 Dec 2026 change could
have gone unseen until 5 March 2027.

Why 45 and 95 (Product, 29 Nov 2026), not the audit's 45-day block: the log has had quiet stretches longer than 45 days
in most years since 2020, up to 91 days (23 Dec 2024 to 24 Mar 2025), because a quarter often brings no index change.
A 45-day block would have stopped buys in those quarters unless someone wrote a "checked, no change" row each time,
and nothing obliges anyone to. 95 days lies past every gap on record; the warning at 45 days still reaches the owner
well before. A check that finds no change may still be recorded as a supplement row with no ticker added or removed
(`2027-01-15,,,checked: no S&P 500 change since 2026-12-21`): it changes no membership and resets the age.

With the committed log (newest row 21 Dec 2026: the December rebalance, entered on 7 Dec with the 2 Dec and 4 Dec
changes, after #900, #901 and #906; a row dated in the future waits for its date) the warning starts on 4 Feb 2027
and buys would be blocked from 26 Mar 2027. (With the newest row of 4 Nov 2026 they were 19 Dec 2026 and 7 Feb 2027.)

`./scripts/check_pit_store.sh` prints the same days on every run (#847), from the same function as the engine
(`entry_checks.change_log_expiry`): `S&P 500 change log (#847): newest change 2026-11-04, 30 days old; the engine
warns from 2026-12-19, buys are blocked from 2027-02-07: ok` (`WARNING: expiring` from the 45th day). From the 95th
day the check FAILs (`live path would block every buy — the S&P 500 change log is N days old`), so the night fetch
pings `/fail` as well. The research runner's job `pit-store-check-847-...` posts the line on #847; the pull request
that enters an index change queues the next one after the night fetch.

To refresh after new index changes from fja's next update instead: run `--update` and commit `changes.csv`.

## Keys of renamed and delisted names, the hole log in the nightly check (#851, audit 3 D-8)

A plain key is asked as of today. For a company that was renamed or left the index it can hold only the newest
ticker's bars (WBD from 2022-04, without Discovery's DISCA years) or another company's (plain CTRA begins with Contura
Energy, 2018-11 to 2021-02, then Coterra). `Membership.choose_key` now also reads each key's first stored bar
(`store_last_bar(store).first`): when the preferred key begins more than 10 days after the company's first
membership day (from 2016) and another live key of the company begins earlier, the key whose bars begin first is
read. So WBD reads `WBD@2026-09-28` and CTRA `CTRA@2026-04-29`. A first bar never moves, so keys never swap from one
night to the next. HWM, BBWI, APTV and BKR have no early bars under any key: they stay `starts_late` in the log.

`./scripts/fetch_daily.sh --check` (the nightly check) now writes the hole log `data/universe/holes.csv` itself and
prints one line of counts plus every late-starting spell; it never changes the exit code.
`scripts/momentum_core.py --universe pit` chooses its keys the same way as the daily view (`key_map` with
`store_last_bar` and the run's `--end`; the membership attached to the store), so the harness and the engine read
the same key for every company (`tests/unit/test_momentum_core_keys_851.py`). **Research results differ slightly from
the runs on record**, which read the first preferred key: inside 2016-2024 the companies whose preferred key starts
late now read their whole history (WBD with Discovery's DISCA years from 2016 instead of only from 2022-04; CTRA
with its own years from 2016 instead of Contura Energy's 2018-11 to 2021-02 bars, which were another company's), so
their signals, the dollar-volume filter and some rankings and trades change. No rule, parameter or window changes.

## The full index on the live path (#849, audit 3 10C.7, findings E-1, D-1, D-10)

`config/profiles.yaml` `multi_day.live_universe` names the live multi-day path's universe. It is part of the release
and read once, at the engine's start: the engine changes universe only with a release (and a restart outside
09:30-16:00 New York), never in the middle of a session.

- `tickers` (the default until a release switches it): the members the store holds under their plain ticker, as
  since #824 (audit 3 E-1). `./scripts/check_pit_store.sh` says `OK: live path would trade N stocks; M members not
  tradable yet: store key not mapped`.
- `full_index`: every member. At the view's boundary (`engine/live_daily.widen`) a stock column named by a store key
  (`APP@2026-11-05`) is renamed to the ticker that denoted the company on the view's last session
  (`Membership.ticker_on`: SKYD from 6 Oct 2026 also under a key PSKY@... the store wrote before; BNY under
  `BNY@2026-11-05`, never the dead plain file `BK`). A key of a company that is neither a member nor still trading
  (WBD after its merger, SIVB) keeps its key and is never tradable. The view keeps a ticker-to-key map for the reads
  that go to the store by key (the daily-data checks of #473). Every current member gets a sector: the universe
  file's (through the company's universe ticker: BNY reads BK's XLF), else `ingest/sp500/sectors.csv`; a member
  without one is held back. Orders, quote reads and corporate-action reads name tickers only; the broker guard of
  #824 stays.
- The full index needs the store's fetch-complete marker (`data/daily/fetch_complete.json`, #848): without it the
  evening's view is not ready (no decision; the path waits, `multi_day_waiting`). The narrow view does not ask.

Before a release switches to `full_index`: `./scripts/check_pit_store.sh --universe full_index` on the Mac must end in
`OK: live path would trade N stocks` with N about 500 and print `Live universe: the full index (#849): K store keys
traded under their tickers`, and the nightly soak must have run the full-index seeds (`tests/dst/soak.py`, one seed
in forty; `tests/dst/test_dst_wide_universe.py`, invariant 16). Back to the narrow view: set `live_universe:
tickers` in a release; names the wide view bought that the narrow view cannot name are then sold
(`not_in_daily_view`) at the next decision.
