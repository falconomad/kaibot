"""Audit 8, D8-2 and D8-3: while the daily prices are held for a person's check (a mass vendor revision, #1526) every
text says so and names the cure, and the confirmation starts the engine's fetch again. The hold is the real one: the
night of 22 Dec 2026, 506 values, the fetch ends with exit 4 and leaves the marker at the session before."""

from __future__ import annotations

import sys
from datetime import UTC, date, datetime, time, timedelta
from types import SimpleNamespace

import pytest
from test_entry_checks import _at, _path
from test_live_daily import I0, NY, _stamped_store
from test_live_daily import data as data

from kaibot.engine import fetch as ef
from kaibot.engine import live_daily as ld
from kaibot.ingest import daily_bars as db
from kaibot.ingest import data_alarms as da

CURE = "./scripts/fetch_daily.sh --confirm-revisions"
REPORT = {"verdict": "ALARM", "values": 506, "counted": 506, "routine": 0, "alarm_above": 20,
          "keys": ["AAPL", "MSFT"], "counted_keys": ["AAPL", "MSFT"]}


def hold(root, now):
    return da.hold_on_alarm(root / "daily", REPORT, now)


@pytest.fixture
def held_store(tmp_path, data):
    """Every bar of `day` is in, the marker is one session behind, the hold is open."""
    uni, _ = _stamped_store(tmp_path)
    day = data.day(I0 + 7)
    late = datetime.combine(day, time(22, 0), NY).astimezone(UTC)
    db.write_complete(tmp_path / "daily", data.day(I0 + 6), late, 10)
    hold(tmp_path, late)
    return ld.StoreLoader(tmp_path, uni, mode="today"), day, late


def test_the_loader_says_the_hold_and_its_cure(held_store, tmp_path):
    loader, day, late = held_store
    why = loader.available(day, late)
    assert why.startswith(da.HELD) and "506" in why and CURE in why and len(why) <= 200
    assert "has not finished" not in why
    with pytest.raises(ld.StoreHeld, match="--confirm-revisions"):
        loader(day, late)
    da.confirm_hold(tmp_path / "daily", late)
    assert "has not finished" in loader.available(day, late)  # confirmed: now a fetch is the cure
    db.write_complete(tmp_path / "daily", day, late, 10)
    assert loader.available(day, late) is None and loader(day, late) is not None


def test_what_is_already_decided_is_sent_on_the_stored_prices_of_a_complete_store_only(held_store, tmp_path):
    """The engine's send (tests/test_hold_stops_new_decisions_only.py): the hold does not count, the marker does."""
    loader, day, late = held_store
    with pytest.raises(ld.DataNotReady, match="has not finished") as e:
        loader.stored(day, late)
    assert not isinstance(e.value, ld.StoreHeld)
    db.write_complete(tmp_path / "daily", day, late, 10)  # the hold opened after the store was complete
    assert loader.stored(day, late).index_of(day) > 0
    with pytest.raises(ld.StoreHeld):
        loader(day, late)


def test_a_hold_file_that_cannot_be_read_says_the_cure_too(held_store, tmp_path):
    loader, day, late = held_store
    da.hold_path(tmp_path / "daily").write_text("{half")
    why = loader.available(day, late)
    assert CURE in why and len(why) <= 200 and "changed" not in why


def test_the_heartbeat_says_held_at_once_and_the_event_comes_at_the_deadline(tmp_path, monkeypatch):
    k = date(2026, 12, 22)
    why = da.held_reason({"values": 506})
    state = {"e": ld.StoreHeld(why)}

    def load(day, now):
        raise state["e"]

    load.available = lambda day, now: why
    ev: list = []
    p, _, clock = _path(tmp_path, None, load=load, now=_at(k, time(21, 30)), events=ev)
    rule = SimpleNamespace(name="trend_momentum", strategy=SimpleNamespace(decision_day=None))
    monkeypatch.setattr(ld.LiveDaily, "active", lambda self: [rule])
    monkeypatch.setattr(ld.LiveDaily, "decision", lambda self, name, k: None)
    p.after_close(k)
    [late] = p.status()["data_late"]
    assert late["held"] is True and late["session"] == str(k) and CURE in late["why"]
    assert CURE in p.status()["note"] and "run ./scripts/fetch_daily.sh)" not in p.status()["note"]
    assert [x for x, _ in ev] == ["multi_day_waiting"] and CURE in ev[0][1]["why"]
    clock.t = _at(k + timedelta(days=1), time(3, 31))
    p.after_close(k)
    p.after_close(k)
    [body] = [b for x, b in ev if x == "multi_day_data_late"]
    assert body["held"] is True and CURE in body["why"]
    # the session without a decision
    p._no_decision("trend_momentum", k + timedelta(days=1), k)
    note = [b for x, b in ev if x == "multi_day_no_decision"][0]["note"]
    assert note == f"no decision today: {why}" and "not refreshed" not in note
    # confirmed: late as before, no longer held
    state["e"] = ld.DataNotReady("the daily fetch has not finished")
    p.after_close(k)
    assert "held" not in p.status()["data_late"][0]


def test_a_confirmation_before_the_deadline_ends_the_notice(tmp_path, monkeypatch):
    k = date(2026, 12, 22)
    p, _, _ = _path(tmp_path, None, load=lambda d, n: None, now=_at(k, time(21, 30)), events=[])
    p._late_check(k, "trend_momentum", "x", held=True)
    assert p._late
    p._late_check(k, "trend_momentum", "the daily fetch has not finished")
    assert not p._late


# ---------------------------------------------------------------- D8-3: the engine's fetch

TUE, WED = date(2026, 12, 22), date(2026, 12, 23)


class Night:
    """The engine awake from 21:00 ET on 22 Dec; a fetch ends with exit 4 while the hold is open, else it marks TUE."""

    def __init__(self, tmp_path):
        self.root, self.events = tmp_path, []
        self.t = datetime(2026, 12, 22, 21, 0, tzinfo=NY)
        self.loader = ld.StoreLoader(tmp_path, tmp_path / "universe.yaml", mode="today")
        (tmp_path / "daily").mkdir()
        script = tmp_path / "fake.py"
        script.write_text("import sys, json, pathlib\nd = pathlib.Path(sys.argv[1])\n"
                          "h = json.loads((d / 'check/revisions_hold.json').read_text())\n"
                          "if not h['confirmed_at']: sys.exit(4)\n(d / 'done').write_text('x')\n")
        self.fetch = ef.EngineFetch(
            lambda k, now, full=True: None if (tmp_path / "daily" / "done").exists() else "not finished",
            lambda d: d - timedelta(days=1), lambda d: d + timedelta(days=1), lambda d: time(15, 50),
            event=lambda k, b: self.events.append((self.t, k, b)), now=lambda: self.t,
            cmd=[sys.executable, str(script), str(tmp_path / "daily")], cwd=tmp_path, log_path=None,
            held=self.loader.held)
        self.fetch.wake("start")

    def until(self, *at):
        while self.t < datetime(*at, tzinfo=NY):
            self.fetch.step()
            if self.fetch.proc is not None:
                self.fetch.proc.wait(timeout=20)
            self.t += timedelta(minutes=1)

    def started(self):
        return [t for t, k, b in self.events if k == "daily_fetch" and b["state"] == "started"]


def test_nothing_is_started_while_held_and_the_confirmation_starts_one_fetch(tmp_path):
    n = Night(tmp_path)
    hold(tmp_path, n.t)
    n.until(2026, 12, 23, 13, 0)
    assert n.started() == []  # was: six, the last at 06:00 ET, each ending with exit 4
    da.confirm_hold(tmp_path / "daily", n.t)  # 19:00 in Berlin
    n.until(2026, 12, 23, 15, 50)
    assert len(n.started()) == 1 and n.started()[0] <= datetime(2026, 12, 23, 13, 1, tzinfo=NY)
    assert (tmp_path / "daily" / "done").exists()


def test_a_hold_the_engines_own_fetch_meets_is_said_and_not_tried_again(tmp_path):
    n = Night(tmp_path)
    n.until(2026, 12, 23, 3, 29)
    n.fetch.held = lambda: None  # opened by the running fetch itself
    hold(tmp_path, n.t)
    n.fetch.wake("late")
    n.t = datetime(2026, 12, 23, 3, 31, tzinfo=NY)
    n.fetch.step()
    n.fetch.held = n.loader.held
    n.fetch.proc.wait(timeout=20)
    n.until(2026, 12, 23, 9, 0)
    [body] = [b for _, k, b in n.events if k == "daily_fetch_failed"]
    assert body["exit"] == da.HOLD_EXIT and CURE in body["held"] and len(n.started()) == 1
    da.confirm_hold(tmp_path / "daily", n.t)
    n.until(2026, 12, 23, 9, 5)
    assert len(n.started()) == 2


def test_t9_2_the_confirmation_starts_the_count_afresh(tmp_path):
    """The session's fetches were used up before the hold: the confirmed prices still get theirs."""
    n = Night(tmp_path)
    n.until(2026, 12, 23, 3, 31)
    n.fetch.starts[str(TUE)] = ef.MAX_STARTS + 1
    hold(tmp_path, n.t)
    n.until(2026, 12, 23, 9, 0)
    before = len(n.started())
    da.confirm_hold(tmp_path / "daily", n.t)
    n.until(2026, 12, 23, 9, 5)
    assert len(n.started()) == before + 1 and n.fetch.starts == {str(TUE): 1}
    assert (tmp_path / "daily" / "done").exists()


def test_the_engine_gives_its_fetch_the_loaders_hold(tmp_path):
    loader = ld.StoreLoader(tmp_path, tmp_path / "u.yaml", mode="today")
    daily = SimpleNamespace(load=loader, prev_session=None, next_session=None, send_from=None)
    f = ef.for_engine(SimpleNamespace(daily=daily, store=None, now=None))
    hold(tmp_path, datetime.now(UTC))
    assert f.held().startswith(da.HELD)
