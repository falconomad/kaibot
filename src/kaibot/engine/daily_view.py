"""The daily view the live path decides and sizes on: the evening's prices read from the daily store, point-in-time
(`StoreLoader`), the index's tradable names in it (`widen`, `tickers_only`), and the counts and the fetch note that a
decision journals. A loader returns `daily.DailyData` for a session or raises DataNotReady, or one of its two kinds,
StoreHeld and StoreFailedCheck. Moved out of engine/live_daily.py unchanged, which imports and re-exports the names;
this module never imports live_daily. In the live engine only this module and `StoreActions` (engine/daily_engine.py)
read the daily store, and only with KAIBOT_MULTIDAY=on (#124, tests/unit/test_daily_store.py)."""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from kaibot.broker.protocol import is_ticker
from kaibot.engine.daily import DailyData

log = logging.getLogger("kaibot.engine.daily")

# #849: the live universe (config/profiles.yaml `multi_day.live_universe`, read once at the engine's start)
TICKERS, FULL_INDEX = "tickers", "full_index"


class DataNotReady(RuntimeError):
    """The daily store does not hold the decision's session yet (or not as available at this time)."""


class StoreHeld(DataNotReady):
    """D8-2 (audit 8): the prices are in the store, and the store waits for a person (`ingest/data_alarms`, the revision
    hold). A fetch does not cure it. The message is the reason and the cure."""


class StoreFailedCheck(DataNotReady):
    """The daily store holds the session, but a bar inside the decision's look-back fails a hard integrity check
    (kaibot.ingest.daily_integrity): no decision on those prices. The message is the check's plain reason."""


def with_session(data: DailyData, day: date, splits: Mapping[str, float] | None = None) -> DailyData:
    """`data` (rows up to the decision's close) with one more row for the fill session `day`: no prices (nothing of
    that session is known yet), only the splits the ledger booked at its open (shares per share). The builder reads
    row i only for the split; every other read is of row i - 1."""
    n = len(data.symbols)
    nan = np.full((1, n), np.nan)

    def add(a):
        return None if a is None else np.vstack([a, nan.astype(a.dtype) if a.dtype.kind == "f" else
                                                 np.zeros((1, n), dtype=a.dtype)])

    split = np.ones((len(data.dates) + 1, n)) if data.split is None else np.vstack([data.split, np.ones((1, n))])
    for s, r in (splits or {}).items():
        if s in data._col and r and math.isfinite(r) and r > 0:
            split[-1, data.col(s)] = float(r)
    div = None if data.div is None else np.vstack([data.div, np.zeros((1, n))])
    member = None if data.member is None else np.vstack([data.member, data.member[-1:]])
    return DailyData(
        dates=np.r_[data.dates, np.array([np.datetime64(day, "D")])], symbols=list(data.symbols),
        sig_c=add(data.sig_c), sig_h=add(data.sig_h), sig_l=add(data.sig_l), raw_o=add(data.raw_o),
        raw_c=add(data.raw_c), raw_h=add(data.raw_h), raw_l=add(data.raw_l), v_first=add(data.v_first),
        v_last=add(data.v_last), raw_v=add(data.raw_v), stocks=data.stocks, spy=data.spy, member=member, split=split,
        div=div, terminal={}, exits={}, spy_tr=None, universe=data.universe, notes=dict(data.notes),
        sig_unfilled_c=add(data.sig_unfilled_c), sector=dict(data.sector), dropped=dict(data.dropped))


def as_of(data: DailyData, k: int) -> DailyData:
    """The same data as it stood after the close of row k: rows > k are not there (the parity test's loader: what the
    live loader reads from the daily store on the evening of session k)."""
    cut = slice(0, k + 1)

    def c(a):
        return None if a is None else a[cut]

    return DailyData(
        dates=data.dates[cut], symbols=list(data.symbols), sig_c=c(data.sig_c), sig_h=c(data.sig_h),
        sig_l=c(data.sig_l), raw_o=c(data.raw_o), raw_c=c(data.raw_c), raw_h=c(data.raw_h), raw_l=c(data.raw_l),
        v_first=c(data.v_first), v_last=c(data.v_last), raw_v=c(data.raw_v), stocks=data.stocks, spy=data.spy,
        member=c(data.member), split=c(data.split), div=c(data.div), terminal={},
        exits={j: [s for s in v if s <= k] for j, v in data.exits.items()}, spy_tr=c(data.spy_tr),
        universe=data.universe, notes=dict(data.notes), sig_unfilled_c=c(data.sig_unfilled_c),
        sector=dict(data.sector))


def fetch_note(doc: Mapping | None) -> dict | None:
    """#1235 / #1236 (data lane hand-offs): what a decision records of the daily fetch it was taken on, from the
    store's "fetch complete" marker: `through`, and when the marker has them, the session's coverage (`session`,
    `live`, `holding`, the `missing` keys, recorded halted or late) and the store's `fingerprint`. None without a
    readable marker (a store filled before #848)."""
    if not isinstance(doc, Mapping) or not doc.get("through"):
        return None
    out: dict = {"through": str(doc["through"])}
    for k in ("session", "live", "holding"):
        if doc.get(k) is not None:
            out[k] = doc[k]
    if isinstance(doc.get("missing"), list):
        out["missing"] = [str(m.get("key")) if isinstance(m, Mapping) else str(m) for m in doc["missing"]]
    if doc.get("fingerprint"):
        out["fingerprint"] = str(doc["fingerprint"])
    return out


def fetch_record(data) -> dict | None:
    """#1236: the fetch note of a view (`fetch_note`), as each decision record and event carries it (`fetch`); at
    most 30 missing keys are named. None for a view without one (research, a store without the marker)."""
    note = (getattr(data, "notes", None) or {}).get("fetch")
    if not note:
        return None
    out = dict(note)
    if "missing" in out:
        out["missing"] = list(out["missing"])[:30]
    return out


def view_since(k: date, opened: Iterable[object]) -> date | None:
    """Where the view of session k must start so that the owner's own exits (`daily.price_exits`) see every holding
    since the close before its first buy, with the 20 sessions its normal swing is measured over. None while
    StoreLoader.LOOKBACK_DAYS reaches that far (a stock held for less than about 18 months)."""
    days = [date.fromisoformat(str(d)[:10]) for d in opened if d is not None]
    if not days:
        return None
    first = min(days) - timedelta(days=60)
    return first if first < k - timedelta(days=StoreLoader.LOOKBACK_DAYS) else None


class StoreLoader:
    """The daily view of the evening of session k from the daily store (`<root>/daily`, written by
    scripts/fetch_daily.sh on the Mac; free Alpaca history under the shared budget). The same preparation as the
    ten-year test (`engine/daily_report.load_store`, `mode` "pit": the S&P 500 members of each date), read only up to
    k and only once k's bars are available (`available_ts`, 20:15 ET): otherwise DataNotReady (fail closed: no
    decision, no order). Before the view is read, the bars of the keys it loads, over its look-back, pass the live
    integrity gate (kaibot.ingest.daily_integrity.StoreGate, #230): a structural error, a bad bar in SPY or a sector
    ETF, more than 1% of the stocks failing, or an unreadable file: StoreFailedCheck (no decision for any rule).
    Otherwise a stock with a bad bar is dropped from the evening's view (never bought; `data.dropped`, key ->
    reason), and a rule that holds a dropped stock keeps it as it is and decides the rest (#1523). A stock whose split
    is in dispute on the view's last session is not in the ranking either; its prices are good, so it is named apart
    (`data.notes["in_doubt"]`, symbol -> reason; audit loop, R1-QUANT-1). A dispute older than the view keeps no
    stock out: it is located on the store's whole history, as in the ten-year test (R2-QUANT-2). Live, a held company
    whose bars stop is the venue's business (Alpaca books a delisting), so the research runner's terminal closes
    are dropped. docs/ops/daily_bars.md says what to do when the gate trips.

    Audit 3, E-1 (live only; the research loader is not touched): a stock column whose name is not a ticker (a
    current index member the store holds under SYMBOL@ASOF, 225 of 500 since #817) is never tradable in the live
    view (`tickers_only`): the venue knows no such asset. The view says which (`data.notes["live_universe"]`), the
    path writes `multi_day_not_tradable` at its start and at each decision, and `./scripts/check_pit_store.sh`
    counts them apart.

    #849 (audit 3, 10C.7; `wide`, config/profiles.yaml `multi_day.live_universe: full_index`): the full index. At the
    view's boundary every stock column named by a store key whose company is an index member at the view's last
    session, or still trades then, is renamed to the ticker that denoted the company that session (`widen`:
    `APP@2026-11-05` -> APP, `PSKY@...` -> SKYD after 6 Oct 2026, `BNY@2026-11-05` -> BNY); the view keeps the
    ticker-to-key map (`data.notes["ticker_key"]`, `key_of`) for the reads that go to the store by key (the
    daily-data checks). Every current member gets a sector (the universe file's, else ingest/sp500/sectors.csv); a
    member with none is held back (`NO_SECTOR`), as is a key no ticker can be found for. Only with the store's
    "fetch complete" marker (#848, 10C.6): without it the wide view is not ready (fail closed). The narrow view
    (`wide` False, the default) is exactly as before."""

    LOOKBACK_DAYS = 600  # ~410 sessions: the longest signal window (SPY's 200-day average) plus ATR and ADV

    def __init__(self, root: Path, universe_file: Path, mode: str = "pit", market: str = "SPY", *,
                 wide: bool = False, sectors: Mapping[str, str] | None = None) -> None:
        self.root, self.universe_file, self.mode, self.market = Path(root), Path(universe_file), mode, market
        if wide and mode != "pit":
            raise ValueError("the full-index live universe (#849) needs the point-in-time view (mode 'pit')")
        self.wide = bool(wide)  # fixed for the life of the loader: the engine reads it once, at its start
        self._sectors = None if sectors is None else {str(k).upper(): str(v) for k, v in sectors.items()}
        self.ticker_key: dict[str, str] = {}  # #849: ticker -> store key of the last view (`widen`)
        self._gate = None  # kaibot.ingest.daily_integrity.StoreGate, made at the first decision
        self.view_from: date | None = None  # a longer view, from here (`view_since`); None: LOOKBACK_DAYS

    def held(self) -> str | None:
        """D8-2 (audit 8): why the store waits for a person, or None (`data_alarms.active_hold`)."""
        from kaibot.ingest import data_alarms

        hold = data_alarms.active_hold(self.root / "daily")
        return None if hold is None else data_alarms.held_reason(hold)

    def available(self, k: date, now: datetime) -> str | None:
        """None when session k's bars are in the store and were available at `now`; else why not. An open revision hold
        comes first: whatever else is missing, no fetch marks the store complete until a person has confirmed it."""
        return self.held() or self._missing(k, now)

    def _missing(self, k: date, now: datetime) -> str | None:
        """`available` without the hold: what the store itself lacks for session k."""
        from kaibot.ingest.daily_bars import complete_path, read_complete, refused_reason
        from kaibot.ingest.daily_store import DailyStore

        store = DailyStore(self.root / "daily")
        try:
            b = store.bars(self.market, start=k, end=k)
        except (FileNotFoundError, OSError) as e:
            return f"no daily store at {self.root / 'daily'} ({type(e).__name__})"
        if not len(b):
            return f"the daily store has no {self.market} bar for {k} (run ./scripts/fetch_daily.sh after 20:15 ET)"
        ts = b["available_ts"].iloc[-1] if "available_ts" in b else None
        if ts is None or pd.isna(ts):
            return f"{self.market} {k}: the bar has no available time (not written by scripts/fetch_daily.py)"
        ts = pd.Timestamp(ts)
        ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts
        if ts.to_pydatetime() > now:
            return f"{self.market} {k}: the bar is available from {ts.isoformat()}, not yet at {now.isoformat()}"
        # audit 3 D-7 (#848): SPY's bar says only that the fetch got as far as SPY. Once the store carries the
        # "fetch complete" marker of scripts/fetch_daily.py, session k is ready only when the last complete run
        # reached it (a fetch still running at 98% coverage is not finished: its tail names and its corporate
        # actions are missing). A store without the marker (filled before #848) is read as before
        done = read_complete(self.root / "daily")
        if done is None and self.wide:  # #849: the full index only on a store whose last full fetch finished
            return (f"the full-index live universe (#849) needs the daily fetch's completion marker "
                    f"{complete_path(self.root / 'daily')} (#848), which this store does not have yet: run "
                    "./scripts/fetch_daily.sh to the end")
        if done is not None:
            through = done.get("through")
            if not through:
                return f"the daily store's fetch marker {complete_path(self.root / 'daily')} cannot be read"
            if str(through) < str(k):
                return refused_reason(self.root / "daily", k) or (  # D9-2: the true reason and cure
                    f"the daily fetch for {k} has not finished (the last complete run reached {through}; "
                    "run ./scripts/fetch_daily.sh)")
            # #1235 (data lane hand-off): the marker says how many live keys hold k; the loader reads that number
            # instead of assuming it (a marker without it, written before #1235, reads as before)
            live, holding = done.get("live"), done.get("holding")
            if done.get("session") == str(k) and isinstance(live, int) and isinstance(holding, int) and live > 0 \
                    and holding < self.MIN_COVERAGE * live:
                return (f"the daily fetch of {k} has only {holding} of {live} live keys holding it (below "
                        f"{self.MIN_COVERAGE:.0%}): run ./scripts/fetch_daily.sh again")
        return None

    def __call__(self, k: date, now: datetime) -> DailyData:
        if held := self.held():
            raise StoreHeld(held)
        return self.stored(k, now)

    def stored(self, k: date, now: datetime) -> DailyData:
        """The view of session k whether or not the store is held: for the send of a decision already journalled, which
        a hold never stops (audit 8). A new decision asks the loader itself."""
        why = self._missing(k, now)
        if why:
            raise DataNotReady(why)
        from kaibot.engine import daily_report as dr

        usual = k - timedelta(days=self.LOOKBACK_DAYS)
        start = min(usual, self.view_from or k)
        if self._gate is None:
            from kaibot.ingest.daily_integrity import StoreGate

            self._gate = StoreGate(self.root / "daily", self.market)
        dropped: dict[str, str] = {}

        def screen(symbols, stocks):
            # judged over the usual look-back, also when the view is longer: an old bad bar must not stop a decision or
            # take a held stock's stops away. It is only said
            v = self._gate(usual, k, symbols, stocks)
            if v.block:
                raise StoreFailedCheck(v.block)
            if start < usual:
                self._say_old_errors(start, usual - timedelta(days=1), symbols)
            dropped.update(v.dropped)
            return sorted(v.dropped)

        try:  # D4-7: the membership in force at the view's last session, never the clock's date
            m, _ = dr.load_store(self.root, self.universe_file, self.mode, str(start), str(k), screen=screen,
                                 today=k, short_view=True)
        except (SystemExit, ValueError, FileNotFoundError) as e:
            raise DataNotReady(f"daily store unreadable: {e}") from None
        data = DailyData.from_market(m)
        if data.dates[-1].astype(object) != k:
            raise DataNotReady(f"the daily view ends {data.dates[-1]}, not {k}")
        data.terminal = {}
        data.dropped = dropped
        from kaibot.ingest.daily_bars import read_complete

        note = fetch_note(read_complete(self.root / "daily"))
        if note is not None:  # #1235 / #1236: the marker's coverage and fingerprint, for each decision to carry
            data.notes["fetch"] = note
        if not self.wide:
            why = self.incomplete(data)  # on every member and on the tickers alone (06b4ad8), before any is held back
            if why:
                raise DataNotReady(why)
            data.notes["live_universe"] = tickers_only(data)  # audit 3, E-1
            return data
        # #849: tickers at the view's boundary, then the coverage check on the stocks the wide view can trade
        from kaibot.ingest.sp500_pit import Membership

        ms = Membership.load(universe=self.universe_file, store=self.root / "daily", today=k)  # D4-7
        wide_boundary(data, ms, self.sectors(), self.universe_sectors())
        why = self.incomplete(data)
        if why:
            raise DataNotReady(why)
        self.ticker_key = dict(data.notes["ticker_key"])
        return data

    def _say_old_errors(self, start: date, end: date, symbols: Sequence[str]) -> None:
        """One warning for bad bars in the part of a longer view (`view_from`) before the usual look-back."""
        from kaibot.ingest.daily_integrity import failure_reason, window_errors
        from kaibot.ingest.daily_store import DailyStore

        try:
            why = failure_reason(window_errors(DailyStore(self.root / "daily"), start, end, symbols, self.market))
        except Exception as e:  # never what stops a decision
            why = f"not checked ({type(e).__name__}: {e})"
        if why:
            log.warning("prices from %s to %s, read for a stock held that long: %s", start, end, why)

    def sectors(self) -> dict[str, str]:
        """#849: company -> sector ETF for the members the universe file does not list (ingest/sp500/sectors.csv,
        or the mapping the loader was given)."""
        if self._sectors is None:
            from kaibot.ingest.sp500_pit import read_sectors

            self._sectors = read_sectors()
        return self._sectors

    def universe_sectors(self) -> dict[str, str]:
        """The universe file's sectors (symbol -> ETF), Amendment 4's source for its own names (the same reading as
        the research harness's `universe_sectors`, which the live path does not import)."""
        import yaml

        cfg = yaml.safe_load(self.universe_file.read_text())
        return {str(x): str(etf) for etf, syms in (cfg.get("sectors") or {}).items() for x in syms}

    def key_of(self, symbol: str) -> str:
        """#849: the store key of a ticker of the last view (the ticker itself when it is its own key, or on the
        narrow view)."""
        return self.ticker_key.get(symbol, symbol)

    def not_tradable(self, today: date | None = None) -> dict | None:
        """Audit 3, E-1, for the path's start (no bars are read; None in mode "today"): the current index members
        the live view will not trade because the store holds them under a key that is not a ticker. `key`: the key
        `sp500_pit.Membership.key_map` picks for each (its universe ticker, else its SYMBOL@ASOF key in the store).
        {"members": current members, "not_mapped": [keys]}. The tradable count is not here: it needs the evening's
        prices (a bar of the session, price, liquidity), so it is said at each decision. D4-7: `today` is the
        session date the membership stands on (the engine passes its New York date; None: the machine's date)."""
        if self.mode != "pit":
            return None
        import yaml

        from kaibot.ingest.daily_store import DailyStore
        from kaibot.ingest.sp500_pit import Membership

        cfg = yaml.safe_load(self.universe_file.read_text())
        listed = {str(x) for syms in cfg["sectors"].values() for x in syms}
        have = set(DailyStore(self.root / "daily").keys())
        ms = Membership.load(universe=self.universe_file, today=today)  # D4-7: the engine's session date
        current = sorted(ms.current())
        keys = {c: next((k for k in ms.keys(c) if k in listed or k in have), None) for c in current}
        if not self.wide:
            return {"members": len(current),
                    "not_mapped": sorted(k for k in keys.values() if k is not None and not is_ticker(k))}
        # #849: on the wide view a key is mapped to the company's ticker of today; only a member without one, or
        # without a sector, is held back
        today, uni, sec = ms.today, self.universe_sectors(), self.sectors()
        not_mapped, no_sector = [], []
        for c, k in keys.items():
            if k is None:
                continue
            t = k if is_ticker(k) else ms.ticker_on(c, today)
            if t is None or not is_ticker(t):
                not_mapped.append(k)
            elif not (uni.get(t) or uni.get(ms.universe_ticker(c) or "") or sec.get(c)):
                no_sector.append(t)
        return {"members": len(current), "not_mapped": sorted(not_mapped), "no_sector": sorted(no_sector),
                "wide": True}

    MIN_COVERAGE = 0.97  # of the stocks that had a bar the session before: a normal day misses a few halted names

    @classmethod
    def incomplete(cls, data: DailyData) -> str | None:
        """QA-Ops review of #207: SPY's bar of k says only that the refresh got as far as SPY. A refresh that stopped
        part-way (HTTP error, budget) leaves most stocks without k, and the view would carry their last close
        forward: a decision on yesterday's prices. So the view is ready only when at least MIN_COVERAGE of the stocks
        that had an (unfilled) close at k - 1 also have one at k; otherwise DataNotReady (no decision).

        Audit 3, E-1 (QA-Ops review of #824): judged twice, on every stock and on the tradable ones alone (tickers,
        the set the live path traded until #817). The second keeps the bar of 06b4ad8: the 225 keys held back
        (`tickers_only`) must not let the decision go ahead while more than 3% of the stocks it can trade lack k."""
        c = data.sig_unfilled_c if data.sig_unfilled_c is not None else data.raw_c
        if c is None or len(data.dates) < 2 or not len(data.stocks):
            return None
        cols = np.asarray(data.stocks, dtype=int)
        why = cls._coverage(data, c, cols, "stocks")
        tick = np.asarray([j for j in cols.tolist() if is_ticker(data.symbols[j])], dtype=int)
        if why is None and 0 < len(tick) < len(cols):
            why = cls._coverage(data, c, tick, "tradable stocks (tickers)")
        return why

    @classmethod
    def _coverage(cls, data: DailyData, c: np.ndarray, cols: np.ndarray, what: str) -> str | None:
        before = np.isfinite(c[-2, cols])
        if data.member is not None:
            before &= np.asarray(data.member[-2, cols], dtype=bool)
        n = int(before.sum())
        if n == 0:
            return None
        have = int((before & np.isfinite(c[-1, cols])).sum())
        if have < cls.MIN_COVERAGE * n:
            return (f"the daily store holds {data.dates[-1]} for only {have} of {n} {what}: the refresh has not "
                    "finished (run ./scripts/fetch_daily.sh again)")
        return None


def widen(data: DailyData, ms, sectors: Mapping[str, str], universe_sectors: Mapping[str, str]) -> dict:
    """#849 (audit 3, 10C.7; findings E-1, D-1, D-10): the full-index live view. Changes `data` in place:

    - every stock column named by a store key (SYMBOL@ASOF) is renamed to the ticker that denoted its company on the
      view's last session (`Membership.ticker_on`), when the company is an index member that session or its series
      still has a bar that session (a former member still trading: never bought, but a held one is still found and
      sold). A key of a company that is neither (a delisted name: WBD after 6 Oct 2026, SIVB) keeps its key: never
      tradable (`tickers_only`). A key whose ticker is already a column, or another key's, keeps its key too
      (`kept`, with why);
    - every stock column that is a member at the last session gets a sector: the universe file's (by its ticker, or
      the company's universe ticker: BNY reads BK's XLF), else `sectors` (company -> ETF, ingest/sp500/sectors.csv).
      A member without one is listed in `no_sector` (the caller holds it back: the sector cap must bind for it).

    The map is a pure function of the store's keys, the membership and the view's last session, so the same ticker
    names the same column every evening (a held name is found again the next session). Returns {"ticker_key":
    {ticker: key}, "kept": {key: why}, "no_sector": [tickers or keys]}."""
    cols = [int(j) for j in np.asarray(data.stocks, dtype=int)]
    last = data.dates[-1].astype(object)
    if data.member is None:
        raise ValueError("the full-index live universe (#849) needs the point-in-time membership mask")
    taken = set(data.symbols)
    ticker_key: dict[str, str] = {}
    kept: dict[str, str] = {}
    company: dict[int, str] = {}
    for j in cols:
        key = data.symbols[j]
        c = ms.company_of_store_key(key, last)
        if c is not None:
            company[j] = c
        if is_ticker(key):
            continue
        if c is None:
            kept[key] = "denotes no index member"
            continue
        member, alive = bool(data.member[-1, j]), math.isfinite(float(data.raw_c[-1, j]))
        if not (member or alive):
            continue  # a delisted name: no ticker to send, nothing to hold
        t = ms.ticker_on(c, last)
        if t is None or not is_ticker(t):
            kept[key] = f"no ticker of {c} on {last}"
        elif t in taken:
            kept[key] = f"{t} names another column"
        else:
            ticker_key[t] = key
            taken.add(t)
            data.symbols[j] = t
            if key in data.sector:
                data.sector[t] = data.sector.pop(key)
            if key in data.dropped:
                data.dropped[t] = data.dropped.pop(key)
            if key in (doubt := data.notes.get("in_doubt") or {}):
                doubt[t] = doubt.pop(key)
    data._col = {s: j for j, s in enumerate(data.symbols)}
    no_sector: list[str] = []
    for j in cols:
        sym = data.symbols[j]
        if data.sector.get(sym):
            continue
        c = company.get(j)
        x = universe_sectors.get(sym) or (universe_sectors.get(ms.universe_ticker(c) or "") if c else None) \
            or (sectors.get(c) if c else None)
        if x:
            data.sector[sym] = str(x)
        elif bool(data.member[-1, j]):
            no_sector.append(sym)
    return {"ticker_key": ticker_key, "kept": kept, "no_sector": sorted(no_sector)}


def wide_boundary(data: DailyData, ms, sectors: Mapping[str, str], universe_sectors: Mapping[str, str]) -> dict:
    """#849: the full-index view's boundary, the one the live loader applies to the store's view (and the
    simulation to its own): `widen`, then `tickers_only` on what is left (a key no ticker was found for, a member
    without a sector). Changes `data` in place; sets `notes["live_universe"]` and `notes["ticker_key"]`."""
    wide = widen(data, ms, sectors, universe_sectors)
    info = tickers_only(data, wide["no_sector"])
    info.update(wide=True, mapped=len(wide["ticker_key"]), no_sector=list(wide["no_sector"]), kept=dict(wide["kept"]))
    data.notes["live_universe"] = info
    data.notes["ticker_key"] = dict(wide["ticker_key"])
    return info


def tickers_only(data: DailyData, hold_back: Sequence[str] = ()) -> dict:
    """Audit 3, E-1: take every stock column whose name is not a ticker (`protocol.is_ticker`) out of the live
    tradable set of this view, for every row: it is never a member here, so never ranked, bought or counted
    (`data.ok`). Such a name is a daily-store key (SYMBOL@ASOF): the venue knows no such asset, its quote request
    fails for every name in it, and nothing maps the key to its ticker yet. Changes `data` in place and returns
    {"not_mapped": the keys that were members at the last row (the current index members held back),
     "no_bar": the members left that have no bar of the last session (a series that stopped, as a ticker the
     company no longer uses: never bought either, and said so)}."""
    cols = [int(j) for j in np.asarray(data.stocks, dtype=int)]
    keys = [j for j in cols if not is_ticker(data.symbols[j])]
    held = set(hold_back)
    extra = [j for j in cols if data.symbols[j] in held and j not in keys]  # #849: a member without a sector
    not_mapped: list[str] = []
    if keys or extra:
        if data.member is None:  # mode "today": every stock of the file is a member
            data.member = np.ones(data.raw_c.shape, dtype=bool)
        not_mapped = sorted(data.symbols[j] for j in keys if bool(data.member[-1, j]))
        data.member[:, keys + extra] = False
        data.ok[:, keys + extra] = False
    no_bar = sorted(data.symbols[j] for j in cols if (data.member is None or bool(data.member[-1, j]))
                    and not math.isfinite(float(data.raw_c[-1, j])))
    return {"not_mapped": not_mapped, "no_bar": no_bar}


def universe_counts(data: DailyData) -> dict:
    """The live view's universe at its last row, in numbers (the `multi_day_not_tradable` event and
    ingest/pit_store_check): `tradable` (a member, a bar of the session, price and liquidity, a ticker, not dropped
    by the integrity gate), `members` (index members that session, the ones held back included), `not_mapped` and
    `no_bar` (`tickers_only`)."""
    cols = np.asarray(data.stocks, dtype=int)
    info = data.notes.get("live_universe") or {}
    not_mapped, no_bar = list(info.get("not_mapped") or []), list(info.get("no_bar") or [])
    no_sector = list(info.get("no_sector") or [])  # #849: members of the wide view held back for want of a sector
    dropped = {data.col(x) for x in data.dropped if x in data._col}
    member = data.member[-1, cols] if data.member is not None else np.ones(len(cols), dtype=bool)
    tradable = [j for j in cols[data.ok[-1, cols]].tolist() if j not in dropped]
    return {"stocks": len(cols), "members": int(member.sum()) + len(not_mapped) + len(no_sector),
            "tradable": len(tradable), "not_mapped": not_mapped, "no_bar": no_bar, "no_sector": no_sector,
            "wide": bool(info.get("wide"))}


def decision_universe(data: DailyData) -> dict:
    """#874 (audit 3 D-19): the size of the view a decision ranked, journalled with it (`md_decision.universe`), so
    a Gate C replay of the session can use the universe the engine had: `stocks` (columns), `members` and
    `tradable` of `universe_counts`. Never raises: a view it cannot count is recorded as such."""
    try:
        u = universe_counts(data)
    except Exception as e:  # noqa: BLE001 - a count must never stop a decision
        return {"error": type(e).__name__}
    out = {k: int(u[k]) for k in ("stocks", "members", "tradable")}
    if asof := (getattr(data, "notes", None) or {}).get("membership_asof"):  # D4-7: the rows in force that day
        out["membership_asof"] = str(asof)
    if u.get("wide"):  # #849: a decision on the full-index view says so
        out["universe"] = FULL_INDEX
    return out


def store_state(root: Path, market: str = "SPY") -> dict:
    """`--check`: where the daily store is and the last session it holds."""
    from kaibot.ingest.daily_store import DailyStore

    try:
        b = DailyStore(Path(root) / "daily").bars(market)
        last = str(b["date"].iloc[-1])[:10] if len(b) else None
    except Exception as e:
        return {"path": str(Path(root) / "daily"), "last_session": None, "error": type(e).__name__}
    return {"path": str(Path(root) / "daily"), "last_session": last}
