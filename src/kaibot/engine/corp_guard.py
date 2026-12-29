"""Live-safety exclusion for the multi-day path (Product, 16 Nov 2026; issue #266; trend_momentum.md Amendment 6):
no BUY, and no add to a holding, of a stock with an announced split, reverse split, spin-off, merger or symbol
change whose ex or effective date falls within the next GUARD_SESSIONS sessions. The engine does not yet carry a
held position through these actions safely (the written answer on #266), so it does not walk into one.

Read from Alpaca's corporate-actions endpoint (GET /v1/corporate-actions on the free market-data API; the same
endpoint the daily store and the ex-date dividends read. The older /v2/corporate_actions/announcements of the
trading API is deprecated). Cached per decision evening and symbol: each symbol is asked once per evening. A failed
read is not cached: the read at the send step is the one that counts, and if it fails no stock is bought that
session (fail closed) and the heartbeat says why. Held stocks are never sold because of this guard; a held stock
with an announced action gets a plain heartbeat note instead.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from kaibot.broker.protocol import is_ticker
from kaibot.common.stock_dividends import stock_dividend_ratio

CA_PATH = "/v1/corporate-actions"
GUARD_SESSIONS = 35
# QA-Ops (#271): the window's end is the 35th NYSE session after the fill session on the exchange calendar, and never
# earlier than 37 weekdays on. (Weekdays alone fell one session short over Thanksgiving, Christmas and New Year: from
# Wed 18 Nov 2026, 37 weekdays reach 8 Jan 2027, only 34 sessions on.)
WINDOW_WEEKDAYS = GUARD_SESSIONS + 2
READ_DEADLINE_S = 25.0  # QA-Ops (#271): the whole read, every chunk and page; past it: a failed read (no buys)
CHUNK = 50  # symbols per request (as the daily store's fetch)
MAX_PAGES = 10

# Alpaca's request type -> (response list, the plain name, the fields naming the stock(s) it concerns, the date
# fields in order of preference). Field names as engine/dividends.py and ingest/daily_bars.py read them, plus the
# merger fields of Alpaca's corporate-actions reference (acquirer_symbol, acquiree_symbol, effective_date).
TYPES: dict[str, tuple[str, str, tuple[str, ...], tuple[str, ...]]] = {
    "forward_split": ("forward_splits", "split", ("symbol",), ("ex_date", "process_date")),
    "reverse_split": ("reverse_splits", "reverse split", ("symbol",), ("ex_date", "process_date")),
    # #1528 (audit 6, D6-7): a stock dividend changes the share count like a split
    "stock_dividend": ("stock_dividends", "stock dividend", ("symbol",), ("ex_date", "process_date")),
    "unit_split": ("unit_splits", "unit split", ("old_symbol", "symbol"), ("ex_date", "effective_date",
                                                                          "process_date")),
    "spin_off": ("spin_offs", "spin-off", ("source_symbol", "symbol"), ("ex_date", "process_date")),
    "cash_merger": ("cash_mergers", "cash merger", ("acquiree_symbol",), ("effective_date", "ex_date",
                                                                        "process_date")),
    "stock_merger": ("stock_mergers", "stock merger", ("acquiree_symbol",), ("effective_date", "ex_date",
                                                                           "process_date")),
    "stock_and_cash_merger": ("stock_and_cash_mergers", "merger", ("acquiree_symbol",),
                              ("effective_date", "ex_date", "process_date")),
    "name_change": ("name_changes", "symbol change", ("old_symbol",), ("process_date", "effective_date",
                                                                      "ex_date")),
}
LISTS = {v[0]: k for k, v in TYPES.items()}


@dataclass(frozen=True)
class Announced:
    symbol: str
    action: str  # plain name: "split", "reverse split", "spin-off", "cash merger", "symbol change", ...
    on: str  # the ex or effective date, YYYY-MM-DD

    @property
    def when(self) -> str:
        return self.on or "a date not given yet"

    def note(self) -> str:
        """The heartbeat's line for a held stock."""
        return f"{self.symbol}: {self.action} on {self.when} — the engine does not handle this yet, check before then"

    def skip_text(self) -> str:
        """What Activity shows for a skipped buy."""
        return f"skipped: corporate action on {self.when}"


def parse(payload: dict) -> list[Announced]:
    """Alpaca's GET /v1/corporate-actions answer -> the announced actions this guard cares about (others ignored;
    a row without a symbol or a date is ignored too: it cannot be placed)."""
    out = []
    # QA-Ops (#271): an answer that is not Alpaca's shape is a failed read (no buys), never "nothing announced"
    if not isinstance(payload, dict) or "corporate_actions" not in payload:
        raise ValueError(f"unexpected corporate-actions answer ({type(payload).__name__} without corporate_actions)")
    block = payload["corporate_actions"] if payload["corporate_actions"] is not None else {}
    if not isinstance(block, dict):
        raise ValueError(f"unexpected corporate-actions answer ({type(block).__name__})")
    for name, rows in block.items():
        kind = LISTS.get(name)
        if kind is None or not isinstance(rows, list):
            continue
        _, plain, sym_fields, date_fields = TYPES[kind]
        for r in rows:
            if not isinstance(r, dict):
                continue
            on = next((str(r[f])[:10] for f in date_fields if r.get(f)), None)
            sym = next((str(r[f]).upper() for f in sym_fields if r.get(f)), None)
            if not sym:
                continue  # cannot be placed on a stock
            # QA-Ops (#271): a guarded action with no readable date is kept with an empty date (inside every
            # window): the stock is not bought, rather than bought into an action the engine cannot place in time
            out.append(Announced(sym, plain, on if on and len(on) == 10 and on[4] == "-" else ""))
    return out


def window(session: date) -> tuple[date, date]:
    """The dates that count for a buy at the close of `session`: from the session itself (an action going ex at
    its open is already in the venue's share count, but not in the evening's prices) to GUARD_SESSIONS sessions
    later."""
    end = np.busday_offset(np.datetime64(session, "D"), WINDOW_WEEKDAYS, roll="forward").astype(object)
    try:
        from kaibot.ingest import nyse_sessions

        after = [d for d in nyse_sessions.sessions(session, session + timedelta(days=GUARD_SESSIONS * 2 + 30))
                 if d > session]
        if len(after) >= GUARD_SESSIONS:
            end = max(end, after[GUARD_SESSIONS - 1])
    except Exception:  # the calendar is a refinement only: the weekday end still stands
        pass
    return session, end


class CorporateActionGuard:
    """`lookup(evening, session, symbols)` -> ({symbol: Announced}, None) for the symbols with an announced action
    in `window(session)`, or ({}, why) when the read failed. `get(path, params)`: Alpaca's market-data GET (an
    `AlpacaData`'s `_d`, or any callable with that shape: a fake feed in tests)."""

    def __init__(self, data=None, *, get: Callable[[str, dict], dict] | None = None,
                 deadline_s: float = READ_DEADLINE_S, clock: Callable[[], float] = time.monotonic) -> None:
        self.get = get or getattr(data, "get", None) or data._d
        self.deadline_s, self.clock = deadline_s, clock
        self._cache: dict[date, dict[str, Announced | None]] = {}  # one decision evening at a time

    def lookup(self, evening: date, session: date, symbols: Iterable[str]) -> tuple[dict[str, Announced],
                                                                                     str | None]:
        # audit 3, E-1: only tickers are asked for. A name that is not one (a daily-store key such as
        # `APP@2026-11-05`) has no announced action to find: Alpaca ignores it without a word, so asking for it
        # would look like "nothing announced". Such a name is never bought (the live path refuses the target).
        syms = sorted({str(s).upper() for s in symbols if s and is_ticker(str(s).upper())})
        if evening not in self._cache:
            self._cache = {evening: {}}
        seen = self._cache[evening]
        missing = [s for s in syms if s not in seen]
        if missing:
            try:
                got = self._read(missing, *window(session))
            except Exception as e:  # any failure: nothing is cached, the caller buys nothing
                return {}, f"Alpaca's corporate-actions read failed ({type(e).__name__}: {str(e)[:120]})"
            for s in missing:
                seen[s] = None
            for a in sorted(got, key=lambda a: a.on):
                if a.symbol in seen and seen[a.symbol] is None:
                    seen[a.symbol] = a
        return {s: seen[s] for s in syms if seen.get(s) is not None}, None

    def known(self, evening: date, symbols: Iterable[str]) -> dict[str, Announced]:
        """What the cache already holds for this evening (no read): the heartbeat's notes."""
        seen = self._cache.get(evening) or {}
        return {s: seen[s] for s in (str(x).upper() for x in symbols) if seen.get(s) is not None}

    def _read(self, symbols: Sequence[str], start: date, end: date) -> list[Announced]:
        out: list[Announced] = []
        stop = self.clock() + self.deadline_s
        for i in range(0, len(symbols), CHUNK):
            part = symbols[i:i + CHUNK]
            token = None
            for _ in range(MAX_PAGES):
                p = {"symbols": ",".join(part), "types": ",".join(TYPES), "start": str(start),
                     "end": str(end), "limit": 1000}
                if token:
                    p["page_token"] = token
                if self.clock() > stop:
                    raise TimeoutError(f"the corporate-actions read took longer than {self.deadline_s:g} s")
                d = self.get(CA_PATH, p)
                out += [a for a in parse(d) if not a.on or str(start) <= a.on <= str(end)]
                token = (d or {}).get("next_page_token")
                if not token:
                    break
            else:
                raise ValueError(f"the corporate actions did not end after {MAX_PAGES} pages")
        return out



# ---------------------------------------------------------------- #266: actions to adopt on held positions
@dataclass(frozen=True)
class Link:
    """A spin-off (parent -> new symbol, `ratio` new shares per parent share when Alpaca gives the rates) or a
    symbol change (old -> new) that went ex recently: the sourced record the engine adopts a venue change by."""

    kind: str  # "spin_off" | "symbol_change" | "cash_merger" (`ratio`: cash per share, `new_symbol` empty)
    # | "stock_merger" (#856: `new_symbol` the acquirer, `ratio` its shares per share of the acquired company)
    # | "split" (audit 3, #822: a forward or reverse split, `ratio` new shares per old share, `new_symbol` empty)
    # | "stock_and_cash_merger" / "unit_split" (#1593 E46-9: read so they can be said, never booked; `new_symbol` the
    # acquirer or the unit's new symbol, `ratio` its shares per old share)
    symbol: str  # the parent, or the old symbol
    new_symbol: str
    on: str
    ratio: float | None = None
    ref: str = ""
    paid: str = ""  # the process date when it comes after `on`: the day the shares arrive (R17-QA-1, R18-ENGINE-1)


def _rate(r: dict, k: str) -> float | None:
    try:
        x = float(r.get(k))
    except (TypeError, ValueError):
        return None
    return x if x > 0 else None


def _paid(r: dict, on: str) -> str:
    """R18-ENGINE-1: Alpaca's process date when it comes after the action's date `on` (LEN to MRP: ex 21 Jan 2025,
    processed 7 Feb), else ""."""
    paid = str(r.get("process_date") or "")[:10]
    return paid if len(paid) == 10 and paid > on else ""


def parse_links(payload: dict) -> list[Link]:
    out = []
    block = (payload or {}).get("corporate_actions") or {}
    for r in block.get("spin_offs") or []:
        src, new = r.get("source_symbol") or r.get("symbol"), r.get("new_symbol")
        on = str(r.get("ex_date") or r.get("process_date") or "")[:10]
        if src and new and len(on) == 10:
            nr, sr = _rate(r, "new_rate"), _rate(r, "source_rate")
            out.append(Link("spin_off", str(src).upper(), str(new).upper(), on, nr / sr if nr and sr else None,
                            f"alpaca-ca:{r.get('id') or f'{src}:{new}:{on}'}", _paid(r, on)))
    for r in block.get("cash_mergers") or []:
        sym, rate = r.get("acquiree_symbol"), _rate(r, "rate")
        on = str(r.get("effective_date") or r.get("ex_date") or r.get("process_date") or "")[:10]
        if sym and rate and len(on) == 10:  # `ratio` here: the cash paid per share
            out.append(Link("cash_merger", str(sym).upper(), "", on, rate,
                            f"alpaca-ca:{r.get('id') or f'{sym}:cash:{on}'}", _paid(r, on)))
    for r in block.get("stock_mergers") or []:  # #856 (audit 3 E-9): a merger paid in the acquirer's shares only
        old, new = r.get("acquiree_symbol"), r.get("acquirer_symbol")
        on = str(r.get("effective_date") or r.get("ex_date") or r.get("process_date") or "")[:10]
        ar, er = _rate(r, "acquirer_rate"), _rate(r, "acquiree_rate")
        if old and new and old != new and len(on) == 10:
            out.append(Link("stock_merger", str(old).upper(), str(new).upper(), on, ar / er if ar and er else None,
                            f"alpaca-ca:{r.get('id') or f'{old}:{new}:{on}'}", _paid(r, on)))
    # audit 3 (#822, #831): the announced split ratio, new shares per old share (Alpaca's `new_rate` / `old_rate`,
    # both required in its schema): the ratio the ledger books, never one inferred from share counts
    for name in ("forward_splits", "reverse_splits"):
        for r in block.get(name) or []:
            sym, nr, orate = r.get("symbol"), _rate(r, "new_rate"), _rate(r, "old_rate")
            on = str(r.get("ex_date") or r.get("process_date") or "")[:10]
            if sym and nr and orate and len(on) == 10:
                out.append(Link("split", str(sym).upper(), "", on, nr / orate,
                                f"alpaca-ca:{r.get('id') or f'{sym}:split:{on}'}", _paid(r, on)))
    # #1528 (audit 6, D6-7): a stock dividend is booked as a split of its ratio (`stock_dividend_ratio`, as the
    # daily store reads it), so its SPLIT row has a record to be booked by. Without a usable one: no record
    for r in block.get("stock_dividends") or []:
        sym, ratio = r.get("symbol"), stock_dividend_ratio(r)
        on = str(r.get("ex_date") or r.get("process_date") or "")[:10]
        if sym and ratio and len(on) == 10:
            out.append(Link("split", str(sym).upper(), "", on, ratio,
                            f"alpaca-ca:{r.get('id') or f'{sym}:stock_dividend:{on}'}", _paid(r, on)))
    # #1593 (audit 6, E46-9): read so a venue that applies one is said ("not adopted"); the engine books neither
    for r in block.get("stock_and_cash_mergers") or []:
        old, new = r.get("acquiree_symbol"), r.get("acquirer_symbol")
        on = str(r.get("effective_date") or r.get("process_date") or "")[:10]
        ar, er = _rate(r, "acquirer_rate"), _rate(r, "acquiree_rate")
        if old and new and len(on) == 10:
            out.append(Link("stock_and_cash_merger", str(old).upper(), str(new).upper(), on,
                            ar / er if ar and er else None, f"alpaca-ca:{r.get('id') or f'{old}:{new}:sc:{on}'}",
                            _paid(r, on)))
    for r in block.get("unit_splits") or []:
        old, new = r.get("old_symbol"), r.get("new_symbol")
        on = str(r.get("effective_date") or r.get("process_date") or "")[:10]
        nr, orate = _rate(r, "new_rate"), _rate(r, "old_rate")
        if old and new and len(on) == 10:
            out.append(Link("unit_split", str(old).upper(), str(new).upper(), on,
                            nr / orate if nr and orate else None, f"alpaca-ca:{r.get('id') or f'{old}:{new}:u:{on}'}",
                            _paid(r, on)))
    for r in block.get("name_changes") or []:
        old, new = r.get("old_symbol"), r.get("new_symbol")
        on = str(r.get("process_date") or r.get("ex_date") or "")[:10]
        if old and new and old != new and len(on) == 10:
            out.append(Link("symbol_change", str(old).upper(), str(new).upper(), on, None,
                            f"alpaca-ca:{r.get('id') or f'{old}:{new}:{on}'}"))
    return out


class RecentActions:
    """`(today, symbols) -> [Link]` that went ex, or whose shares arrived (R17-QA-1, R18-ENGINE-1: `paid`), from
    LOOKBACK_DAYS before today up to today, for these symbols
    (Alpaca GET /v1/corporate-actions, types spin_off, name_change, cash_merger, stock_merger and, audit 3 #822,
    forward_split and reverse_split: the announced ratio a split is booked at)."""

    TYPES = ("spin_off,name_change,cash_merger,stock_merger,forward_split,reverse_split,stock_dividend"  # D6-7
             ",stock_and_cash_merger,unit_split")  # #1593 E46-9: said, not booked

    LOOKBACK_DAYS = 10
    REPORTED_DAYS = 60  # R18-ENGINE-1: as far back as the store's table (daily_engine.StoreActions) goes

    def __init__(self, data=None, *, get: Callable[[str, dict], dict] | None = None) -> None:
        self.get = get or getattr(data, "get", None) or data._d

    def reported(self, today: date, symbols: Sequence[str]) -> list[Link]:
        """R18-ENGINE-1: the same, REPORTED_DAYS back: for the stocks whose action the engine reported as not applied,
        because Alpaca support may apply it weeks later."""
        return self(today, symbols, self.REPORTED_DAYS)

    def __call__(self, today: date, symbols: Sequence[str], days: int = LOOKBACK_DAYS) -> list[Link]:
        syms = sorted({str(s).upper() for s in symbols if s and is_ticker(str(s).upper())})  # audit 3, E-1
        if not syms:
            return []
        start = np.datetime64(today, "D") - np.timedelta64(days, "D")
        p = {"symbols": ",".join(syms), "types": self.TYPES, "start": str(start),
             "end": str(today), "limit": 1000}
        return [x for x in parse_links(self.get(CA_PATH, p))
                if any(str(start) <= d <= str(today) for d in (x.on, x.paid) if d)]


# #1204 (audit 4, E-12): the store's action types -> the Link kind the unapplied check reads them as
