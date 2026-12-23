"""#2051 (audit 8, D8-9): eight ordinary nights of the night job stay quiet, through the three real scripts
(fetch_crosscheck, fetch_index_holdings, fetch_alarms), both runs of every night. Offline.

What an ordinary night looks like here, and where that comes from:
- closes: the same official close at both vendors;
- volumes: the only measured figures are Alpaca's own nightly settling (#2024, nights of 15 to 22 Dec 2026: 407 keys
  a night, medians up to 0.13 %, the largest 12.4 %); every night here is as bad as the worst of them (counted from
  0.5 %, as before #2051, one of these nights was a WARN: 52 volumes of 503);
- Massive's bars of the evening are not out at 21:15 ET on some nights (#1526) and are at 01:45 ET;
- the fund's file is one session behind at 21:15 ET, and the fund already holds the new names on the Friday before
  the quarterly index change (LNG and ROIV for ARE and MOS, 21 Dec 2026).
The model is built from those figures. It is NOT a recording: whether Massive's volumes really agree with Alpaca's this
well is only in the Mac's own logs/fetch_daily.log ("== second source check", "== index holdings check")."""

from __future__ import annotations

import json
import math
import random
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pyarrow as pa
import pytest
from daily_helpers import load_script
from test_index_holdings_1238 import holdings

from kaibot.common.http import HttpError
from kaibot.ingest import daily_bars as db
from kaibot.ingest import index_holdings as ih
from kaibot.ingest import nyse_sessions as ns
from kaibot.ingest import price_crosscheck as pc
from kaibot.ingest import sp500_pit as pit

ET = ZoneInfo("America/New_York")
FIRST, LAST = date(2026, 12, 17), date(2026, 12, 29)  # the index change, an early close, Christmas
SETTLED = 407 / 726  # the share of the keys whose volume still moves
MEDIAN, LARGEST = 0.0013, 0.124
SIGMA = math.log(LARGEST / MEDIAN) / 3.0  # the largest of about 800 values is 3 deviations out


class Answer:
    status = 200

    def __init__(self, text: str):
        self.body = text.encode()


class Nights:
    """The Mac's data folder and the two outside sources, one night after the other."""

    def __init__(self, root, monkeypatch, capsys):
        self.root, self.capsys, self.rng = root, capsys, random.Random(2051)
        self.members = pit.Membership.load(today=LAST)
        self.cross, self.funds, self.alarms = (load_script(n) for n in (
            "fetch_crosscheck", "fetch_index_holdings", "fetch_alarms"))
        monkeypatch.setenv("MASSIVE_API_KEY", "test-key")
        monkeypatch.setattr(self.cross, "get", lambda *a, **k: self._massive())
        monkeypatch.setattr(self.funds, "get", lambda *a, **k: Answer(self.fund))
        self.wrong_close: str | None = None  # a stock whose close the second source has otherwise
        self.not_typed_in: str | None = None  # a member that left the index and is still on our list

    def _massive(self) -> Answer:
        if self.massive is None:
            raise HttpError(403, "https://api.massive.com/", "not out yet")
        return Answer(json.dumps(self.massive))

    def _names(self, day: date) -> list[str]:
        return sorted(ih.our_tickers(self.members, day).values())

    def _evening(self, day: date) -> None:
        """The session's bars in the store, and what the second source says of the same session."""
        rows = [{"T": f"X{i}", "c": 1.0, "v": 1.0} for i in range(9000)]
        for t in self._names(day):
            c, v = round(self.rng.uniform(20, 900), 2), float(self.rng.randint(300_000, 60_000_000))
            table = pa.table({"date": [day], "o": [c], "h": [c], "l": [c], "c": [c], "v": [v], "n": [1], "vw": [c],
                              "available_ts": [datetime(day.year, day.month, day.day, tzinfo=UTC)]},
                             schema=db.BARS_SCHEMA)
            db.write_table(table, db.bars_path(self.root / "daily", t),
                           {"key": t, "first": day.isoformat(), "last": day.isoformat(), "rows": 1})
            if self.rng.random() < SETTLED:
                off = min(self.rng.lognormvariate(math.log(MEDIAN), SIGMA), LARGEST)
                v *= 1 + self.rng.choice((-off, off))
            rows.append({"T": t, "c": c * 1.02 if t == self.wrong_close else c, "v": v})
        self.bars = {"status": "OK", "results": rows}

    def _fund(self, day: date) -> str:
        """The fund trades at the close before an index change: its file of `day` is the index of the next session."""
        nxt = next(s for s in ns.sessions(day, day + timedelta(days=7)) if s > day)
        return holdings(day, [t for t in self._names(nxt) if t != self.not_typed_in])

    def _last_line(self, _code: int) -> str:
        return self.capsys.readouterr().out.strip().splitlines()[-1]

    def run(self, now: datetime) -> tuple[str, str, str]:
        """One run of the night job's end: the last lines of the holdings check, the second source, the alarms."""
        data = ["--data", str(self.root)]
        fund = self._last_line(self.funds.main(data, now=now))
        second = self._last_line(self.cross.main(data, now=now))
        alarm = self._last_line(self.alarms.main([*data, "--second-source", second, "--holdings", fund], now=now))
        return fund, second, alarm

    def night(self, day: date, late: bool) -> list[tuple[str, str, str]]:
        """Both runs of the session `day`: 21:15 and 01:45 ET. `late`: Massive has no bars yet at the first."""
        self._evening(day)
        first = datetime(day.year, day.month, day.day, 21, 15, tzinfo=ET)
        before = [s for s in ns.sessions(day - timedelta(days=7), day) if s < day][-1]
        self.massive, self.fund = None if late else self.bars, self._fund(before)
        out = [self.run(first.astimezone(UTC))]
        self.massive, self.fund = self.bars, self._fund(day)
        return [*out, self.run((first + timedelta(hours=4, minutes=30)).astimezone(UTC))]


@pytest.fixture
def nights(tmp_path, monkeypatch, capsys):
    return Nights(tmp_path, monkeypatch, capsys)


def test_ordinary_nights_send_nothing(nights):
    days = ns.sessions(FIRST, LAST)
    assert len(days) == 8
    moved = []
    for i, day in enumerate(days):
        for run, (fund, second, alarm) in enumerate(nights.night(day, late=i % 3 != 0)):
            assert alarm == "OK: no data alarm tonight", (day, run)
            assert fund.startswith("OK: "), (day, run, fund)
            assert second.startswith("UNAVAILABLE: " if run == 0 and i % 3 else "OK: "), (day, run, second)
        rep = json.loads((nights.root / "daily" / pc.REPORT).read_text())
        assert rep["session"] == day.isoformat() and rep["compared"] > 490 and rep["absent"] == []
        moved.append(len(rep["volumes"]))
    assert min(moved) > 20, "the nights must have real volume differences, or they prove nothing"


def test_the_same_nights_still_say_a_wrong_close_and_a_change_nobody_typed_in(nights):
    nights.wrong_close = nights.not_typed_in = "MSFT"
    got = [[alarm for _, _, alarm in nights.night(day, late=False)] for day in ns.sessions(FIRST, date(2026, 12, 18))]
    assert got[0][0].startswith("ALARM: second_source: WARN: ") and "MSFT" in got[0][0]
    assert any("holdings: WARN: " in a and "MSFT not held by the fund" in a for a in got[1])
