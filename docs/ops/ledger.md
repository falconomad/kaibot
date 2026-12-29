# Ledger and local journal (story S77, issue #117)

Decision 15 section 3 (`Ledger`), audit B1 items 4, 5, 13, 14 and D5, D8, H2. Code: `src/kaibot/engine/journal.py`,
`src/kaibot/engine/ledger.py`, `src/kaibot/engine/core.py`. Migration: `migrations/0018_m7_ledger.sql`.

## What changed

| Before | Now |
|---|---|
| Positions in a dict keyed by symbol: two rules could not hold one stock | `Engine.pos` is keyed by (strategy, symbol); drift compares the broker's shares with the sum over the rules; closing one rule's position sells only its shares |
| Equity = start + realised today + unrealised since the fill | the same intraday, but unrealised P&L of a position held over a close counts from that close's mark, and dividends count |
| Start equity = pot + sum of realised daily results | yesterday's mark-to-market close from the ledger (identical to the old number when no position is held over the close, so intraday sizing does not move) |
| No equity series; daily result is realised P&L only | `ledger_day` per session: start and close equity, cash, invested, dividends, exposure, reconciliation; `ledger_position` per rule and symbol |
| Every write to Supabase on the order path (4 tries x 20 s) and the order row written after the broker call | a local append-only journal written first; Supabase replicated in the background |
| A restart after the close never finalised the day | the next closed tick finalises the last session if nobody did |
| No dividends or splits | booked to every rule that holds the symbol |

**Live trading behaviour:** accounting changes (start equity, the day's equity the daily stop reads when a
position is held over a close, dividends). Intraday decisions are unchanged: the engine golden
(`tests/test_spine_golden.py`) is identical except one count (the new `ledger_day` rows). No rule holds overnight
yet; a position is only held over a close when the engine was off at 15:55.

## The journal

- File: `$KAIBOT_DATA_DIR/journal.sqlite` (default `data/live/journal.sqlite`), SQLite in WAL mode with
  `synchronous=FULL`. One table `entry(seq, ts, kind, body)`; triggers refuse every update and delete.
- **Durability** (M9 1.18, #443). Every time the file is opened the settings are read back: `journal_mode` must be
  `wal` and `synchronous` must be FULL; on macOS `fullfsync` and `checkpoint_fullfsync` are switched on and must
  read 1 (without them macOS's fsync stops at the drive's cache). SQLite does not raise when a setting is not
  taken (a network or FAT volume answers `delete` to write-ahead mode), so a file without them is refused: the
  engine exits with **code 4** before it takes the lease or reads the broker, and the log line names the setting.
  Fix: keep `$KAIBOT_DATA_DIR` on a local disk (APFS on the Mac, ext4 or xfs on a server, a Docker volume and not
  a network share). Under the service (`scripts/service_run.sh`) launchd starts the engine again every minute and
  it is refused each time until the cause is fixed: the service log and the alarm say "refused its journal (exit
  code 4)", nothing is sent to the broker meanwhile. The watchdog and the dead-man keep working, but nothing sells
  the held shares, and today's rule has no stop at the broker. In Docker on a Mac the engine is a Linux process on a bind mount of `data/live`: write-ahead mode is
  asserted there too, but `fullfsync` is a macOS setting and does not apply (the Python mode gets it).
- **Size and speed** (M10 1.24, #449; measured with `scripts/bench_journal.py` on a synthetic year: 252 sessions,
  15 positions, 110,828 entries, 412 MB). Before: a start took 7.3 s and held 1.56 GB, nearly all of it the 98,280
  minute rows; the journal reads of one tick in the send window took about 50 ms. Now:
  - **Minute rows are not kept in memory** by the paper engine (`journal.live_store`, table `ledger`). Nothing in
    the engine reads them back; the journal keeps every one and the replicator sends them to Supabase from there.
    A `select` of that table still answers (it folds the journal when asked: slow, for a tool, never the tick).
  - **Snapshots.** A `snapshot` entry holds the store's tables as they were after entry `upto`; a start takes the
    newest one and folds only the entries after it (0.6 s instead of 7.3 s, 68 MB). The engine writes one with
    the market closed when none exists, at the first closed tick of a new month (UTC) and for a new run
    (`journal_upkeep` in `engine/__main__.py`). Before it is written the whole journal is folded again from its
    first entry and must give exactly the state in memory; if not, nothing is written, the engine logs an ERROR
    and a `journal_snapshot_mismatch` event and goes on, and the next start folds everything as before. That
    check takes as long as an old start (about 9 s for the year above; the loop waits for it, which is why it
    runs with the market closed; the watchdog allows 90 s). A snapshot carries a digest of its state and is
    checksummed like every entry; one that fails its digest, has another version or was taken by a store with
    other settings is not used (`journal_snapshot_unused`). Snapshots are never sent to Supabase. A journal
    written with snapshots holds, entry for entry, the same text as one written without, the snapshots apart
    (their numbers shift the later entries' numbers by one each).
  - **Reads from memory.** `entries(kinds=...)` of a small kind (everything except `row`, `import`, `snapshot`)
    is answered from memory from its second read on, and `Journal.find(kind, field=value, ...)` by an index kept
    per kind and field set; both are extended on every append. Each read still gets its own copy. Another
    process that writes to the file (the owner's `reconcile --accept`, anything that changes an entry through
    SQLite) moves SQLite's `data_version`: the cache is then dropped and the next read goes to the file and
    checks every checksum, so such a change is noticed by the next read as before (#496). What a cached read no
    longer does is read the file's bytes again; for damage underneath an open file the upkeep checks every
    entry's checksum once a day with the market closed (0.4 s for the year above), every start does, and the
    replicator's reads do for the rows it sends.
- Entries: `row` (an insert, update or upsert of an engine table), the ledger's `run`, `position`, `fill`,
  `dividend`, `split`, `mark`, the broker trail `intent` (written before every order call: entry, cancel,
  replace, sell, MOC, close) and `ack` (its answer), and `import` / `bootstrap` (rows copied from Supabase once).
- **Checksums** (#496). Every entry carries a checksum (column `sum`: SHA-256 over the checksum of the entry
  before it, its number, time, kind and text). It is checked when the file is opened and on every read, by the
  engine and by the watchdog's read-only reader. An entry that fails, or one that has none where it must, is never
  folded: the error names the entry (`journal entry 4711 fails its checksum`).
  - At start: the engine logs the line and exits with **code 4** before it takes the lease or reads the broker.
  - While running: the engine writes an `engine_error` event with the line, stops (the watchdog
    takes over as for any stop: it sells no multi-day share, and today's rule has no stop at the broker) and exits with code 4; every later start refuses the file the same way.
    The watchdog, on a journal it cannot trust, reads the ledger rows in Supabase instead.
  - What to do: the file is damaged (disk, or a bad copy). Move it aside and restore last night's backup, or start
    a fresh journal from Supabase ("Taking over" below). Do not edit the file.
  - **Older journals stay readable.** A file written before checksums gets the column when it is first opened
    and keeps its entries as they are; `meta.checksum_from` records the first entry number that must carry a
    checksum (the cut-over). Entries below it are accepted without one and are not protected; a new file's
    cut-over is 1. Only a file whose `entry` table is exactly the older one (no `sum` column, no recorded
    cut-over) is taken for an older journal (#770): a damaged byte in the file's schema that renames `sum` (or
    the table) is refused at open, `the journal file is damaged: its entry table is not the journal's`, exit
    code 4, and nothing is written to the file. What to do: as for a failed checksum.
  - **After a roll-back to a release from before checksums**, that release appends entries without a checksum.
    The next start of a newer release refuses them (`journal entry N has no checksum`). If the roll-back explains
    them, accept them once, with the engine stopped: `python -m kaibot.engine.journal --reseal` prints the range
    it accepted and moves the cut-over past it. It never accepts an entry whose checksum is wrong.
  - **The file's structure** (#543). The reads by kind (the ledger's fold at start, the order manager, the daily
    path) are answered from the index `entry_kind_seq`, not from the rows the checksums protect: one damaged byte
    in the index hid an entry while every checksum passed. So every open of the journal also runs `pragma
    integrity_check` (every page, and every index against its table; `quick_check` does not compare them), about
    0.3 s on 600,000 entries. A finding is refused like a failed checksum: `the journal file is damaged (row 3
    missing from index entry_kind_seq ...)`, exit code 4 at start. Anything built from the reads by kind after
    the open (the read cache of #534 included) is built on a checked file. The watchdog's read-only reader does
    not use the index at all (`not indexed`).
  - What to do when only an index is named: with the engine stopped, `python -m kaibot.engine.journal --reindex`
    (or with `--path <file>`) rebuilds the indexes from the entries and checks the whole journal again; it prints
    `{"reindexed": true, ...}` and the engine starts. It never accepts an entry whose checksum fails or a damaged
    table (exit code 2, the error printed): then restore the backup as above. Never while an engine runs.
  - Not covered: the last entries cut off the end of the file (the start check below catches that against
    Supabase: "restored backup"), and a change to an entry from before the cut-over.
- State is a fold: `JournalStore` rebuilds the engine's tables from the `row` and `import` entries when it opens;
  the engine folds the ledger from the ledger entries. Kill the engine at any point and the next start is where
  the last durable entry left it.
- The first start of a new journal copies the active run from Supabase (run, segments, trades, daily results,
  halts, the random baseline, the last 200 live signals with their gate runs and orders, and, E26-2 (#1534), the
  run's `ledger_day` rows, its `ledger_position` rows from the last closed session on and its fills, with the old
  engine's last book line). Supabase answers at most 1,000 rows a request, so each of these reads goes page by page
  in a fixed order to the end (`store.read_all`, R2-ENGINE-1). If Supabase cannot be read then, or a read cannot be
  shown to be complete, the engine exits with **code 4** and trades nothing: it would not know its own open
  positions. Start it again. The same when Supabase has the last close (`ledger_day`) but not a row for each of its
  holdings (`ledger_position`): `the close of <session> has <n> holdings and Supabase has <m> of their rows`. The old
  engine had not sent them all. Let its replica drain (step 1 of "Taking over"). If the old journal file is lost, the
  rows are too: do not force the start. The stocks stay in the Alpaca paper account until you sell them there.
- **The last session of a run that ended** (R3-ENGINE-1). A run that is replaced during a session, or stopped with a
  restart or a new run before that day's close, gets that day's close after the bell all the same: `daily_result`,
  the journal's `mark`, `ledger_position`, `ledger_day`, one `session_finalized_late` event (`only: ended_run`), then
  its official close. It is written from the run's own fills, and `reconciled` says `not compared` (the account may
  hold the new run's stocks). Runs that ended this way before are closed once, at the first closed tick.
- **The multi-day book at a takeover** (E26-2, `engine/takeover.py`). The book lives in the journal; a new journal
  rebuilds it at its start from what Supabase holds, as of the run's **last closed session**: the closes
  (`ledger_day`), the cash, every sleeve at its shares, average cost and close mark (`ledger_position` of that
  session), the book's peak (the old engine's heartbeat `multi_day.book_line`, else the highest close) and the book
  end (a `book_drawdown` halt). The journal records it as `takeover_import` (with `matches_broker` and the
  `differences`). From the first tick the rule exits, the book's drawdown stop and "Flatten and stop" act on those
  sleeves. The imported shares are compared with the broker's: any difference keeps **buys blocked** (the start-up
  reconciliation, `reconcile_difference`) until it is resolved or accepted; nothing that sells waits for it.
  **Part sales, past sales, spin-offs** (R2-ENGINE-2). Every close also writes one `multi_day_close_state` event:
  for each holding which part was already sold (a stop, take profit), whether it came from a spin-off, the prices a
  stock merger carries, and every finished sale of the run. The import takes them over, so a half stop does not sell
  a second half, "wait before buying back" and the pause after losing sales count the earlier sales, and a
  spin-off's shares are still sold at the next closing auction. A part sold after the last close is read from the
  booked fills. When the last close has **no** such record (an older release made it), the preview and the log say
  so (`state_source: fills`), and part sales and past sales are rebuilt from the run's `multi_day_fill` events. Then
  these do not come over: the spin-off mark (sell those shares yourself), a merger's carried prices, and past sales
  the fills alone do not show (after a split, a ticker change or a "Flatten and stop"). A holding whose shares the
  fills do not explain, of a rule that has sold in part in this run, is listed in `not_known`: its part sales count
  as already done, so no second part is sold. Its stop is measured from the last close, and sells the rest.
  Not imported: fills after the last close (a takeover during a session the old engine traded in shows them as a
  difference), the order manager's records (the decision is taken again from the daily bars; the venue's orders on
  held stocks are the engine's own), accepted reconcile differences (accept again), an unconfirmed book breach
  (two new checks), a dividend accrued and not yet paid.
- **Identity.** Each journal file gets a uuid and an epoch (1 .. 2^21-1, from the uuid) when it is created, stored
  in its `meta` table. Its ids (run, signal, order, trade) and its `jseq` values are `epoch * 2^32 + n`: far above
  the database sequences, never shared by two journals (a standby, a new machine, a recreated volume), and below
  2^53 so the dashboard reads them exactly. The heartbeat carries `journal: {id, seq}`.
- **Every start checks the journal is the newest one Supabase has seen** (after the lease and the bootstrap,
  before anything else). It refuses, exit **code 4** with the reason, when:
  - *stale standby*: the engine's last heartbeat, or (with 0018) the newest row of a `jseq` table, comes from
    another journal this one never saw (it ran the engine after this file last did);
  - *restored backup*: the heartbeat, or (with 0018) rows of this journal's own range, are beyond the end of the
    file (an older copy, e.g. from the #121 backup).

  Starting anyway would trade on old positions and reuse keys that Supabase then rejects.

### Taking over (standby, new machine, restore)

1. Stop the old engine (or make sure it is dead) and let its replica drain: on the old machine
   `.venv/bin/python -m kaibot.engine.journal --status` shows `pending 0`. If the old machine is gone, its
   unsent rows are lost to Supabase (its file still holds them).
2. Before the start, on the new machine: `.venv/bin/python -m kaibot.engine.takeover` (read-only; also the
   `takeover` line of `python -m kaibot.engine --check`). It prints what a fresh journal would import: the last
   closed `session`, the `sleeves` (rule|symbol: shares), `cash`, `peak` and `peak_source`, `book_ended`, and
   `matches_broker` with the `differences` (exit code 0 when they match, 1 when not). Check:
   - `session` is the last session the old engine closed (the Mac died later: today's fills are not in it);
   - `matches_broker: true`. Best taken over with the market closed, after the old engine booked its last close.
     With differences, find their cause first (a fill after the last close, a fail-safe stop that filled): after
     the start buys stay blocked until the book matches or you accept the difference (`accept_reconcile`), while
     exits, the book's stop and "Flatten and stop" sell what the imported book holds;
   - `state_source: close`, `not_known` and `notes` empty: what was sold in part and the past sales came over whole.
     Otherwise `notes` says what did not; check those holdings after the start;
   - `peak_source: heartbeat` (the old engine's own peak). `closes` means the heartbeat had no book line: the
     peak is the highest close, which may be below the true one, or above it after a wrong official close or a
     reverse split listed late; `book_ended: true` if the book had ended.
3. On the new machine, start with **no** `journal.sqlite` (move an old one aside, never delete it): the new
   journal copies the active run from Supabase, records the journal it takes over from, imports the book and
   starts. In its log: `takeover: run <id> imported as of <session> (<n> sleeves); broker matches`; in the journal
   a `takeover_import` entry. Then `--status` / the Engine page: the book line shows the imported peak, and the
   reconciliation shows no difference (buys allowed again) or the differences named above.
4. Never bring the old file back into service: it refuses (stale standby). To return to the old machine, move its
   file aside too and let it start a fresh journal.
5. `--adopt-journal` (`python -m kaibot.engine --adopt-journal`, once) is only for when *this file* is the true
   state and Supabase is the one that is wrong (e.g. rows written by a test against the production project, or a
   restore you have checked against the broker). The journal then records what it saw as known, skips its
   numbering past every key of its own found in Supabase, writes a `journal_adopted` event, and starts. Run
   `--check` and compare the broker's positions first.
- Tables read from Supabase (other writers own them): `command`, `config`, the trial registry, news, heartbeat,
  the lease. Reads use one try with a 5 s timeout and a 30 s breaker; with Supabase down, commands wait there and
  a session open refuses entries (the config cannot be read), while stops, management and the flatten carry on.
  Commands applied while Supabase is unreachable are remembered locally and never applied twice.

## Replication

- A background thread (`Replicator`) sends `row` entries in journal order from a cursor every 2 s, and once more
  at a clean stop. A failure pauses it until the next pass; the heartbeat shows `replication: {cursor, last_seq,
  pending, error}`.
- Idempotent: the four referenced tables carry the engine's id; `segment`, `gate_run`, `fill`, `halt`, `event`
  and `gate_report` carry `jseq` (unique); `ledger`, `daily_result`, `gate_random`, `room_session`, `ledger_day`,
  `ledger_position` and `order.client_order_id` are natural keys.
- **A "duplicate key" answer** (a retry after a lost answer) reads the stored row by the key Postgres names and
  compares it with the row sent (numbers to the cent, times as instants, JSON by value). The same row: done (for
  `order` before 0018, its database id is mapped, so later fills point at it). A different row, or none found:
  a **conflict**: recorded in the journal (`replica_conflict`), counted in the heartbeat's
  `replication.conflicts`, turned by the engine into a `replica_conflict` event and halt row (shown on the
  dashboard), and replication goes on with the next entry. It never stops for good on one row. Trading is not
  affected: the engine's state is the journal. Before and after 0018 alike.
- **A poison row** (M9 1.12, #437). A row Supabase refuses for what it is (HTTP 4xx: a check constraint, a type,
  a foreign key, a column or table the database does not have yet) used to stop replication for good. Now, after
  5 refusals of the same entry spread over at least 2 minutes, the entry is **poison**: recorded in the journal
  (`replica_poison`, with the row), counted in the heartbeat's `replication.poisons`, turned by the engine into a
  `replica_poison` event, a halt row and an ERROR log line (`replica poison: ...`), and skipped; the rows behind
  it go out. Later rows of the same table refused with the same error code follow at once, each journalled, with
  one alarm for the cause, repeated every hour while rows are still being skipped. Never poison: no answer, a 5xx
  answer, 401 / 403 (the key), 408, 429, and any 4xx that is not about the row itself (no database error code
  in the answer, a database in read-only mode, a lock): those refuse every row, so replication waits on them as
  before and the backlog alarm below says so. Trading is not affected. **Supabase then lacks those rows**, and
  what reads Supabase is wrong by them until they are sent: the dashboard, and the dead-man's book if the row was
  a `ledger_position` (a holding it does not find there is kept only through its own resting stop). Fix the cause (usually a migration not applied),
  stop the engine and run `--rebuild` below: the journal still holds every row.
- **Backlog alarm** (M9 1.12). When rows have been waiting for 10 minutes and were not fewer at any look (the
  engine looks every loop, about 10 s), the engine writes a `replica_backlog` event and an ERROR log line
  (`replica backlog: ...`), once per stall; the heartbeat shows `replication.backlog_alarm: true` until the
  backlog shrinks. The event itself reaches Supabase only when replication works again, so the heartbeat (sent
  straight to Supabase) and the log line are what say it while it lasts.
- Status: `.venv/bin/python -m kaibot.engine.journal --status`.
- **Rebuild Supabase from the journal** (after a restore, or into a fresh project with the migrations applied):
  stop the engine, then `.venv/bin/python -m kaibot.engine.journal --rebuild`. Sends every row again; rows already
  there are skipped.

## Restart and finalisation

- A restart mid-session restores the session as before (S40) and the ledger from the journal.
- A restart with the market closed finalises the last session this run traded if it has no `daily_result` and no
  ledger close: order sync, the daily result, the ledger's close, the day-end jobs, and the event
  `session_finalized_late`. Done once.
- At every close the ledger compares itself with the broker: shares per symbol (all rules), and cash as the change
  since the run began (the paper account holds more than the pot). Tolerance: $1 or 0.05% of the pot, whichever is
  more. A difference is the event `ledger_mismatch` and is kept in `ledger_day.reconciled`; the in-session drift
  check still stops entries on a share difference the owner did not accept.

## The official close (third audit, W-1 and W-5)

Code: `src/kaibot/engine/official_close.py`, `Bookkeeping._official_closes` (engine/bookkeeping.py), the ledger's
`official_close` entry (engine/ledger.py). Tests: `tests/test_w1_official_close.py`,
`tests/unit/test_official_close.py`.

**What was wrong.** The engine booked, as a session's close, the last minute bar it held when the market closed: the
IEX bar of 15:58 (12:58 on a 13:00 close), and for a holding outside the minute universe the broker's price. The
day's `daily_result.spy_ret` and the marks of `ledger_day` and `ledger_position` were built on it. The next session
starts from the official close, so the last minutes and the closing auction of every session were dropped: after
nine sessions "SPY, same start" on the dashboard stood at $89,563 (-5.72%) against $91,719 (-3.45%) from official
closes, and every holding's profit differed from the broker's.

**What a close is now.** The session's daily bar: Alpaca `GET /v2/stocks/bars`, `timeframe=1Day`, `feed=sip`,
`adjustment=raw`, the source the daily store keeps (docs/ops/daily_bars.md). Its close is the closing print of the
regular session, also on a 13:00 close. Never a minute bar, never an after-hours print.

**The SPY return of a session** is its close over the close before it, and on the fund's ex-date the dividend counts
with the close: `(close + dividend) / previous close - 1`, the daily store's total return of a session. The pot
counts the dividends it receives, so its benchmark does too (SPY's quarterly dividend is about 0.25 points on its
ex-date). The dividends come from Alpaca's corporate actions (`GET /v1/corporate-actions`, `cash_dividend`), asked
for up to 120 days past the session: Alpaca files a dividend under its pay date and filters on that date, so a
request for the ex-date alone finds nothing. The entry keeps close, previous close and dividend, so the price
return can always be read back.

| When (New York) | What the engine does | Rows |
|---|---|---|
| the close (16:00, or 13:00) | closes the session at once on the marks it has (`mark` entry, as before) | **provisional**: `spy_ret` and the marks come from the last minute bar. The heartbeat lists the session under `closes_provisional` |
| 30 minutes after the close | reads the daily bars of the market fund and of every holding (one request) and the fund's dividends (one request); journals one `official_close` entry | `daily_result.spy_ret` = close / previous close - 1; `ledger_position.mark` and `priced`; `ledger_day.invested`, `close_equity`, `close_equity_venue`, `gross`, `overnight`; the next session's `start_equity`. One `official_close` event with the old and the new figures |
| 20:15 (the daily store's time for a complete bar) | reads the same bars once more | nothing if they agree (the entry says `confirmed`); else a second entry and event that correct the first |

- **Journalled, never a silent overwrite.** The entry keeps what it replaces: `was` (each mark), `spy.was` (the
  day's return as booked), `moved` (dollars the close's equity moves by), `source`, `ts`. The rows are changed by
  updates of those figures only: shares, cost, stops and every other column stay as they are. The ledger's fold
  applies the entry to that session's close (and to the sleeves when it is the last close), so a restart is where
  it was. Cash and shares never change.
- **Sizing.** The next send sizes on the last close's equity (`EngineAccount.equity`), which is now at official
  closes: the prices the daily store and the research runner use. The difference is the size of the correction
  (about 0.02% of the pot on the nine sessions of November 2026).
- **Why 30 minutes.** The free plan serves SIP data that is 15 minutes old, and a daily bar read while its session
  runs is a bar in the making (its "close" is the last trade so far). The request ends 16 minutes before now, so
  30 minutes puts its end 14 minutes after the close, behind a closing auction that prints late.
- **When the read fails or the bar is not in.** The close stays provisional, the read is tried again every five
  minutes with the market closed, and a failure is one `engine_error` event (step `official_close`) per distinct
  error. That holds for the dividends too: a session is not booked on the price alone. Nothing is read while this machine's clock and the broker's disagree (M9 1.10). A holding without a daily
  bar (it did not trade) keeps its mark and the entry names it (`unpriced`).
- **Only with the market closed.** A session whose bar could not be read before the next open (the Mac asleep all
  evening and morning) is booked after that next session's close: the day's stop and the open positions' P&L of a
  running session are never re-based under it.
- **The history.** Every session of the active run without an `official_close` entry is provisional, so the first
  tick with the market closed after the fix is deployed repairs all of them in one pass (16 to 27 Nov 2026 for the
  run of the audit), oldest first. Nothing is applied to Supabase by hand, and no migration is needed: the rows
  are the journal's, and the replicator sends the updates. A hand-made update of Supabase would be undone by the
  journal's next write of the row.
- **Rolling back.** A release from before this change does not know the `official_close` entry and folds the
  journal without it: its books stand on the provisional marks again (start equity, the sleeves' marks, the equity
  the next send sizes on), while the rows keep the official figures. The difference is the size of the corrections.
  Rolling forward again puts the books back: the entries are still in the journal.
- **Preview.** `python scripts/preview_official_closes.py --env <the engine's .env>` reads the journal read-only
  and prints what that pass would book: per session the SPY return booked and the official one, each holding's
  mark and its official close, the pot and "SPY, same start" before and after. `--closes <file>` reads the closes
  from a CSV (`symbol,session,close`) instead of Alpaca. It uses the engine's own code for the sessions and the
  entries, and writes nothing.
- **Not here.** Supabase keeps `spy_ret` to six decimals (`numeric(10,6)`), so the dashboard's compounding can
  differ from the engine's by a few cents (3 cents on the nine sessions above). The provisional return of a
  session's first half hour is the price's alone (no dividend). An engine without the source (replays,
  SimBroker research, tests: `official_closes=None`) books what it always did.
- **The multi-day book's peak** never comes down. Within a session it moves on two readings at least a minute apart
  (the lower one), after the close only at the official closes. One official close alone does not carry it far
  (R22-ENGINE-1): a holding's close up to 10% above the prices known without it (the last one the session saw, the
  close before) counts in full; one further above counts at the higher of those prices until the second reading of
  the next session. It is a step: a close 9.9% above counts whole, one 10.1% above not at all. So a true jump of
  more than 10% that only the closing auction showed and that is gone the next morning never enters the peak. The
  book's equity and every loss count at once. Not covered: a reverse split that is not listed yet while the broker
  shows the old share count. Bars and broker then agree on the new price, two readings confirm it, and the peak is
  too high from then on: with a large holding the book is sold and the run ends once the split is booked (a true
  doubling looks the same, and a limit must not wait for it).

- **A split booked a night or more late** leaves closes that counted the old shares at the new price. They stay as they
  were booked: the close, the next session's start equity, the statement and the pages. Only what compares with
  them is put right, from the ledger, so a restart finds the same: the book's stop and the daily stop that morning
  (R22-ENGINE-1), and Custom's week and month limits (R23-ENGINE-1, `Book.true_closes`; only once the split is
  booked, and not for a book taken over from Supabase's rows after it).

## Drill: Supabase unreachable for 10 minutes

`tests/test_ledger_engine.py::test_drill_supabase_unreachable_for_10_minutes_keeps_stops_and_the_flatten`: Supabase
refuses every call from 15:48 to 15:58 while a position is open. Every minute's tick runs (no loop error), the stop
is managed every minute, the 15:55 flatten goes out and fills, rows queue in the journal, and after the outage the
trade, its fills, the daily result, the ledger close and the applied command all arrive.

Not covered here (QA-Ops / #118): the watchdog and the database dead-man read the heartbeat in Supabase, so a long
enough outage still lets them act on their own rules.

## Dividends and splits

- Research: `python -m kaibot.engine.research --strategy <rule> --corporate-actions data/daily` books the daily
  store's splits and cash dividends on their ex-date (`kaibot.replay.corporate_actions`).
- Live: at the open, when the run holds a position, the engine reads Alpaca's non-trade activities (`DIV*` with
  `net_amount`; `SPLIT` splits; `DIV` with the sub-type `SDIV`, a stock dividend, booked as shares at the announced
  ratio like a split and never as cash, R18-ENGINE-2). Alpaca does not document the fields of a split row, so the ratio is the broker's
  share count over the ledger's; without both the split is not booked and the drift check stops entries.
  The codes asked for must be in the API reference's `ActivityType` enum (a test pins them): one unknown code makes
  Alpaca refuse the whole request (#392: `SSP`, the older guide's name for a split, gave 422 "invalid activity type"
  from 18 Nov 2026 until the fix). If Alpaca refuses the combined request, dividends and splits are asked one group
  at a time; a refused group is a `corporate_actions_error` event naming it (`refused`), and the other group is
  still booked. A failed read does not by itself block entries: a missed split shows as a share-count difference
  and the drift check stops entries; a missed payment leaves its accrual open until a later read matches it.
  A live dividend is booked when Alpaca pays it (the activity date), not on the ex-date: the mark-to-market close
  shows the ex-date drop first and the cash later. That is exact for intraday rules (nothing is held over an
  ex-date, so nothing is ever paid). It is **not** right for a rule held across sessions: equity is understated
  between ex-date and pay date, and a dividend paid after the sale finds no holder and is dropped (ledger cash
  drifts from broker cash). So the engine refuses a multi-day live rule on live dividends
  (`MultiDayDividendsError`, test `test_multi_day_holding_on_pay_date_dividends_is_refused_until_118`): #118 must
  replace this guard with ex-date accrual (Alpaca corporate actions: ex-date, rate, pay date; accrue a receivable
  at the ex-date for the holders at the previous close, settle it against the `DIV` activity on the pay date).
- A split rescales the engine's position (shares, fill, stop, target) and says `split_booked`; re-creating the
  protective orders around the split is the order manager's job (S78).
- **A stock dividend that is not booked (R17-QA-1): what to do.** Its shares arrive up to four weeks after the ex-date
  and are booked that day, for the shares held over the ex-date. When a rule **added shares of the stock between the
  ex-date and that day**, the engine does not book it: the event `corporate_action_not_adopted` says "shares of X were
  bought on or after the ex-date", the broker holds the new shares and the books do not, and the drift check holds
  **every buy**, again each session, until someone acts. Sales and stops go on.
  1. Check it on the Engine page ("Books and broker"): the broker has more shares of X, and the extra ones are the
     shares held over the ex-date times the dividend (5% of 40 is 2). When that is no whole number (5% of 45 is 2.25),
     the broker adds the whole shares and pays the rest in cash (2 shares), or adds the fraction too (2.25 shares).
     A number that is neither is something else: look for it.
  2. Sell exactly the extra shares by hand in Alpaca's paper account. The drift halt of that day then ends at the next
     session start. (Or accept the share difference on the page: buys start again at once, in every stock but X, whose
     buys wait while the dividend is not booked. The extra shares then stay: the engine never sells them, and once the
     rule has sold its own shares of X the account guard holds every buy from the next session start, because the run
     does not hold X any more: "account not clean", until you sell them by hand.)
  3. What is left after the sale by hand: its cash, and the fill on an order the engine does not know (it holds the
     buys of X only). If the page shows a cash difference, accept it with a reason; the fill is accepted with it. If
     the cash is within the tolerance ($1 or 0.05% of the pot, whichever is more), only the unknown fill is left, and
     the page has no button for that alone: use the command line (`python -m kaibot.engine.reconcile --accept
     "reason"`), or leave it: it clears by itself after 3 days.

- **Spin-offs, mergers and ticker changes (R18-ENGINE-1).** Alpaca's record has two dates: the ex-date and the process
  date, when the shares arrive. The second can be weeks later (J to AMTM: 16 and 30 May 2025). The engine says "not
  applied, ask Alpaca support" from two weekdays after the later one, not before. It adopts a spin-off's shares on the day
  they arrive, for the parent's shares held now or over the ex-date. When support applies an action the engine had
  reported, it is adopted up to 60 days after its date; any other action up to 10 days after it.
  New shares are never adopted when the run's fills say it held no share of the parent over the ex-date, and they go to
  the rules that held it then, not to a rule that bought the parent afterwards.
- **Two records of one day (R18-ENGINE-4).** A split and a spin-off on one day (HON, 29 Jun 2026): the spin-off's count
  may also be the ratio on the shares held before that split. A cash merger and a merger in shares for one stock (PARA,
  2025): the engine books the one the broker shows, new shares or the record's cash. While it shows neither, or both,
  nothing is booked, `corporate_action_not_adopted` says so and buys wait.
- **A cash merger on record and a sale at market (round 18).** Alpaca can leave a merger undone while the stock is sold at
  the broker, by a fail-safe or by hand. A sale the books do not have explains the missing shares: it is booked as that
  sale (a fail-safe's) or left to you (one by hand), never at the merger's price. A merger the engine reported as not
  applied is booked only when Alpaca's payment rows (`MA`) show it; until then `corporate_action_not_adopted` says it
  waits, buys are held, and "Flatten and stop" waits one full session at most. If support applied it without such rows,
  accept the difference on the Engine page: buys go on, but the stock stays in the run's books and its cash stays missing
  from them.
- **A fail-safe's sale while the engine runs (round 19).** When the broker holds fewer shares than the books, with or
  without an action on record, the engine reads the broker's fills at once, then every 5 minutes while they differ, and
  books a fail-safe's sale, all or a part, at its own price. If it cannot yet, `corporate_action_not_adopted` says so and
  "Flatten and stop" waits one full session at most. A sale by hand is named there and stays yours.

## Reconciliation with the broker (S78, #118)

At start-up, at every session start, and every 15 minutes while a difference is open, the engine compares the ledger
with the broker (`engine/reconcile.py`):

- **What is checked:** shares per symbol, and the cash change since the run began. The cash change is net of
  dividends accrued at the ex-date that are not paid yet.
  Alpaca's paper account pays no dividends at all, so there an unpaid one stays in that sum for good and is said once
  as information (`dividend_unpaid`, R8-ENGINE-1). At a venue that pays them, one still missing 10 days after its pay
  date becomes a cash difference.
- **Tolerance (cash):** the larger of **$1 and 0.05% of the run's pot** ($50 at $100k). It covers what the ledger
  does not model to the cent:
  - a regulatory fee the venue has taken but not posted yet. Alpaca puts no fee on a fill; it posts its fees
    (SEC, FINRA TAF, CAT) as `FEE` activities the evening after the trades, and the engine books each one once, as
    a `fee` ledger entry, at the next session start (#238). So these fees no longer use up the tolerance over
    time;
  - cash in lieu and dividend amounts rounded by the broker;
  - dividend withholding.
- **Tolerance (shares):** none.
- **Fills (live since M9 1.13, #438).** With the daily path on (`KAIBOT_MULTIDAY=on`), each check also reads the
  account's fill activities and reports:
  - `foreign_fill`: a fill on an order the engine does not know (an order placed by hand, or by another program
    with the same keys). It shows even when the shares and the cash agree again, for example a buy and a sale by
    hand. Buys in that stock wait; sales and buys in other stocks go out.
  - `unbooked`: an order of the daily path whose filled shares at the broker exceed the fills booked (the
    activity has not arrived yet). It clears at the next check after the activity is booked.
  - Both stop buys **in their own stock only** (QA-Ops review of #522): the rest of the rebalance goes out. A
    share or cash difference, or a failed read, still stops every buy.
  - **A share difference in a stock whose order of an earlier day is still unread** (audit 8, E9-1): it may be that order's
    own fill. `reconcile_blocked` names the stock in `unread_orders` and says not to accept. If the difference is accepted
    all the same, the stock's buys wait until the order is read; before, its shares were bought a second time.
  - `unbooked` heals at the next check once the fill's activity is read (every 15 minutes while a difference is
    open). On the order's own New York day it cannot be accepted: the activity is on its way. **From the next day
    on** (#529; the difference carries `aged: true`, and `reconcile_blocked` names it in `unbooked_aged`) the owner
    decides, on the Engine page's "Books and broker" sheet (migration 0040) or with the engine command
    `accept_reconcile` and rows `{"kind": "unbooked", "symbol", "coid", "venue", "booked", "action"}`:
    - `book`: the engine reads the order at the broker again and books the filled shares it shows, at the order's
      average fill price, without fees (a fee shows as a cash difference, as before). The journal's `fill` has the
      activity id `owner:<coid>:<shares>`; if the real activity still comes, it is recorded as covered
      (`om_covered`) and not booked a second time. The rule can then sell the shares, and buys in the stock resume.
    - `accept`: the books stay as they are; the order is no longer counted as unbooked (`om_state` with `waived`).
      An activity that still comes is booked as any fill: the broker's report is the fact.
    - The rule of #493: the rows must be exactly the day-old unbooked fills of the last check, at the numbers shown,
      and the broker must still show that filled quantity, readable, with an average price above zero; otherwise
      nothing is done and the refusal is in the heartbeat. Such a command carries only these rows: a booking
      changes the books' shares and cash, so the gaps left afterwards are accepted as before, for what is left.
  - A `foreign_fill` clears when the owner accepts it or when the fill is older than 3 days (`FOREIGN_MAX_AGE`).
    Accepting: an acceptance (dashboard, command or command line, below) also accepts the fills on unknown orders
    that were in the same check, each by its activity id (`reconcile_resolved`, `foreign`); a later fill on an
    unknown order is a new difference. When only such fills are open there is no number to accept on the
    dashboard: use `python -m kaibot.engine.reconcile --accept "reason"`, or let them clear after 3 days.
  - The engine's own orders outside the order manager (intraday entries, their bracket legs and exits, the
    full-flatten sales) are never foreign: their broker order ids are kept in the journal (`own_order_ids`,
    `md_exit`). The fail-safes' stops are adopted by the order manager and booked there.
  - Fills from before the first check on a journal are not judged (`recon_fills_since`, journalled once): at
    the release that switched this on, and on a new journal after a takeover, the recent activities hold fills
    of orders that journal never saw. The share and cash checks cover that time, as before.
  - Without the daily path there is no order manager, and these two checks do not run.
- **While a difference is open:**
  - entries (buys) are blocked; on the daily path, buys in the affected symbol, and every buy on a cash difference;
  - a sale that only reduces exposure goes out: at most min(ledger, broker) shares in a symbol whose shares differ;
  - exits, flattens, protective stops and cancels are never blocked;
  - a failed read counts as a difference (fail closed).
- **Clearing a real difference.** The owner accepts it with a reason:
  - command line: `python -m kaibot.engine.reconcile --status`, then `--accept "reason"`;
  - engine command: `accept_reconcile` with `{"reason": ...}`;
  - dashboard (#439, M9 1.14; needs migration 0037): Engine page, safety check "Books and broker". The sheet shows
    each difference (the stock, the engine's shares against the broker's, the cash difference) from the heartbeat's
    `reconcile` block, asks for a reason and a tick that the numbers were compared with the broker, and queues
    `kb_command('accept_reconcile', {"reason": ..., "shown": [{"kind", "symbol", "offset"}]})`. The engine reads the
    broker again and accepts only when `shown` is exactly what it finds (all or nothing). A refusal is the event
    `reconcile_blocked` with `when: accept_refused` and stays in the heartbeat (`reconcile.refused`) until an
    acceptance or a clean check; buys stay stopped. Differences without an `offset` (a failed read, a fill on an
    unknown order, a fill not booked yet) cannot be accepted: they clear only when the books agree.

  The accepted difference is journalled as an offset (`reconcile_resolved`) and survives restarts. The same
  difference stays accepted; a difference that changes by more than the tolerance blocks again.
  **The drift check goes by the same accept** (R17-QA-4): an accepted share difference is no drift while the accept is in
  force, for that stock and exactly that amount. Another amount, another stock, or an accept that has ended is drift as
  before. The drift halt raised before the accept ends with it (one `halt_cleared` event, "the owner accepted the share
  difference"): at once for the dashboard and the engine command, at the next check (15 minutes at most) for the command
  line. It stays when anything else differs, when the account is not clean, or when it was raised after the accept;
  another halt asked for meanwhile (refused orders, loop errors) then holds on its own.
  A drift halt that ends because a late corporate action was adopted puts such a halt back in the same way.
  The accept speaks for the
  difference only: shares of a stock the run does not hold still make the account "not clean", which holds every buy.
  An accept whose difference is gone or changed at a start or a session start ends there: one `reconcile_expired` event
  names what ended (`offsets`: kind, stock, amount as accepted), the journal's entry of the same name says the same.

## Migrations to apply

`0018_m7_ledger.sql`. Additive and re-runnable. Apply it before or after this code starts on paper:

- Before (or while today's engine runs): the replicator sees `ledger_day` and `segment.jseq` and replicates with
  engine ids and `jseq` (idempotent), including the ledger tables.
- Not applied yet: at its first contact with Supabase the replicator finds them missing and writes the pre-0018
  tables as the engine always did (database ids, mapped in the journal's `idmap`; no `jseq`; `ledger_day` and
  `ledger_position` stay in the journal). The dashboard keeps updating with today's RPCs; `kb_book` and
  `kb_equity_series` do not exist yet. A lost answer may duplicate a row on retry (as before S77), and
  `python -m kaibot.engine.journal --rebuild` is refused. `--check` shows `"schema": "pre-0018"` on the
  journal line.
- Applied while the engine runs: nothing changes until the engine restarts (the check is done once); then it
  switches to the new tables. Rows sent before the switch keep their database ids; references to them go through
  the map. The ledger rows of the sessions before the switch are not sent (they stay in the journal).

## RPC contract for the multi-day dashboard (S90)

All owner-checked, `security definer`, granted to `authenticated`, like the other `kb_*` functions. Money in US
dollars, fractions 0..1, sessions `YYYY-MM-DD` (New York), times ISO 8601.

### `kb_book(p_run bigint, p_session date default null) -> jsonb`

The book at a session's close (default: the latest session the ledger closed). The shape of `MultidayBook` in
`apps/web/src/lib/multiday.ts`:

```
{ run_id, session,
  mtm: { ts, at_close: true, cash, invested, equity, equity_reported, start_equity, prev_close_equity,
         open_equity: null, dividends_to_date },
  positions: [ { rule, symbol, qty, avg_cost, last, last_ts, mark, opened_session, dividends,
                 stop: { price, state: "resting" | "missing" | "re-arming" } | null } ],
  exposure: { gross, overnight, cap: null, by_rule: [ { rule, value, share } ], market_filter: [] },
  reconciled: { ok, ts, positions, cash_diff } | null }
```

With no close yet: `{run_id, session: null, mtm: null, positions: [], exposure: null, reconciled: null}`.

### `kb_equity_series(p_run bigint, p_from date default null, p_to date default null) -> jsonb`

The pot marked to market, one point per session, oldest first:
`[{session, start_equity, close_equity, close_equity_venue, cash, invested, dividends, pnl, pnl_venue, pnl_shadow,
gross, positions, marked}]`. Sessions closed before the ledger existed have `marked: false`, the old realised
equity and nulls for the rest.

### `kb_report` (changed) and the compatibility view

`kb_report.start_equity` now reads `kaibot.daily_result_mtm` (daily_result plus the ledger's start and close
equity, falling back to the old "pot + realised results" for unmarked sessions). Every other dashboard RPC reads
the same tables as before and is unchanged. The minute `ledger` row keeps its shape; if two rules hold one stock,
the second appears as `"SYMBOL|strategy"` in `positions`.

### Against the frontend draft (`apps/web/src/lib/multiday.ts`)

| Draft | Contract | Note |
|---|---|---|
| `MultidayBook` fields | same names | |
| `mtm.equity` = cash + invested | same (`close_equity_venue`) | `bookTotals` agrees with it |
| - | `mtm.equity_reported` (added) | what the engine sizes and stops on ("report the worse": reported results, not venue fills) |
| `mtm.start_equity` "the run's starting pot" | the pot (`run.amount_usd`) | |
| `mtm.prev_close_equity` | `ledger_day.start_equity` | the base of today's daily stop, on the reported basis |
| `mtm.open_equity` | always `null` | not kept |
| `mtm.at_close` | always `true` | intraday values: a later story (the minute `ledger` row has them by symbol) |
| `positions[].last` | the close mark, `null` when no price was found | `mark` (added) always holds the price used |
| `positions[].stop.state` | `resting` or `missing` | `re-arming` arrives with the order manager (S78) |
| - | `positions[].dividends` (added) | |
| `exposure.cap: number` | `null` until the stakeholder confirms the level limits | type should be `number \| null` |
| `exposure.market_filter` | `[]` | the portfolio builder's (S79) |
| `reconciled: {ok, ts}` | plus `positions`, `cash_diff` | |
| - | `kb_equity_series` | the "MTM pot series" for the chart |

Frontend (not edited here): replace the draft types with these, make `cap` nullable, drop the mock.

## The minute row (`kaibot.ledger`, #384)

One row a minute while the engine trades. Contract between the engine (`Engine._ledger`, `_md_minute`) and the
dashboard (`apps/web/src/lib/marks.ts`, `engineMarks`); `kb_overview` returns the whole newest row as `ledger`.

| Field | Meaning | Authoritative for |
|---|---|---|
| `equity_venue`, `equity_shadow` | the run marked now (unchanged) | the pot (`potNow`: the lower of the two) |
| `positions` | **day positions only** (unchanged). A multi-day sleeve never goes here | the dashboard's day-position rows |
| `cash` | the row's equity less everything the row lists, in whole cents (was: equity less day positions, so a multi-day book showed as cash) | a "cash" figure |
| `multi_day` (jsonb, migration 0034) | `{v: 1, cash_ledger, invested, settling: [symbol], positions: [{rule, symbol, qty, avg_cost, mark, mark_ts, mark_from, value}]}` | the price of each multi-day holding in that minute |

- Identity, exact to the cent (`tests/test_ledger_minute_multiday.py`): `cash + multi_day.invested + Σ positions[s].qty × last = equity`.
  `cash_ledger` is the ledger's own cash (`Book.cash`); `cash` equals it within one cent per holding (each holding's
  `value` is rounded to the cent).
  "equity" here is the engine's reported equity (`equity_now`, realised P&L counted as min(venue, shadow) per
  trade). It equals `equity_venue` and `equity_shadow` while every closed trade of the day has the same venue and
  shadow P&L, which is always the case with multi-day rules only (a multi-day sale counts one P&L for all three).
  An intraday trade whose venue and shadow fills differ moves `equity_venue` away by `realized_venue -
  realized_reported`; `cash` then follows the reported equity, not the venue's (QA-Ops on #384).
- If building the block fails, the row is written without it (logged) and the minute goes on: it is a report.
- `mark` is the price `equity_now` counts the sleeve at, in this order: the last minute bar (`mark_from` `minute_bar`,
  `mark_ts` the bar's end), the broker's `current_price` (`broker`, the time of the positions read), the last close
  mark (`last_close`, 16:00 ET of that close), the average cost (`cost`, `mark_ts` null). Nothing new is fetched.
- `settling`: symbols with a daily-path order open (15:50-15:57 ET near-close orders) or a multi-day sale not yet
  booked. A fill is booked at the start of the tick that sees it; until then it is in neither `cash` nor
  `multi_day.positions`. A reader does not compare shares while `settling` is not empty.
- `multi_day` is absent (no key) for an engine without the daily path that holds no multi-day sleeve.
- No double counting: the dashboard takes day positions from `positions` only and prices the **booked** book
  (`kb_book`) with `multi_day.positions` only when the row is today's, `settling` is empty and the row lists exactly
  the book's (rule, symbol, shares); the account's live prices (`/api/marks`) come first. Otherwise the close marks.
- Before 0034 is applied the replicator sends the rows without `multi_day` (the journal keeps it), says so once
  (event `multi_day_column_missing`) and tries the column again hourly; no restart is needed after the apply.
