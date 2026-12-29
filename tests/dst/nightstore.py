"""The daily store of the simulation, filled by the real night job (audit 8, T8-1): nights as they are.

The simulation built the engine without the parts that can stop its weekly decision: `StoreLoader` (the fetch-complete
marker, the revision hold, the integrity gate, the full-index boundary), the daily entry checks (with the universe
guard) and the corporate-action guard. On 22 Dec 2026 one of them, the revision hold (20 changed values), stopped the
decision on its first normal night (about 500 changed values: the vendor settles recent volumes), with every seed
green. A seed in the store mode (`Scenario.store`, `run_seed(seed, store=True)`) runs all of them.

- The night job is `scripts/fetch_daily.py --incremental --pit-universe`, the command of scripts/fetch_daily.sh,
  against a fake Alpaca (`Vendor`), at the Mac's own times (03:15 and 07:45 Berlin) and at the engine's repeats
  (from 03:30 New York) until the store is complete. It writes the files the engine reads.
- The index is a small S&P 500 (`INDEX`: about 110 members, half under a SYMBOL@ASOF key as in the live store),
  with its own change log. The world's three stocks are members; the others only have bars, and are never traded.
- Every night the vendor settles recent volumes and average prices: about 500 changed values in the last six
  sessions, volumes by up to 12.4 %, vwap by up to 0.022 %, as recorded on 15 to 22 Dec 2026 (#2024).
- A night is drawn (`draw`): "normal"; "lagging" (one member without the session's bar all night: recorded after
  the third ask); "late" (the vendor publishes the session only in the morning); "revised" (real prices of past
  bars change: the store is held until the owner confirms it, at a drawn time, maybe after the send window).

What is checked, `judge`, after each session (invariant 17). The plan's decision for the session was taken, or the
night had a drawn fault AND the engine said why it did not decide. A night without a drawn fault leaves no excuse:
whatever limit, default or hand-over in the chain stopped it is the finding; nor does a drawn fault excuse it once
the store is complete again. And no data check stops a buy after a night without a drawn fault."""

from __future__ import annotations

import contextlib
import csv
import importlib.util
import io
import os
import random
import shutil
import tempfile
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import numpy as np
import yaml

from kaibot.ingest import daily_bars as db
from kaibot.ingest import data_alarms, sp500_pit
from kaibot.ingest.alpaca_history import ET

ROOT = Path(__file__).resolve().parents[2]
MAC = ZoneInfo("Europe/Berlin")
KINDS, WEIGHTS = ("normal", "lagging", "late", "revised"), (6, 2, 1, 1)
PLAIN, DATED = 55, 52  # index members under their ticker (the universe file) and under SYMBOL@ASOF
SETTLING = 500  # changed values of an ordinary night (#2024)
SETTLED = {"v": 0.124, "vw": 0.00022}  # the largest changes recorded, 15 to 22 Dec 2026
SETTLING_DAYS = 6
REVISED_KEYS, REVISED_BARS = 6, 8  # a real revision: open, high, low and close of so many bars of so many stocks
REASONS = ("multi_day_waiting", "multi_day_data_late", "multi_day_no_decision", "multi_day_error")
EVENT_MINUTES = 21  # a session the engine ran this long in had its chances to decide (live_daily.LATE_EVERY)


_LOAD = sp500_pit.Membership.load  # the real one (`Files.patched` may be entered twice)


def _name(i: int) -> str:
    return "Q" + chr(65 + i // 26) + chr(65 + i % 26)


PLAIN_NAMES = tuple(_name(i) for i in range(PLAIN))
DATED_NAMES = tuple(_name(PLAIN + i) for i in range(DATED))
INDEX = ("B", "C", "D", *PLAIN_NAMES, *DATED_NAMES)
SEEDED = ("B", "C", "D", "SPY")  # their bars are the world's own; every other key's are the same for every seed


@cache
def fetch_script():
    spec = importlib.util.spec_from_file_location("kb_fetch_daily_dst", ROOT / "scripts" / "fetch_daily.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def draw(seed: int, week) -> tuple:
    """The nights of a seed, one per evening before a session, from their own stream: (evening, kind, detail)."""
    r = random.Random(f"kaibot-dst-nights-{seed}")
    out = []
    for ev in week.evenings[:3]:
        kind = r.choices(KINDS, WEIGHTS)[0]
        detail = {"late": r.choice(("06:00", "09:40", "11:20")),  # when the vendor has the session's bars
                  "revised": r.choice(("08:20", "11:05", "17:30"))}.get(kind)  # when the owner confirms
        out.append((ev, kind, detail))
    return tuple(out)


class Vendor:
    """Alpaca's market-data answers for the night job and the corporate-action guard: daily bars by symbol, as they
    stand at the vendor now, and the corporate-actions record."""

    def __init__(self, days: list[date]) -> None:
        self.days = days
        self.rows: dict[str, dict[str, np.ndarray]] = {}
        self.hidden: dict[str, date] = {}  # symbol -> the session it has no bar of
        self.requests = 0
        soon = days[-1] + timedelta(days=9)
        # what an ordinary record holds: dividends of the past, and announced splits and spin-offs of stocks the plan
        # does not want (the guard reads them all the same)
        self.actions = {
            "cash_dividends": [{"symbol": s, "ex_date": str(days[-40 - i]), "rate": 0.25, "process_date":
                                str(days[-30 - i]), "record_date": str(days[-39 - i]), "special": False}
                               for i, s in enumerate(("QAA", "QAB", "QCD"))],
            "forward_splits": [{"symbol": "QAC", "ex_date": str(soon), "new_rate": 2, "old_rate": 1,
                                "process_date": str(soon)}],
            "spin_offs": [{"source_symbol": "QAD", "new_symbol": "QADN", "ex_date": str(soon), "source_rate": 1,
                           "new_rate": 0.25, "process_date": str(soon)}]}

    def get(self, path: str, params: dict) -> dict:
        self.requests += 1
        if path == db.CA_PATH:
            want = set(str(params["symbols"]).split(","))
            a, b = str(params.get("start", "")), str(params.get("end", "9999"))
            return {"corporate_actions": {k: [r for r in v if want & {r.get("symbol"), r.get("source_symbol")}
                                              and a <= r["ex_date"] <= b] for k, v in self.actions.items()},
                    "next_page_token": None}
        sym = path.split("/")[3]
        x = self.rows.get(sym)
        if x is None:
            return {"bars": [], "next_page_token": None}
        lo = datetime.fromisoformat(params["start"]).date()
        hi = datetime.fromisoformat(params["end"]).astimezone(ET).date()
        gone = self.hidden.get(sym)
        idx = [i for i, d in enumerate(self.days) if lo <= d <= hi and d != gone]
        return {"bars": [{"t": f"{self.days[i]}T05:00:00Z", "n": 1000,
                          **{f: float(x[f][i]) for f in ("o", "h", "l", "c", "v", "vw")}} for i in idx],
                "next_page_token": None}

    def give(self, sym: str, o, h, lo, c, v) -> None:
        self.rows[sym] = {"o": np.array(o, float), "h": np.array(h, float), "l": np.array(lo, float),
                          "c": np.array(c, float), "v": np.array(v, float),
                          "vw": (np.array(h, float) + np.array(lo, float) + np.array(c, float)) / 3}


def walk(vendor: Vendor, sym: str, n: int) -> None:
    r = np.random.default_rng([812, sum(map(ord, sym)) * 131 + ord(sym[-1])])
    c = float(r.uniform(20, 400)) * np.exp(np.cumsum(r.normal(3e-4, 0.013, n)))
    o = np.r_[c[0], c[:-1]] * np.exp(r.normal(0, 0.003, n))
    vendor.give(sym, o, np.maximum(o, c) * 1.006, np.minimum(o, c) * 0.994, c, r.lognormal(14.5, 0.3, n).round())


class Files:
    """The small index's own committed files (universe, change log), and the membership read from them."""

    def __init__(self, root: Path, first: date) -> None:
        self.universe, self.changes, self.map = root / "universe.yaml", root / "changes.csv", root / "ticker_map.csv"
        self.store_day = first - timedelta(days=30)
        self.sectors = {"XLK": ["B", "C", *PLAIN_NAMES[0::3]], "XLV": ["D", *PLAIN_NAMES[1::3]],
                        "XLF": list(PLAIN_NAMES[2::3])}
        self.by_company = {s: ("XLK", "XLV", "XLF")[i % 3] for i, s in enumerate(DATED_NAMES)}

    def write(self) -> None:
        self.universe.write_text(yaml.safe_dump({"sectors": self.sectors, "market": "SPY"}))
        with self.changes.open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["date", "added", "removed", "source"])
            w.writerow(["2016-01-01", ",".join(sorted({*INDEX, "QZZ"} - {DATED_NAMES[-1]})), "", "dst"])
            w.writerow([str(self.store_day + timedelta(days=10)), DATED_NAMES[-1], "QZZ", "dst"])
        self.map.write_text(sp500_pit.TICKER_MAP.read_text().splitlines(keepends=True)[
            next(i for i, x in enumerate(sp500_pit.TICKER_MAP.read_text().splitlines()) if x.startswith("ticker,"))])

    def patched(self):
        """`Membership.load()` reads this index's files (the committed S&P 500 is not this world's)."""
        def load(today=None, store=None, **_kw):
            return _LOAD(self.changes, self.map, self.universe, today, self.store_day, store)

        return mock.patch.object(sp500_pit.Membership, "load", load)


def job(files: Files, data: Path, vendor: Vendor, now: datetime, start: date) -> tuple[int, str]:
    """scripts/fetch_daily.sh's download command, in this process: (exit code, what it printed)."""
    out = io.StringIO()
    argv = ["--data", str(data), "--universe", str(files.universe), "--start", str(start), "--lock-held",
            "--incremental", "--pit-universe"]
    with contextlib.redirect_stdout(out), files.patched():
        code = fetch_script().main(argv, api=vendor, now=now)
    return code, out.getvalue()


_BASE: dict[str, tuple[Path, Vendor]] = {}


def _base(week, days: list[date], first: datetime) -> tuple[Path, Vendor]:
    """The store as the night before the run left it, with every key a seed does not decide: made once per week
    and process, copied by links for each world (every writer replaces a file, none writes into one)."""
    if week.name not in _BASE:
        root = Path(tempfile.mkdtemp(prefix="kb-dst-store-"))
        import atexit

        atexit.register(shutil.rmtree, root, ignore_errors=True)
        v, files = Vendor(days), Files(root, date.fromisoformat(week.days[0]))
        files.write()
        for s in (*INDEX, "QZZ", "XLK", "XLV", "XLF", "SPY"):
            walk(v, s, len(days))
        code, said = job(files, root, v, first, days[0])
        if code:
            raise RuntimeError(f"the store of {week.name} was not made (exit {code}): {said[-600:]}")
        for s in SEEDED:
            db.bars_path(root / db.STORE, s).unlink()
            db.ref_path(root / db.STORE, s).unlink(missing_ok=True)
        _BASE[week.name] = (root, v)
    return _BASE[week.name]


class Nights:
    """The night jobs of one world (`World.nights`)."""

    def __init__(self, world, daily) -> None:
        self.w, self.week = world, world.week
        self.kinds = {ev: (kind, detail) for ev, kind, detail in world.s.store}
        self.days = [d.astype(object) for d in daily.dates]
        self.rng = np.random.default_rng([world.s.seed, 2024])
        before = self.days[self.days.index(date.fromisoformat(self.week.days[0])) - 1]
        first = self.berlin(before, "03:15")
        base, v = _base(self.week, self.days, first)
        self.data = world.root / "data"
        shutil.copytree(base, self.data, copy_function=os.link)
        self.store = self.data / db.STORE
        # files that are appended to are the world's own, not a link to the shared ones
        for p in (db.revisions_path(self.store),):
            if p.exists():
                text = p.read_text()
                p.unlink()
                p.write_text(text)
        self.files = Files(self.data, date.fromisoformat(self.week.days[0]))
        self.vendor = Vendor(self.days)
        self.vendor.rows = {s: {f: a.copy() for f, a in x.items()} for s, x in v.rows.items()}
        for s in SEEDED:
            j = daily.col(s)
            self.vendor.give(s, daily.raw_o[:, j], daily.raw_h[:, j], daily.raw_l[:, j], daily.raw_c[:, j],
                             daily.raw_v[:, j])
        self.complete: dict[str, datetime] = {}
        self.runs: list[tuple[datetime, int, str]] = []
        self.asleep: list[tuple[datetime, datetime]] = []
        self.ran: dict[str, datetime] = {}
        self.chance: set[str] = set()
        self.could: dict[str, datetime] = {}  # session -> the first pass in it with its evening's store complete
        self.excuse_over: set[str] = set()  # sessions the engine ran long enough in after that
        self.settled = 0
        self._begun: set[str] = set()
        self.held_over: set[str] = set()  # nights that began under the unconfirmed hold of an earlier drawn night
        self._run(first)
        self.todo = [self.plan(ev) for ev in self.week.evenings[:3]]
        self.confirm = {ev: self.when(ev, detail) for ev, (kind, detail) in self.kinds.items() if kind == "revised"}

    # ------------------------------------------------------------ when
    @staticmethod
    def berlin(day: date, hhmm: str) -> datetime:
        """The Mac's night after session `day`."""
        hh, mm = map(int, hhmm.split(":"))
        d = day + timedelta(days=1)
        return datetime(d.year, d.month, d.day, hh, mm, 30, tzinfo=MAC).astimezone(UTC)

    def when(self, ev: str, hhmm: str) -> datetime:
        """`hhmm` New York on the session after evening `ev`."""
        hh, mm = map(int, hhmm.split(":"))
        d = date.fromisoformat(self.week.days[self.week.days.index(ev) + 1])
        return datetime(d.year, d.month, d.day, hh, mm, tzinfo=ET).astimezone(UTC)

    def plan(self, ev: str) -> tuple[str, list[datetime]]:
        """The night job's two runs, the engine's own first two (engine/fetch.py: from the deadline, every 30
        minutes), and the one after the vendor's or the owner's answer. The runs in between would find the same
        store and the same vendor, and cost the seed its time."""
        day = date.fromisoformat(ev)
        due = datetime(day.year, day.month, day.day, 3, 32, tzinfo=ET) + timedelta(days=1)
        times = [self.berlin(day, "03:15"), self.berlin(day, "07:45"), due.astimezone(UTC),
                 (due + timedelta(minutes=30)).astimezone(UTC)]
        kind, detail = self.kinds[ev]
        if kind in ("late", "revised"):
            times.append(self.when(ev, detail) + timedelta(minutes=5))
        if kind == "lagging":  # recorded after its third ask, however many runs a sleeping Mac missed: the engine
            t = times[3]  # asks every 30 minutes (none of these runs once the store is complete)
            while t < self.when(ev, "20:00"):
                t += timedelta(minutes=30)
                times.append(t)
        return ev, sorted(times)

    # ------------------------------------------------------------ the nights
    def _run(self, now: datetime) -> int:
        code, said = job(self.files, self.data, self.vendor, now, self.days[0])
        self.runs.append((now, code, said))
        return code

    def _settle(self, upto: date) -> None:
        """The vendor settles volumes and average prices of the last sessions it has served."""
        at = [i for i, d in enumerate(self.days) if d < upto][-SETTLING_DAYS:]
        syms = sorted(self.vendor.rows)
        cells = [(s, i, f) for s in syms for i in at for f in ("v", "vw")]
        for k in self.rng.choice(len(cells), size=min(SETTLING, len(cells)), replace=False):
            s, i, f = cells[int(k)]
            self.vendor.rows[s][f][i] *= 1 + float(self.rng.uniform(0.05, 1.0)) * SETTLED[f] * (
                1 if self.rng.random() < 0.7 else -1)
            self.settled += 1

    def _begin(self, ev: str) -> None:
        """The vendor's state on the night of `ev`."""
        kind, _ = self.kinds[ev]
        day = date.fromisoformat(ev)
        self._settle(day)
        if data_alarms.active_hold(self.store) and any(k == "revised" and e < ev and e not in self.complete
                                                       for e, (k, _) in self.kinds.items()):
            self.held_over.add(ev)
        self.vendor.hidden = {}
        if kind == "lagging":
            self.vendor.hidden = {str(self.rng.choice(PLAIN_NAMES)): day}
        elif kind == "late":
            self.vendor.hidden = dict.fromkeys((s for s in self.vendor.rows if s not in ("XLK", "XLV")), day)
        elif kind == "revised":
            i = self.days.index(day)
            for s in self.rng.choice(PLAIN_NAMES, size=REVISED_KEYS, replace=False):
                x = self.vendor.rows[str(s)]
                for f in ("o", "h", "l", "c", "vw"):
                    x[f][i - REVISED_BARS:i] *= 1.013
        self.w.say(f"night {ev}: {kind} (the vendor has settled {SETTLING} values)")

    def step(self, now: datetime) -> None:
        """Every run due by `now` (the Mac is awake now; a run it slept through is made at the wake)."""
        for ev, times in self.todo:
            while times and self._at(times[0]) <= now:
                planned = times.pop(0)
                t = self._at(planned)
                if ev in self.complete or (self.runs and t <= self.runs[-1][0]):
                    continue  # finished, or the same wake's second missed run
                if ev not in self._begun:
                    self._begun.add(ev)
                    self._begin(ev)
                kind, detail = self.kinds[ev]
                if kind == "late" and t >= self.when(ev, detail):
                    self.vendor.hidden = {}
                if ev in self.confirm and t >= self.confirm[ev] and data_alarms.active_hold(self.store):
                    data_alarms.confirm_hold(self.store, t, "the owner, in the simulation")
                    self.w.say("the owner confirms the held prices")
                code = self._run(t)
                done = db.read_complete(self.store) or {}
                if str(done.get("through", "")) >= ev:
                    self.complete[ev] = t
                    self.w.s.ready[ev] = t
                self.w.say(f"fetch for {ev}: exit {code}"
                           + (", complete" if ev in self.complete else f": {self.last_words()}"))

    def _at(self, t: datetime) -> datetime:
        for a, b in self.asleep:
            if a <= t < b:
                return b
        return t

    def last_words(self) -> str:
        lines = [x for x in self.runs[-1][2].splitlines() if x.startswith(("NOT ", "HELD", "FAILED", "Alpaca"))]
        return (lines or ["(nothing said)"])[-1][:220]

    # ------------------------------------------------------------ the engine's parts, as __main__.daily_path has them
    def loader(self):
        from kaibot.engine import live_daily as ld

        return ld.StoreLoader(self.data, self.files.universe, wide=True, sectors=self.files.by_company)

    def entry_checks(self):
        from kaibot.common import switches
        from kaibot.engine.bar_doubts import BuyChecks  # as engine/__main__.daily_entry_checks

        return BuyChecks(self.store, frozenset(switches.value("KAIBOT_DAILY_CHECKS_BLOCK", {})),
                         changes=self.files.changes, universe_file=self.files.universe)

    def guard(self):
        from kaibot.engine.corp_guard import CorporateActionGuard

        return CorporateActionGuard(get=self.vendor.get, clock=self.w.mono)

    # ------------------------------------------------------------ invariant 17
    def saw(self, now: datetime) -> None:
        """A pass of a running engine without an error: the sessions it had the time to decide in."""
        run = self.w.eng.run
        if not run or run.get("status") != "running" or self.w.flatten_sent or self.w.calendar_out(now) \
                or self.w.eng.daily.account.book_ended():
            return  # no running run (the owner flattened, the book reached its end) or no calendar: nothing to decide
        for day in self.week.sessions:
            if self.w.close_of(day) > now >= self.when_open(day) \
                    and now - self.ran.setdefault(day, now) >= timedelta(minutes=EVENT_MINUTES):
                self.chance.add(day)
            ev = self.week.days[self.week.days.index(day) - 1]
            if self.w.close_of(day) > now >= self.when_open(day) and ev in self.complete \
                    and now - self.could.setdefault(day, now) >= timedelta(minutes=EVENT_MINUTES):
                self.excuse_over.add(day)

    @staticmethod
    def when_open(day: str) -> datetime:
        d = date.fromisoformat(day)
        return datetime(d.year, d.month, d.day, 9, 30, tzinfo=ET).astimezone(UTC)

    def said(self, ev: str) -> list[str]:
        """Why the engine did not decide after `ev`, in the words of its own events."""
        out = []
        for e in self.w.replica.tables.get("event", []):
            p = e.get("payload") or {}
            if e.get("type") in REASONS and str(p.get("session")) == ev and (p.get("why") or p.get("error")):
                out.append(f"{e['type']}: {p.get('why') or p.get('error')}")
        return out

    def unread_through(self, day: str) -> bool:
        """The night before session `day` drew a fault (held until the owner's word, or late) and its store was not
        complete by that session's send: the engine cannot read the evening's prices, so it carries no buy."""
        ev = self.week.days[self.week.days.index(day) - 1]
        kind = "held" if ev in self.held_over else self.kinds.get(ev, ("normal",))[0]
        return kind not in ("normal", "lagging") and (
            ev not in self.complete or self.complete[ev] > self.w.close_of(day) - timedelta(minutes=10))

    def judge(self, day: str) -> None:
        """Invariant 17, after session `day` (30 minutes and more after its close)."""
        ev = self.week.days[self.week.days.index(day) - 1]
        kind = "held" if ev in self.held_over else self.kinds[ev][0]
        if self.w.s.plan.get(day) is not None and day in self.chance and self.w.eng is not None:
            took = [b for *_, b in self.w.eng.journal.entries(kinds=("md_decision",))
                    if b.get("fill_session") == day and b.get("target")]
            if not took:
                why = self.said(ev)
                if kind in ("normal", "lagging") or day in self.excuse_over:
                    self.w.bad(f"invariant 17: no decision for {day} although "
                               + (f"the store was complete at {self.complete[ev].astimezone(ET):%m-%d %H:%M}"
                                  if ev in self.complete else f"the night was {kind} (no drawn data fault)") +
                               f": {(why or ['no reason was reported'])[-1][:200]}; the last fetch: "
                               f"{self.last_words()}")
                elif not why:
                    self.w.bad(f"invariant 17: no decision for {day} and no reason was reported ({kind} night)")
        if kind in ("normal", "lagging") and ev in self.complete and self.w.eng is not None:
            for *_, b in self.w.eng.journal.entries(kinds=("md_data_block",)):
                if str(b.get("day")) == day and self.complete[ev] < self.when_open(day):
                    self.w.bad(f"invariant 17: a data check stopped buys on {day} after a {kind} night: "
                               f"{b.get('code')} {b.get('symbol') or ''} {str(b.get('detail'))[:160]}")
