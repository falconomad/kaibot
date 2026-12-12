"""Point-in-time S&P 500 membership, 2016 -> today (story S83, issue #123, audit E3).

Live data too (audit 3, D-18): the live engine's daily view (engine/daily_report.load_store) reads this membership
every evening, so an edit of its committed data is a live-trading change (docs/ops/pit_universe.md).

Why: the research universe (config/universe_history.yaml) is today's 288 large caps applied back to 2016, which flatters
any rule that buys strength. This module answers "which companies were in the S&P 500 on day T", including the ones
that were later removed, acquired or went bust, and names the bar-store key (story S84, #124) of each of them.

Committed data (src/kaibot/ingest/sp500/, all small):
  changes.csv     the dated change log: the first row is the full list on the first session of 2016, every later row
                  the tickers added and removed with effect from that date (point-in-time tickers, as listed then)
  ticker_map.csv  which company a ticker denotes on a date (renames, reused tickers, two fixes of the source)
  supplement.csv  changes after the last date of the upstream file, from S&P Dow Jones Indices releases
  outcomes.csv    known ends of listed life (bank failures, takeovers) for the hole policy

Sources: the public GitHub file fja05680/sp500 "S&P 500 Historical Components & Changes (Updated).csv" (Andreas
Clenow's list 1996-2019, then updated from Wikipedia's change table), plus supplement.csv.
`scripts/fetch_sp500_history.py --update` rebuilds changes.csv from the upstream file; the method and its limits
are in docs/ops/pit_universe.md.

Names used here:
  ticker      a symbol as listed in the index on a date (FB in 2018, META in 2023)
  company     one listed company over time: today's ticker (META), or TICKER#YEAR when its ticker was later reused by
              another company (DOW#2017 is Dow Chemical; DOW is Dow Inc., spun off in 2019)
  key         the column / file name of the company in the daily bar store: today's research-universe ticker for the
              288 names, else SYMBOL@ASOF (the ticker requested as of a date inside its membership; #124's contract)

Who names a key (#846, audit 3 findings D-5 and D-6): the store. A SYMBOL@ASOF key is written once, by the first
fetch of the company, and from then on it IS the company's key: the fetch lists its keys in a manifest
(`<data>/daily/keys.csv`, `ingest/daily_bars`), `Membership.load(store=...)` / `attach()` read it, and `keys()`,
`request()` and `key_map()` answer with the store's own key. Nothing here recomputes a stored key: not from today's
date, not from a constant in this file, not when the company is renamed or leaves the index. Only a company the
store has no key for gets a proposal (`request`), a pure function of the change log. And a row of the change log
dated after `today` is not in force yet: it changes nothing until its date.
"""

from __future__ import annotations

import bisect
import csv
import io
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

PKG = Path(__file__).with_name("sp500")
CHANGES = PKG / "changes.csv"
TICKER_MAP = PKG / "ticker_map.csv"
SUPPLEMENT = PKG / "supplement.csv"
OUTCOMES = PKG / "outcomes.csv"
JOINS = PKG / "joins.csv"  # #851 (D-8): a renamed company's key joined with its old ticker's key before the rename
SECTORS = PKG / "sectors.csv"  # #849 (audit 3, D-10): the sector of each current member the universe file does not list
ROOT = Path(__file__).resolve().parents[3]
UNIVERSE = ROOT / "config" / "universe_history.yaml"

START = date(2016, 1, 1)  # Alpaca's history (and #124's store) begins in 2016
SOURCE_URL = ("https://raw.githubusercontent.com/fja05680/sp500/master/"
              "S%26P%20500%20Historical%20Components%20%26%20Changes%20(Updated).csv")
SOURCE_NAME = "fja05680/sp500"
FILE_HEADER = ["symbol", "asof_date"]  # the --symbols-file contract with S84 (#124): do not change
# A second share class of a company already in the list: the index holds both, the research universe one (the more
# liquid class). Dropping them keeps one column, one position and one vote per company.
SECONDARY_CLASSES = {"GOOG": "GOOGL", "FOX": "FOXA", "NWS": "NWSA", "UA": "UAA", "DISCK": "DISCA"}
ASOF_LAG_DAYS = 7  # the as-of date sits this far before the last membership day (inside the spell, before delisting)
# The day the Mac's daily store got its SYMBOL@ASOF keys (#124's fetch). A current member has no last membership day,
# so the key a FIRST fetch proposes for it is asked as of ASOF_LAG_DAYS before this day (or the day its last ticker
# began, if later): never as of today (#812: built from today, 225 current members outside the 288 silently left the
# point-in-time view after 12 Nov 2026). #846: this date decides nothing the store already holds. A key in the store
# stays the company's key whatever this says (moving it used to rename 225 keys and stop every decision), and a
# store built from nothing on another machine gets the same keys as the Mac's.
STORE_DAY = date(2026, 11, 12)
DEFAULT_TERMINAL_RETURN = -0.30  # hole policy: a held company whose bars stop, without a known outcome
# #845 (audit 3, D-3): a key whose last bar is more than this many days before the day a view needs has ended (the
# ticker was retired: BK on 2026-05-20, now BNY). The same span as daily_bars.DEAD_AFTER_DAYS: a night's refresh
# that reached one key of a company and not yet the other never moves the company to another column.
KEY_DEAD_DAYS = 10


def _rows(path: Path) -> list[dict[str, str]]:
    with Path(path).open(newline="") as fh:
        lines = [ln for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]
    return list(csv.DictReader(lines))


def _tickers(s: str) -> tuple[str, ...]:
    return tuple(t.strip().upper() for t in (s or "").split(",") if t.strip())


# ---------------------------------------------------------------- the change log


@dataclass(frozen=True)
class Change:
    """Index change in effect from `date` (before that day's open). The first change of a log is the base list."""

    date: date
    added: tuple[str, ...]
    removed: tuple[str, ...] = ()
    source: str = SOURCE_NAME


def parse_source(text: str) -> list[tuple[date, frozenset[str]]]:
    """The upstream CSV (`date,tickers`: the full list on each date it changed) -> sorted (date, tickers)."""
    out: dict[date, frozenset[str]] = {}
    for r in csv.DictReader(io.StringIO(text)):
        out[date.fromisoformat(r["date"].strip())] = frozenset(_tickers(r["tickers"]))
    if not out:
        raise ValueError("no rows in the source file")
    return sorted(out.items())


def change_log(snapshots: Sequence[tuple[date, frozenset[str]]], start: date = START) -> list[Change]:
    """Full lists by date -> base list on the first date >= start, then one Change per date the list changed."""
    i = next((k for k, (d, _) in enumerate(snapshots) if d >= start), None)
    if i is None:
        raise ValueError(f"the source has no list on or after {start}")
    d0, cur = snapshots[i]
    if i > 0 and snapshots[i - 1][1] != cur:  # the list in force on `start` is the one before the first change
        d0, cur = start, snapshots[i - 1][1]
        i -= 1
    log = [Change(d0, tuple(sorted(cur)))]
    for d, s in snapshots[i + 1:]:
        if s != cur:
            log.append(Change(d, tuple(sorted(s - cur)), tuple(sorted(cur - s))))
            cur = s
    return log


def read_supplement(path: Path = SUPPLEMENT) -> list[Change]:
    return [Change(date.fromisoformat(r["date"]), _tickers(r["added"]), _tickers(r["removed"]), r["source"].strip())
            for r in _rows(path)]


def merge_supplement(log: Sequence[Change], supplement: Iterable[Change]) -> tuple[list[Change], list[Change]]:
    """Append the supplement rows dated after the log's last change. Returns (merged log, rows skipped as covered).

    Each appended row is checked: what it removes must be in the list, what it adds must not be."""
    out = list(log)
    cur = members_after(out)
    skipped: list[Change] = []
    for ch in sorted(supplement, key=lambda c: c.date):
        if ch.date <= out[-1].date:
            skipped.append(ch)
            continue
        bad = [t for t in ch.removed if t not in cur] + [t for t in ch.added if t in cur]
        if bad:
            raise ValueError(f"supplement {ch.date}: {', '.join(bad)} do not fit the list in force before it")
        cur = (cur - set(ch.removed)) | set(ch.added)
        out.append(ch)
    return out, skipped


def members_after(log: Sequence[Change]) -> set[str]:
    cur: set[str] = set()
    for ch in log:
        cur = (cur - set(ch.removed)) | set(ch.added)
    return cur


def write_changes(log: Sequence[Change], path: Path = CHANGES) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    with tmp.open("w", newline="") as fh:
        fh.write("# S&P 500 membership changes (story S83, #123). Row 1: the full list in force on that date. Later\n"
                 "# rows: tickers added / removed with effect from that date (before the open). Point-in-time\n"
                 "# tickers; see ticker_map.csv for renames. Rebuild: scripts/fetch_sp500_history.py --update\n")
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["date", "added", "removed", "source"])
        for ch in log:
            w.writerow([ch.date.isoformat(), ",".join(ch.added), ",".join(ch.removed), ch.source])
    tmp.replace(p)


def read_changes(path: Path = CHANGES) -> list[Change]:
    log = [Change(date.fromisoformat(r["date"]), _tickers(r["added"]), _tickers(r["removed"]), r["source"].strip())
           for r in _rows(path)]
    if not log:
        raise ValueError(f"{path}: empty change log")
    if any(b.date <= a.date for a, b in zip(log, log[1:], strict=False)):
        raise ValueError(f"{path}: dates must increase")
    return log


# ---------------------------------------------------------------- tickers -> companies


@dataclass(frozen=True)
class Alias:
    ticker: str
    until: date
    company: str
    kind: str = "rename"
    note: str = ""


def read_ticker_map(path: Path = TICKER_MAP) -> dict[str, list[Alias]]:
    out: dict[str, list[Alias]] = {}
    for r in _rows(path):
        a = Alias(r["ticker"].strip().upper(), date.fromisoformat(r["until"]), r["company"].strip().upper(),
                  r.get("kind", "").strip(), r.get("note", "").strip())
        out.setdefault(a.ticker, []).append(a)
    for v in out.values():
        v.sort(key=lambda a: a.until)
    return out


DERIVED_OUTCOMES = "outcomes_from_actions.csv"  # #1240: under the daily store, written by scripts/fetch_daily.py
DERIVED_COLUMNS = ["company", "key", "terminal_return", "outcome", "source"]


def _default_store() -> Path:
    from kaibot.common import switches

    return Path(switches.get("KAIBOT_DAILY_DATA") or ROOT / "data") / "daily"


def read_outcomes(path: Path = OUTCOMES, store: Path | None = None) -> dict[str, tuple[float, str]]:
    """Known ends of listed life: company -> (terminal return, outcome). #1240 (audit 4, D4-6): the outcomes the
    fetch derived from Alpaca's merger and removal actions (`<store>/outcomes_from_actions.csv`; store: the daily
    store the engine reads, KAIBOT_DAILY_DATA) are read too; a row of the hand-kept file always wins."""
    out: dict[str, tuple[float, str]] = {}
    derived = Path(store if store is not None else _default_store()) / DERIVED_OUTCOMES
    if derived.is_file():
        for r in _rows(derived):
            try:
                out[r["company"].strip().upper()] = (float(r["terminal_return"]), r["outcome"].strip())
            except (KeyError, TypeError, ValueError):
                continue
    out |= {r["company"].strip().upper(): (float(r["terminal_return"]), r["outcome"].strip()) for r in _rows(path)}
    return out


def derive_outcomes(m: Membership, store: Path, now=None) -> list[dict]:
    """#1240: `daily_bars.end_outcomes` by company: each ended key with a merger or removal action that denotes an
    index company (`company_of_store_key` at its last bar). Rows: DERIVED_COLUMNS."""
    from kaibot.ingest.daily_bars import end_outcomes

    rows = []
    for o in end_outcomes(store, now):
        c = m.company_of_store_key(o["key"], date.fromisoformat(o["last_bar"]))
        if c is None:
            continue
        rows.append({"company": c, "key": o["key"], "terminal_return": round(o["terminal_return"], 6),
                     "outcome": o["outcome"],
                     "source": f"Alpaca corporate actions: {o['type']} dated {o['date']}, last bar {o['last_bar']}"})
    return rows


def write_derived_outcomes(rows: Sequence[dict], path: Path) -> int:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".csv.tmp")
    with tmp.open("w", newline="") as fh:
        w = csv.DictWriter(fh, DERIVED_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(p)
    return len(rows)


def read_sectors(path: Path = SECTORS) -> dict[str, str]:
    """#849 (audit 3, D-10): company -> the ETF of its sector, for the current members the universe file does not
    list (sectors.csv). The universe file stays the sector of its own names."""
    return {r["company"].strip().upper(): r["sector"].strip() for r in _rows(path)}


def read_universe(path: Path = UNIVERSE) -> list[str]:
    """The 288 stocks of config/universe_history.yaml (no ETFs, no SPY)."""
    import yaml

    cfg = yaml.safe_load(Path(path).read_text())
    return [str(s) for syms in cfg["sectors"].values() for s in syms]


@dataclass(frozen=True)
class TickerPeriod:
    """#851: a ticker of one company and the days it denoted that company (None: open-ended)."""

    symbol: str
    first: date | None
    last: date | None

    def covers(self, d: date, slack_days: int = 0) -> bool:
        s = timedelta(days=slack_days)
        return (self.first is None or d >= self.first - s) and (self.last is None or d <= self.last + s)


@dataclass(frozen=True)
class Join:
    """#851 (D-8): for sessions <= `until` the store key `key` of `company` holds the bars of `old_key` (joins.csv)."""

    company: str
    key: str
    old_key: str
    until: date
    note: str = ""


def read_joins(path: Path = JOINS) -> list[Join]:
    """The rows of joins.csv ([] when the file is missing)."""
    if not Path(path).is_file():
        return []
    return [Join(r["company"].strip().upper(), r["key"].strip().upper(), r["old_key"].strip().upper(),
                 date.fromisoformat(r["until"].strip()), (r.get("note") or "").strip()) for r in _rows(path)]


class KeyMismatchError(ValueError):
    """A member's bar-store key is not among the columns although the store holds the company (#812)."""


@dataclass(frozen=True)
class Spell:
    """One continuous membership of a company: member on start <= d < end (end None: still a member)."""

    company: str
    start: date
    end: date | None
    tickers: tuple[str, ...]  # point-in-time tickers used during the spell, in order
    since: date | None = None  # the first day of its last ticker (None: the spell's start)

    def covers(self, d: date) -> bool:
        return self.start <= d and (self.end is None or d < self.end)

    @property
    def last_day(self) -> date | None:
        return None if self.end is None else self.end - timedelta(days=1)


@dataclass
class Membership:
    """Who was in the S&P 500 on each date from the first change of the log on.

    >>> m = Membership.load()
    >>> "SIVB" in m.companies_on(date(2022, 6, 30)), "SIVB" in m.companies_on(date(2023, 6, 30))
    (True, False)
    """

    changes: list[Change]
    aliases: dict[str, list[Alias]] = field(default_factory=dict)
    universe: Sequence[str] = ()  # today's research universe (288): their keys are plain tickers
    today: date | None = None  # the day this view of the log stands on: later rows are not in force yet (`pending`)
    store_day: date = STORE_DAY  # the as-of anchor of a current member's FIRST fetch (see STORE_DAY)

    def __post_init__(self) -> None:
        self.today = self.today or date.today()
        self._dates: list[date] = []
        self._lists: list[frozenset[str]] = []
        # #846 (D-6): a row entered before its effective date is ignored until that date. Before, an announced
        # removal made the member's key drift every day and stop every decision until the date came
        self.pending: list[Change] = [ch for ch in self.changes if ch.date > self.today]
        cur: set[str] = set()
        for ch in self.changes:
            if ch.date > self.today:
                continue
            cur = (cur - set(ch.removed)) | set(ch.added)
            self._dates.append(ch.date)
            self._lists.append(frozenset(cur))
        if not self._dates:
            raise ValueError(f"no row of the change log is in force on {self.today} (it begins "
                             f"{min(ch.date for ch in self.changes) if self.changes else 'nowhere'})")
        self._universe = set(self.universe)
        self.spells: dict[str, list[Spell]] = self._build_spells()
        self.stored: dict[str, list[str]] = {}  # company -> the SYMBOL@ASOF keys the store names for it (`attach`)

    @classmethod
    def load(cls, changes: Path = CHANGES, ticker_map: Path = TICKER_MAP, universe: Path | None = UNIVERSE,
             today: date | None = None, store_day: date = STORE_DAY, store: Path | None = None) -> Membership:
        """The committed membership. `store` (a data root holding `daily/`, or the daily store itself): the keys
        that store names are attached (`attach`), so every key answered is the store's own (#846)."""
        uni = read_universe(universe) if universe is not None and Path(universe).is_file() else []
        m = cls(read_changes(changes), read_ticker_map(ticker_map), uni, today, store_day)
        if store is not None:
            from kaibot.ingest.daily_bars import named_keys

            root = Path(store)
            m.attach(named_keys(root / "daily" if (root / "daily").is_dir() else root))
        return m

    # ------------------------------------------------------------ point-in-time lists

    @property
    def first(self) -> date:
        return self._dates[0]

    def _at(self, d: date) -> frozenset[str]:
        if d < self._dates[0]:
            raise ValueError(f"{d} is before the first list of the change log ({self._dates[0]})")
        return self._lists[bisect.bisect_right(self._dates, d) - 1]

    def members_on(self, d: date) -> set[str]:
        """Tickers in the index on `d` as listed then (both share classes where there are two; the source's
        duplicate listings of ticker_map.csv `dup` rows dropped)."""
        d = _day(d)
        lst = self._at(d)
        return {t for t in lst if not self._dup(t, d, lst)}

    def _dup(self, t: str, d: date, lst: frozenset[str]) -> bool:
        if not any(a.kind == "dup" and d <= a.until for a in self.aliases.get(t, ())):
            return False
        c = self.company_of(t, d)
        return any(o != t and self.company_of(o, d) == c for o in lst)

    def company_of(self, ticker: str, d: date) -> str:
        for a in self.aliases.get(ticker, ()):
            if d <= a.until:
                return a.company if a.company == ticker else self.company_of(a.company, a.until + timedelta(1))
        return ticker

    def companies_on(self, d: date) -> set[str]:
        """Companies in the index on `d` (company ids; one per company: second share classes dropped)."""
        d = _day(d)
        return {self.company_of(t, d) for t in self.members_on(d) if t not in SECONDARY_CLASSES}

    def _build_spells(self) -> dict[str, list[Spell]]:
        open_: dict[str, tuple[date, list[str], list[date]]] = {}  # company -> start, tickers, day the last began
        out: dict[str, list[Spell]] = {}
        for d, lst in zip(self._dates, self._lists, strict=True):
            now: dict[str, str] = {}
            for t in sorted(lst):
                if t not in SECONDARY_CLASSES and not self._dup(t, d, lst):
                    now.setdefault(self.company_of(t, d), t)
            for c in [c for c in open_ if c not in now]:
                s, ts, since = open_.pop(c)
                out.setdefault(c, []).append(Spell(c, s, d, tuple(ts), since[0]))
            for c, t in now.items():
                if c not in open_:
                    open_[c] = (d, [t], [d])
                elif open_[c][1][-1] != t:
                    open_[c][1].append(t)
                    open_[c][2][0] = d
        for c, (s, ts, since) in open_.items():
            out.setdefault(c, []).append(Spell(c, s, None, tuple(ts), since[0]))
        return dict(sorted(out.items()))

    def current(self) -> set[str]:
        return {c for c, sp in self.spells.items() if sp[-1].end is None}

    # ------------------------------------------------------------ bar-store keys

    def attach(self, store_keys: Iterable[str]) -> Membership:
        """#846: take the keys the daily store names (its manifest and files, `daily_bars.named_keys`, in that
        order). Every SYMBOL@ASOF key that denotes a company of this membership becomes that company's key, the
        first named first; plain keys and keys that denote nobody are left alone. Returns self."""
        self.stored = {}
        for k in store_keys:
            c = self.company_of_key(k)
            if c is not None and k not in self.stored.setdefault(c, []):
                self.stored[c].append(k)
        # #851: an old ticker's key of joins.csv only lends its bars to the company's key: never the one requested
        old = {j.old_key for j in read_joins()}
        for c, ks in self.stored.items():
            if any(k in old for k in ks):
                self.stored[c] = [k for k in ks if k not in old] + [k for k in ks if k in old]
        return self

    def company_of_key(self, key: str) -> str | None:
        """The company a SYMBOL@ASOF key denotes: the one that had the ticker on that date and was an index member
        then. None for a plain key, a malformed one, a ticker never in the index, or a date outside the company's
        spells. A key keeps denoting its company when the company is renamed or leaves the index afterwards."""
        sym, at, asof = key.partition("@")
        if not at:
            return None
        try:
            d = date.fromisoformat(asof)
        except ValueError:
            return None
        c = self.company_of(sym, d)
        return c if any(sp.covers(d) for sp in self.spells.get(c, ())) else None

    def ticker_periods(self, company: str) -> list[TickerPeriod]:
        """#851 (audit 3, D-9): the tickers a company was listed under, each with the days it denoted the company
        (first, last; None: open-ended), oldest first, from ticker_map.csv: ELV is ANTM through 2022-06-27 and ELV
        from 2022-06-28; META is FB through 2022-06-08 and META only from 2022-06-09 (before, META was an ETF's
        ticker); DOW (Dow Inc.) is DOW only after 2017-08-31 (before, Dow Chemical, DOW#2017). What the corporate
        actions are joined by: an action belongs to the company whose ticker its symbol was on its date."""
        own = [a for als in self.aliases.values() for a in als
               if a.kind != "dup" and self.company_of(a.ticker, a.until) == company]
        own.sort(key=lambda a: a.until)
        out: list[TickerPeriod] = []
        prev: date | None = None
        for a in own:
            out.append(TickerPeriod(a.ticker, None if prev is None else prev + timedelta(days=1), a.until))
            prev = a.until
        if "#" not in company:  # TICKER#YEAR: its ticker went to another company after its last alias
            # the ticker denotes this company only after every row that gives it to another (a reused ticker)
            before = [a.until for a in self.aliases.get(company, ()) if a.kind != "dup"]
            last = max([d for d in (prev, *before) if d is not None], default=None)
            out.append(TickerPeriod(company, None if last is None else last + timedelta(days=1), None))
        return out

    def ticker_on(self, company: str, d: date) -> str | None:
        """#849: the ticker that denoted `company` on day `d` (`ticker_periods`): what the venue knows the company by
        that day (SKYD from 2026-10-06, PSKY before; BNY from 2026-05-21, BK before). None when no period covers
        `d` (a company id TICKER#YEAR after its ticker went to another company)."""
        for p in self.ticker_periods(company):
            if p.covers(d):
                return p.symbol
        return None

    def company_of_store_key(self, key: str, last_bar: date | None = None) -> str | None:
        """The membership company a store key denotes: a SYMBOL@ASOF key by its date (`company_of_key`), a plain key
        as the company that had the ticker on the key's last bar (`last_bar`; None: today), when that company was in
        the index. None for a key of no member (SPY, the sector ETFs, a name never in the index)."""
        if "@" in key:
            return self.company_of_key(key)
        c = self.company_of(key, last_bar or self.today)
        return c if c in self.spells else None

    def joins(self, rows: Iterable[Join] | None = None) -> list[Join]:
        """#851 (D-8): the rows of joins.csv (or `rows`), each checked against this membership: `key` and `old_key`
        are SYMBOL@ASOF keys that both denote `company` (`company_of_key`), the old key's ticker is renamed to
        another ticker of the company by a `rename` row of ticker_map.csv ending on `until`, and the old key's as-of
        date lies on or before `until`. A row that fails raises ValueError naming it: nothing is joined on a guess."""
        out = []
        for j in read_joins() if rows is None else rows:
            old_sym, _, old_asof = j.old_key.partition("@")
            ok = (self.company_of_key(j.key) == j.company and self.company_of_key(j.old_key) == j.company
                  and any(a.kind == "rename" and a.until == j.until and self.company_of(a.ticker, a.until) == j.company
                          for a in self.aliases.get(old_sym, ()))
                  and date.fromisoformat(old_asof) <= j.until and j.key.partition("@")[0] != old_sym)
            if not ok:
                raise ValueError(f"joins.csv: {j.company} {j.key} <- {j.old_key} until {j.until} is not a rename of "
                                 "one company in the committed membership (ticker_map.csv)")
            out.append(j)
        return out

    def proposal(self, company: str) -> tuple[str, date]:
        """(symbol, as-of date) a FIRST fetch asks a company's bars under: its last ticker in the index, as of a
        date inside its last spell on which that ticker was its ticker. A company that left: ASOF_LAG_DAYS before
        its last membership day (so before any delisting). A current member: ASOF_LAG_DAYS before `store_day`, or
        the day its last ticker began, if later. A pure function of the change log in force: today's date is not
        read (#812, #846), so the proposal is the same on every run date."""
        sp = self.spells[company][-1]
        if sp.last_day is not None:
            return sp.tickers[-1], max(sp.start, START, sp.last_day - timedelta(days=ASOF_LAG_DAYS))
        return sp.tickers[-1], max(sp.start, START, sp.since or sp.start,
                                   self.store_day - timedelta(days=ASOF_LAG_DAYS))

    def request(self, company: str) -> tuple[str, date]:
        """(symbol, as-of date) to download a company's bars. #846: the store's own key when it has named one
        (`attach`), whatever happened to the company since (a rename, a removal, a new `store_day`): a member's key
        never changes once written, so nothing is fetched again under another name. Otherwise the `proposal`."""
        for k in self.stored.get(company, ()):
            sym, _, asof = k.partition("@")
            return sym, date.fromisoformat(asof)
        return self.proposal(company)

    def universe_ticker(self, company: str) -> str | None:
        """The research-universe (288) ticker of a company, if it is one of them."""
        if "#" in company:
            return None
        if company in self._universe:
            return company
        seen = [t for sp in self.spells.get(company, ()) for t in sp.tickers if t in self._universe]
        return seen[-1] if seen else None

    def keys(self, company: str) -> list[str]:
        """Bar-store keys for a company, preferred first: the 288 ticker (if any), then the SYMBOL@ASOF keys the
        store names for it (`attach`), or, when it names none, the key a first fetch would write (`proposal`)."""
        u = self.universe_ticker(company)
        dated = self.stored.get(company)
        if not dated:
            sym, asof = self.proposal(company)
            dated = [f"{sym}@{asof.isoformat()}"]
        return ([u] if u else []) + list(dated)

    def needs_request(self, company: str) -> bool:
        """Every company except a current member downloaded under the same ticker with today's universe."""
        u = self.universe_ticker(company)
        return not (u is not None and u == company and self.spells[company][-1].end is None)

    def former_members(self) -> list[tuple[str, date]]:
        """Lines of data/universe/former_members.csv: every company in the index since 2016 that #124 does not
        already download as one of today's 288 (former members, current members outside the 288, and renamed or
        departed 288 names as a second chance), as (symbol, asof_date), sorted."""
        return sorted(self.request(c) for c in self.spells if self.needs_request(c))

    def named_in(self, present: Iterable[str]) -> dict[str, list[str]]:
        """company -> the SYMBOL@ASOF keys among `present` that denote it, the earlier as-of first. How a store is
        read whose manifest was not attached (#846): its keys still name their companies by themselves."""
        out: dict[str, list[str]] = {}
        for k in sorted(k for k in present if "@" in k):
            c = self.company_of_key(k)
            if c is not None:
                out.setdefault(c, []).append(k)
        return out

    def candidates(self, company: str, present, named: Mapping[str, Sequence[str]] | None = None) -> list[str]:
        """A company's keys among `present`, preferred first: its 288 ticker, the keys the store named for it
        (`attach`), then any other SYMBOL@ASOF key in `present` that denotes it (`named`: `named_in(present)`,
        computed here when not given)."""
        named = self.named_in(present) if named is None else named
        keys = self.keys(company)
        keys += [k for k in named.get(company, ()) if k not in keys]
        return [k for k in keys if k in present]

    def choose_key(self, company: str, present: Iterable[str],
                   last_bar: Callable[[str], date | None] | None = None, end: date | None = None,
                   named: Mapping[str, Sequence[str]] | None = None) -> str | None:
        """The key a company's bars are read from: the first of its `candidates` in `present`.

        #845 (audit 3, D-3). The preference order alone took a retired ticker's dead file over the live one: BNY,
        MRSH and VMRK were read through the plain keys BK, MMC and EQR, whose bars stop in 2026, so they had no bar
        of the session, were never bought, and nothing said so; any later rename of a universe-file name would go
        stale the same way. With `last_bar` (key -> the date of its last stored bar, None when it has no bars) the
        choice looks at the bars: a key without bars gives way to one with bars, and a key whose series ended more
        than KEY_DEAD_DAYS before the last day the view needs gives way to a key that reaches further. That day is
        the earliest of the newest bar any of the company's keys holds, `end` (the view's last session, when given)
        and the company's last membership day. Among the keys left the preference order decides, so a view that
        ends while the retired key was still alive reads exactly what it read before (research windows to 2024),
        and keys a night apart never swap. The price of that: a retired ticker's file is given up KEY_DEAD_DAYS
        after its last bar, not the day after; until then the member has no bar and the store check names it."""
        present = present if isinstance(present, (set, frozenset, dict)) else set(present)
        keys = self.candidates(company, present, named)
        if len(keys) < 2 or last_bar is None:
            return keys[0] if keys else None
        last = {k: last_bar(k) for k in keys}
        have = [k for k in keys if last[k] is not None]
        if len(have) < 2:
            return have[0] if have else keys[0]
        need = max(last[k] for k in have)
        if end is not None:
            need = min(need, end)
        left = self.spells[company][-1].last_day
        if left is not None:
            need = min(need, left)
        alive = [k for k in have if last[k] >= need - timedelta(days=KEY_DEAD_DAYS)]
        return self._earliest_start(company, alive, getattr(last_bar, "first", None))

    def _earliest_start(self, company: str, alive: Sequence[str], first_bar: Callable[[str], date | None] | None,
                        ) -> str:
        """#851 (audit 3, D-8): the preferred key among `alive`, unless its bars begin more than HOLE_SLACK_DAYS
        after the company's first membership day (from 2016) and another live key of the company begins earlier:
        then the key whose bars begin first. A plain key is asked as of today, so for a company that was renamed
        or delisted it can hold only the newest ticker's bars (WBD from 2022-04, without Discovery's DISCA years)
        or another company's (CTRA: Contura Energy 2018-11..2021-02, then Coterra), while the key asked as of a
        date inside the company's life holds its whole history. The first bar of a stored series never moves, so
        keys a night apart never swap on this. `first_bar`: key -> its first stored bar (`store_last_bar(...)
        .first`); without it the preference order decides, as before."""
        if first_bar is None or len(alive) < 2:
            return alive[0]
        first = {k: first_bar(k) for k in alive}
        if first[alive[0]] is None:
            return alive[0]
        begin = max(self.spells[company][0].start, START)
        if first[alive[0]] <= begin + timedelta(days=HOLE_SLACK_DAYS):
            return alive[0]
        early = min((k for k in alive if first[k] is not None), key=lambda k: (first[k], alive.index(k)))
        return early if first[early] < first[alive[0]] - timedelta(days=HOLE_SLACK_DAYS) else alive[0]

    def choose_keys(self, present: Iterable[str], last_bar: Callable[[str], date | None] | None = None,
                    end: date | None = None) -> dict[str, str]:
        """company -> the key `choose_key` picks among `present`, for every company that has one."""
        present = present if isinstance(present, (set, frozenset, dict)) else set(present)
        named = self.named_in(present)
        out = {}
        for c in self.spells:
            k = self.choose_key(c, present, last_bar, end, named)
            if k is not None:
                out[c] = k
        return out

    def key_map(self, columns: Iterable[str], strict: bool = False, *,
                last_bar: Callable[[str], date | None] | None = None, end: date | None = None) -> dict[str, int]:
        """company -> column index in `columns` (DailyBars.symbols): the key `choose_key` picks among the columns
        (the first preferred key that is present; with `last_bar`, never a key whose series ended before the view's
        `end` needs it while another key of the company reaches further: #845).

        #846 (audit 3, D-5): the columns name their own companies. A SYMBOL@ASOF column is the key of the company
        that had the ticker on that date, whatever as-of date this module would propose today and whatever became
        of the company since. So a store whose keys were written on another day, a member that was renamed and a
        member that left the index all keep their column: before, each of them raised KeyMismatchError and no rule
        decided until the store was fetched again by hand. With `strict` (columns that are a whole store), every
        current member must have a key: KeyMismatchError names the ones without."""
        columns = list(columns)
        col = {s: j for j, s in enumerate(columns)}
        out = {c: col[k] for c, k in self.choose_keys(col, last_bar, end).items()}
        if strict:
            bad = [f"{c} (a first fetch asks {' or '.join(self.keys(c))})" for c in sorted(self.current())
                   if c not in out]
            if bad:
                raise KeyMismatchError(
                    f"{len(bad)} current S&P 500 members have no key in the daily store (run "
                    "./scripts/fetch_daily.sh; docs/ops/pit_universe.md): "
                    + "; ".join(bad[:10]) + (" ..." if len(bad) > 10 else ""))
        return out

    def without_key(self, companies: Iterable[str]) -> list[str]:
        """The current members that are not among `companies` (the ones a key map found a column for), sorted:
        members the view holds back because the store has no key of theirs (#844: said by name, never silently)."""
        have = set(companies)
        return sorted(c for c in self.current() if c not in have)

    def mask(self, dates: Sequence, columns: Sequence[str]) -> np.ndarray:
        """(sessions x columns) bool: True where the column's company was in the S&P 500 that session.

        Columns that are no member's key (ETFs, SPY, names never in the index) are all False. Dates before the first
        list of the log raise. This is the "members on T" half of the research universe; the liquidity filter on T
        stays with the harness."""
        import numpy as np

        days = [_day(d) for d in dates]
        out = np.zeros((len(days), len(columns)), dtype=bool)
        for c, j in self.key_map(columns).items():
            for sp in self.spells[c]:
                lo = bisect.bisect_left(days, sp.start)
                hi = len(days) if sp.end is None else bisect.bisect_left(days, sp.end)
                out[lo:hi, j] = True
        if days and days[0] < self.first:
            raise ValueError(f"{days[0]} is before the first list of the change log ({self.first})")
        return out

    # ------------------------------------------------------------ report numbers

    def yearly(self) -> list[dict]:
        """Per calendar year: companies at the start, at the end, distinct during, additions, removals."""
        years = range(self.first.year, self.today.year + 1)
        out = []
        for y in years:
            lo, hi = max(date(y, 1, 1), self.first), min(date(y, 12, 31), self.today)
            during = {c for c, sps in self.spells.items() for sp in sps
                      if sp.start <= hi and (sp.end is None or sp.end > lo)}
            adds = sum(1 for sps in self.spells.values() for sp in sps if lo < sp.start <= hi)
            rems = sum(1 for sps in self.spells.values() for sp in sps if sp.end is not None and lo < sp.end <= hi)
            out.append({"year": y, "start": len(self.companies_on(lo)), "end": len(self.companies_on(hi)),
                        "distinct": len(during), "added": adds, "removed": rems})
        return out


def action_periods(m: Membership, spans: Iterable) -> dict[str, list[TickerPeriod]]:
    """#851 (audit 3, D-9): store key -> the ticker periods of the company it denotes, for every key of the daily
    store (`daily_bars.store_spans`: key, last) that denotes an index member; what `daily_bars.sync_actions` joins
    the corporate actions by. A key of no member (SPY, the sector ETFs) is left out: joined by its ticker."""
    out: dict[str, list[TickerPeriod]] = {}
    for s in spans:
        c = m.company_of_store_key(s.key, s.last)
        if c is not None:
            out[s.key] = m.ticker_periods(c)
    return out


def terminal_return(company: str, outcomes: Mapping[str, tuple[float, str]] | None = None) -> float:
    """Hole policy: the return booked at the last stored bar of a held company whose bars stop while it is held."""
    outcomes = read_outcomes() if outcomes is None else outcomes
    return outcomes.get(company, (DEFAULT_TERMINAL_RETURN, ""))[0]


def write_symbols_file(rows: Iterable[tuple[str, date]], path: Path) -> int:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    rows = list(rows)
    with p.open("w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(FILE_HEADER)
        w.writerows([s, d.isoformat()] for s, d in rows)
    return len(rows)


def write_spells(m: Membership, path: Path) -> int:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with p.open("w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["company", "start", "end", "tickers", "keys"])
        for c, sps in m.spells.items():
            for sp in sps:
                w.writerow([c, sp.start.isoformat(), sp.end.isoformat() if sp.end else "", "|".join(sp.tickers),
                            "|".join(m.keys(c))])
                n += 1
    return n


# ---------------------------------------------------------------- cross-check against IVV's SEC filings

IVV_NAMES = PKG / "ivv_names.csv"
NPORT_NS = "{http://www.sec.gov/edgar/nport}"
_NAME_DROP = {"INC", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "PLC", "NV", "N", "V", "THE", "HOLDINGS",
              "HOLDING", "GROUP", "CLASS", "A", "B", "C", "CL", "SA", "LP", "LLC", "TRUST", "REIT", "INCORPORATED",
              "INTERNATIONAL", "INTL", "COS", "NEW", "DE", "AG", "SE", "LIMITED"}


def norm_name(s: str) -> str:
    import re

    s = re.sub(r"[^A-Z0-9 ]", " ", s.upper().replace("&", " AND ").replace("’", "'"))
    return " ".join(w for w in s.split() if w not in _NAME_DROP)


def read_nport(path: Path) -> tuple[date, list[str]]:
    """(report date, issuer names of the common-stock lines) of an N-PORT-P primary_doc.xml."""
    import xml.etree.ElementTree as ET

    root = ET.parse(path).getroot()
    d = date.fromisoformat(root.findtext(f".//{NPORT_NS}repPdDate").strip())
    names = [h.findtext(f"{NPORT_NS}name") or "" for h in root.iter(f"{NPORT_NS}invstOrSec")
             if h.findtext(f"{NPORT_NS}assetCat") == "EC"]
    return d, names


def crosscheck(m: Membership, d: date, names: Sequence[str], table: Path = IVV_NAMES) -> tuple[list[str], list[str]]:
    """Compare the list on `d` with a fund's common-stock lines (issuer names). Returns (tickers in the list with no
    holding, holdings with no ticker in the list); both empty means the same membership."""
    by_name: dict[str, set[str]] = {}
    for r in _rows(table):
        by_name.setdefault(norm_name(r["ivv_name"]), set()).add(r["ticker"])
    left = set(m.members_on(d))
    extra: list[str] = []
    for n in names:
        hit = sorted(by_name.get(norm_name(n), set()) & left)
        if hit:
            left.discard(hit[0])
        else:
            extra.append(n)
    return sorted(left), extra


# ---------------------------------------------------------------- the hole log (run on the Mac, after #124's fetch)


HOLE_COLUMNS = ["company", "key", "spell_start", "spell_end", "first_bar", "last_bar", "kind", "member_days_lost",
                "terminal_return", "note"]
HOLE_SLACK_DAYS = 10  # bars this close to a spell's start / end count as covering it (holidays, last trading day)


def store_last_bar(store: Path) -> Callable[[str], date | None]:
    """key -> the date of its last stored bar in the daily store `store` (`<data>/daily`), None when the key has no
    bar file (or no bar, or a file that cannot be read). From the footer `ingest/daily_bars` writes, without reading
    bars; a file without that footer (not written by the fetch) has its date column read instead. Each key is read
    once. What `Membership.choose_key` and `key_map` take as `last_bar`."""
    return StoreBars(store)


class StoreBars:
    """`store_last_bar(store)`: called with a key, the date of its last stored bar; `.first(key)` the date of its
    first (#851: what `Membership.choose_key` reads to prefer a key holding the company's whole history)."""

    def __init__(self, store: Path) -> None:
        self.store = Path(store)
        self._seen: dict[str, tuple[date, date] | None] = {}

    def _span(self, key: str) -> tuple[date, date] | None:
        if key not in self._seen:
            from kaibot.ingest.daily_bars import bars_path, read_meta

            try:
                meta = read_meta(bars_path(self.store, key))
                self._seen[key] = (date.fromisoformat(str(meta["first"])), date.fromisoformat(str(meta["last"])))
            except (KeyError, TypeError, ValueError):
                try:
                    days = _store_dates(self.store, key)
                except (OSError, ValueError, KeyError):  # an unreadable file: the integrity gate says so, loudly
                    days = None
                self._seen[key] = (days[0], days[-1]) if days else None
        return self._seen[key]

    def __call__(self, key: str) -> date | None:
        span = self._span(key)
        return span[1] if span else None

    def first(self, key: str) -> date | None:
        span = self._span(key)
        return span[0] if span else None


class _Dates:
    """key -> its sorted stored dates, as a `last_bar` with `.first` (the hole log's reader)."""

    def __init__(self, dates: Mapping[str, Sequence[date]]) -> None:
        self.dates = dates

    def __call__(self, key: str) -> date | None:
        ds = self.dates.get(key)
        return ds[-1] if ds else None

    def first(self, key: str) -> date | None:
        ds = self.dates.get(key)
        return ds[0] if ds else None


def view_end(end) -> date | None:
    """A loader's `end` argument (a date, a date string, or nothing: "to the newest bar") as a date or None."""
    return _day(end) if end else None


def _store_dates(store: Path, key: str) -> list[date] | None:
    p = Path(store) / "bars" / f"symbol={key}.parquet"
    if not p.is_file():
        return None
    import pyarrow.parquet as pq

    col = pq.read_table(p, columns=["date"]).column("date").to_pylist()
    return sorted(col) or None


def hole_log(m: Membership, store: Path, outcomes: Mapping[str, tuple[float, str]] | None = None,
             companies: Iterable[str] | None = None) -> list[dict]:
    """One row per membership spell whose bars are missing or stop early in #124's store (data/daily).

    kind: no_bars (no key of the company has bars: it cannot be picked on any day of the spell), starts_late (bars
    begin well after the spell starts: not pickable until then), ends_early (bars stop well before the spell ends: a
    position held then is closed at the last bar at `terminal_return`). Spells before 2016 are clipped to 2016.
    `companies`: only these companies' rows (#851's report reads WBD and CTRA without opening every key)."""
    outcomes = read_outcomes() if outcomes is None else outcomes
    only = None if companies is None else set(companies)
    slack = timedelta(days=HOLE_SLACK_DAYS)
    rows: list[dict] = []
    for c, sps in m.spells.items():
        if only is not None and c not in only:
            continue
        # #845: the key the view reads (never a retired ticker's dead file while another key reaches further)
        dates = {k: ds for k in m.keys(c) if (ds := _store_dates(store, k))}
        key = m.choose_key(c, dates, _Dates(dates)) or m.keys(c)[-1]  # #851: and the one with the whole history
        days = dates.get(key)
        tr, why = outcomes.get(c, (DEFAULT_TERMINAL_RETURN, "no known outcome: default"))
        for sp in sps:
            s, e = max(sp.start, START), sp.last_day or m.today
            base = {"company": c, "key": key, "spell_start": s.isoformat(), "spell_end": e.isoformat(),
                    "first_bar": "", "last_bar": "", "terminal_return": "", "note": ""}
            if days is None or days[-1] < s or days[0] > e:
                rows.append({**base, "kind": "no_bars", "member_days_lost": (e - s).days + 1,
                             "first_bar": days[0].isoformat() if days else "",
                             "last_bar": days[-1].isoformat() if days else "",
                             "note": "not pickable during the spell"})
                continue
            first, last = days[bisect.bisect_left(days, s)], days[bisect.bisect_right(days, e) - 1]
            base.update(first_bar=first.isoformat(), last_bar=last.isoformat())
            if first > s + slack:
                rows.append({**base, "kind": "starts_late", "member_days_lost": (first - s).days,
                             "note": "not pickable before the first bar"})
            if last < e - slack:
                rows.append({**base, "kind": "ends_early", "member_days_lost": (e - last).days,
                             "terminal_return": tr, "note": why})
    return rows


def write_hole_log(rows: Sequence[dict], path: Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="") as fh:
        w = csv.DictWriter(fh, HOLE_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def _day(d) -> date:
    if isinstance(d, date):
        return d.date() if hasattr(d, "hour") else d
    if type(d).__name__ == "datetime64":  # numpy, without importing it here
        return date.fromisoformat(str(d.astype("datetime64[D]")))
    return date.fromisoformat(str(d)[:10])
