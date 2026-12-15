"""Audit 4, D4-7 (#1269), the rest after #1430: the point-in-time membership stands on a stated date, and that date
is written down.

- The live view (`StoreLoader`, every mode that reads the membership) carries the date its membership stood on
  (`notes["membership_asof"]`: the view's last session), and each decision record carries it
  (`md_decision.universe.membership_asof`, via `decision_universe`).
- The path's start (`StoreLoader.not_tradable`) asks the membership of the session date the engine passes, never the
  machine's clock date; `LiveDaily.startup` passes the New York date of its own clock.
- Research (`daily_report.load_store` without `today`) keeps the clock's date, as before, but records it in its info
  and every trial row (`membership_asof`), and `python -m kaibot.engine.research --membership-asof DATE` runs again
  on the same rows.
Written before the change."""

from __future__ import annotations

import json
import shutil
from datetime import date, time

import pytest
from test_audit3_e1_plain_tickers import _pit_store
from test_live_daily import I0, POL, Harness, _at, _stamped_store

from kaibot.broker.sim import NY
from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import DailyData, momentum_limits
from kaibot.ingest import sp500_pit as pit
from kaibot.strategies import momentum as mom


@pytest.fixture(scope="module")
def data() -> DailyData:
    m, _ = dr.load_fixture(dr.FIXTURE)
    return DailyData.from_market(m)


def _store(tmp_path, monkeypatch):
    """A point-in-time store (#124's layout) whose `Membership.load` records the `today` it is asked for and stands
    on it. Returns (root, universe file, the store's last session, the dates asked for)."""
    (tmp_path / "venue").mkdir()
    _, venue = _stamped_store(tmp_path / "venue")
    stocks = json.loads((dr.FIXTURE / "fixture.json").read_text())["stocks"]
    root = tmp_path / "pit"
    shutil.copytree(tmp_path / "venue" / "daily", root / "daily")
    uni, ms = _pit_store(root, stocks, outside=())
    asked: list = []

    def load(cls, *a, today=None, **k):
        asked.append(today)
        return pit.Membership(ms.changes, {}, ms.universe, today)

    monkeypatch.setattr(pit.Membership, "load", classmethod(load))
    return root, uni, venue.day(len(venue.dates) - 1), asked


def test_the_live_view_and_its_decision_record_carry_the_session_the_membership_stood_on(tmp_path, monkeypatch):
    root, uni, last, asked = _store(tmp_path, monkeypatch)
    view = ld.StoreLoader(root, uni)(last, _at(last, time(20, 30)))
    assert asked and set(asked) == {last}, "the live view never asks the membership of the clock's date"
    assert view.notes["membership_asof"] == str(last)
    assert ld.decision_universe(view)["membership_asof"] == str(last)


def test_the_start_asks_the_membership_of_the_session_date_it_is_given(tmp_path, monkeypatch):
    root, uni, last, asked = _store(tmp_path, monkeypatch)
    ld.StoreLoader(root, uni).not_tradable(today=last)
    assert asked == [last]


def test_the_engine_start_passes_its_own_new_york_date(data, tmp_path):
    s = mom.VERSIONS["trend_momentum"]
    h = Harness(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    seen = []

    class Asks:
        def not_tradable(self, today=None):
            seen.append(today)
            return None

        def __call__(self, k, now):
            raise ld.DataNotReady("no store")

    h.live.load = Asks()
    h.clock.set(_at(data.day(I0), time(3, 30)))  # 03:30 ET: already the next day in Berlin, still this one in NY
    h.live.startup()
    assert seen == [data.day(I0)]
    assert seen[0] == h.live.now().astimezone(NY).date()


def test_research_records_the_date_its_membership_stood_on_and_can_be_given_one(tmp_path, monkeypatch):
    root, uni, last, asked = _store(tmp_path, monkeypatch)
    _, info = dr.load_store(root, uni, "pit", "2022-01-01", str(last))
    assert asked == [None] and info["membership_asof"] == str(date.today()), "research keeps the clock's date"
    asked.clear()
    m, info = dr.load_store(root, uni, "pit", "2022-01-01", str(last), today=last)
    assert asked == [last] and info["membership_asof"] == str(last) and m.notes["membership_asof"] == str(last)


def test_the_research_command_takes_the_date_and_the_trial_row_records_it(tmp_path, monkeypatch):
    from kaibot.engine import research

    seen = {}

    def load_store(data, universe_file, mode, start, end, screen=None, tickers=None, today=None):
        seen["today"] = today
        raise SystemExit("stop after the load")

    monkeypatch.setattr(dr, "load_store", load_store)
    monkeypatch.setattr("kaibot.evaluation.holdout.enforce", lambda **k: None)
    with pytest.raises(SystemExit, match="stop after the load"):
        research.main(["--strategy", "trend_momentum", "--universe", "pit", "--data", str(tmp_path),
                       "--end", "2025-06-30", "--membership-asof", "2025-06-30"])
    assert seen["today"] == date(2025, 6, 30)


def test_the_trial_rows_carry_membership_asof(tmp_path):
    market, info = dr.load_fixture()
    info = {**info, "membership_asof": "2025-06-30"}
    trials = tmp_path / "trials.jsonl"
    dr.report("trend_momentum", market, info, universe="fixture", control_runs=0,
              trials=trials, prereg={"sha256": "ab" * 32})
    rows = [json.loads(x) for x in trials.read_text().splitlines()]
    assert rows and all(r["membership_asof"] == "2025-06-30" for r in rows)
