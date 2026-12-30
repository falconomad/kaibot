"""#2024: the revision hold (#1526) is for a mass change of prices and for old history rewritten, not for the vendor's
nightly settlement of recent volumes (about 500 values a night, 15 to 22 Dec 2026: volume by up to 12.4 %, vwap by up
to 0.022 %, on bars 1 to 6 sessions old), which held the store on the hold's first night."""

from __future__ import annotations

import json
import random
from datetime import date, timedelta

import pyarrow as pa
import pytest
from daily_helpers import load_script
from test_revisions_1236 import DAYS, NOW, K, Vendor, args

from kaibot.ingest import daily_bars as db
from kaibot.ingest import data_alarms as da

SYMS = ["SPY", *(f"S{i:02d}" for i in range(50))]
REQS = [db.Request(s) for s in SYMS]
NIGHTS = DAYS[-5:]  # 7 to 11 Dec


class Bars(Vendor):
    """`change[(symbol, session)]`: field -> factor (or a value in a tuple) on the bar as first given."""

    def __init__(self):
        super().__init__()
        self.change: dict[tuple[str, date], dict] = {}
        self.adjusted_follows = True  # False: Alpaca's adjusted series keeps its old values

    def get(self, path, params=None):
        out = super().get(path, params)
        if "bars" in out and (self.adjusted_follows or params["adjustment"] == "raw"):
            sym = path.split("/")[3]
            for b in out["bars"]:
                for f, x in self.change.get((sym, date.fromisoformat(b["t"][:10])), {}).items():
                    b[f] = x[0] if isinstance(x, tuple) else b[f] * x
        return out

    def scale(self, syms, days, **fields):
        for s in syms:
            for d in days:
                self.change.setdefault((s, d), {}).update(fields)


def back(night: date, *ages: int) -> list[date]:
    """The sessions `ages` before the session of `night`."""
    have = [d for d in DAYS if d <= night]
    return [have[-1 - a] for a in ages]


@pytest.fixture
def store(tmp_path):
    """A store filled on the first night, and `run(n)`: the night job of NIGHTS[n] (exit code, report)."""
    fd, root, api = load_script(), tmp_path / "daily", Bars()

    def run(n, **kw):
        api.upto = NIGHTS[n]
        rc = fd.download(args(**kw), api, REQS, root, NOW + (NIGHTS[n] - K))
        return rc, json.loads(db.revisions_report_path(root).read_text())

    assert run(0)[0] == 0
    return root, api, run


def settle(api, night: date, rng: random.Random):
    """One real night: most keys' volume of 1 to 6 sessions ago by 0.0001 to 0.13 %, one by 12.4 %, some vwaps."""
    for s in SYMS:
        for a in rng.sample(range(1, 7), 2):
            api.scale([s], back(night, a), v=1 + rng.choice((-1, 1)) * rng.uniform(1e-6, 1.3e-3))
        api.scale([s], back(night, 1), vw=1 + rng.choice((-1, 1)) * rng.uniform(1e-6, 2.2e-4))
    api.scale([SYMS[7]], back(night, 2), v=1.124)


@pytest.mark.parametrize("incremental", [False, True])
def test_the_nightly_settlement_never_holds_and_is_still_recorded(store, incremental, capsys):
    root, api, run = store
    rng = random.Random(1526)
    seen = 0
    for n in range(1, len(NIGHTS)):
        settle(api, NIGHTS[n], rng)
        if n == 3:  # the two price corrections of the real file
            api.scale(["S01"], back(NIGHTS[n], 1), o=1 - 0.01 / 658.72)
            api.scale(["S02"], back(NIGHTS[n], 2), h=1 - 0.02 / 78.41)
        rc, rep = run(n, incremental=incremental)
        assert rc == 0 and rep["verdict"] == "OK" and da.active_hold(root) is None
        assert rep["values"] > 5 * db.REVISION_ALARM and rep["counted"] == (2 if n == 3 else 0)
        assert rep["routine"] == rep["values"] - rep["counted"] and len(rep["keys"]) == len(SYMS)
        assert rep["counted_keys"] == (["S01", "S02"] if n == 3 else [])
        assert db.read_complete(root)["through"] == NIGHTS[n].isoformat()
        seen += rep["values"]
        assert len(db.read_revisions(root)) == seen  # every one is in revisions.csv, as before
    out = capsys.readouterr().out
    assert "routine" in out and "WARNING: Alpaca" not in out and "HELD" not in out


def held(root, rc, rep, night=NIGHTS[0]):
    return rc == da.HOLD_EXIT and rep["verdict"] == "ALARM" and da.active_hold(root)["values"] == rep["counted"] \
        and db.read_complete(root)["through"] == night.isoformat()


@pytest.mark.parametrize("field", ["o", "h", "l", "c"])
def test_a_mass_price_revision_holds_however_small_and_recent(store, field):
    root, api, run = store
    api.scale(SYMS[:21], back(NIGHTS[1], 1), **{field: 1.0001})
    rc, rep = run(1)
    assert held(root, rc, rep) and rep["counted"] == 21


def test_twenty_price_changes_do_not_hold(store):
    root, api, run = store
    api.scale(SYMS[:20], back(NIGHTS[1], 1), c=1.01)
    rc, rep = run(1)
    assert rc == 0 and rep["counted"] == 20 and da.active_hold(root) is None


@pytest.mark.parametrize("fields", [{"v": 1.0001}, {"vw": 1.0001}, {"c": 1.0001}])
def test_old_bars_rewritten_hold_even_by_a_hair(store, fields):
    """Older than the settling window when it was stored: settled long ago, so any change is history rewritten."""
    root, api, run = store
    api.scale(["S01"], back(NIGHTS[0], *range(10, 31)), **fields)
    rc, rep = run(1)
    assert held(root, rc, rep) and rep["counted"] == 21 and da.active_hold(root)["keys"] == ["S01"]


def test_the_settling_window_is_the_last_ten_sessions_stored(store):
    root, api, run = store
    api.scale(SYMS, back(NIGHTS[0], 9), v=1.01)
    assert run(1)[1]["counted"] == 0
    api.scale(SYMS, back(NIGHTS[1], 10), v=1.02)
    rc, rep = run(2)
    assert held(root, rc, rep, NIGHTS[1]) and rep["counted"] == len(SYMS)


def test_a_late_fetch_after_an_outage_does_not_hold_on_the_settlement(store):
    """Four sessions missed: the age counts from when the bar was stored, for that is when its volume was young."""
    root, api, run = store
    api.scale(SYMS, back(NIGHTS[0], 0, 1, 2), v=1.03)
    rc, rep = run(4)
    assert rc == 0 and rep["routine"] == 3 * len(SYMS) and rep["counted"] == 0 and da.active_hold(root) is None


@pytest.mark.parametrize("fields", [{"v": 2.0}, {"v": 0.5}, {"v": 1.5}, {"vw": 0.5}, {"vw": 1.002},
                                    {"o": 0.5, "h": 0.5, "l": 0.5, "c": 0.5, "vw": 0.5, "v": 2.0}])
def test_a_split_like_change_of_recent_bars_holds(store, fields):
    root, api, run = store
    api.scale(SYMS[:21], back(NIGHTS[1], 1), **fields)
    rc, rep = run(1)
    assert held(root, rc, rep) and rep["counted"] == 21 * len(fields)


def test_a_mass_change_among_the_settlement_holds_and_names_only_what_counts(store, capsys):
    root, api, run = store
    settle(api, NIGHTS[1], random.Random(3))
    api.scale(["S03"], back(NIGHTS[0], *range(12, 33)), c=1.01)
    rc, rep = run(1)
    assert held(root, rc, rep) and rep["counted"] == 21 and rep["routine"] > 100
    hold = da.active_hold(root)
    assert hold["keys"] == ["S03"] and hold["key_count"] == 1 and hold["routine"] == rep["routine"]
    line = da.hold_line(hold)
    assert "21 stored value(s)" in line and "S03" in line and f"{rep['routine']} routine" in line
    assert "WARNING: Alpaca" in capsys.readouterr().out
    # the hold stays through quiet nights until a person confirms it
    assert run(2)[0] == da.HOLD_EXIT and da.active_hold(root)["at"] == hold["at"]


@pytest.mark.parametrize("old,new", [(None, 5.0), (5.0, None), (float("nan"), 5.0), (5.0, float("nan")), (0.0, 5.0),
                                     (5.0, 0.0), (5.0, float("inf")), (-5.0, 5.0)])
@pytest.mark.parametrize("field", ["v", "vw"])
def test_a_value_that_cannot_be_compared_counts(field, old, new):
    assert db.routine_revision({"date": "2026-12-10", "field": field, "old": old, "new": new}, "2026-12-01") is False


def test_what_is_routine():
    def routine(field, old, new, day="2026-12-10", since="2026-12-01"):
        return db.routine_revision({"date": day, "field": field, "old": old, "new": new}, since)

    assert routine("v", 1e6, 1.2e6) and routine("v", 1e6, 0.8e6) and routine("vw", 100.0, 100.1)
    assert not routine("v", 1e6, 1.21e6) and not routine("vw", 100.0, 100.11)
    assert not any(routine(f, 100.0, 100.0001) for f in ("o", "h", "l", "c", "n"))
    assert routine("v", 1e6, 1.001e6, day="2026-12-01") and not routine("v", 1e6, 1.001e6, day="2026-11-30")
    assert not routine("v", 1e6, 1.001e6, since=None)


def test_a_report_without_the_split_counts_everything(tmp_path):
    rep = db.write_revisions_report(tmp_path, NOW, {"AAA": 21})
    assert rep["verdict"] == "ALARM" and rep["counted"] == 21 and rep["counted_keys"] == ["AAA"]
    old = {"verdict": "ALARM", "values": 506, "keys": ["AAA"], "alarm_above": 20}
    assert da.hold_on_alarm(tmp_path, old, NOW + timedelta(days=1))["values"] == 506


def test_a_hold_of_before_stays_open(store):
    """The hold of 22 Dec, written by the older code: nothing here confirms it."""
    root, api, run = store
    doc = {"at": "2026-12-11T02:23:00+00:00", "values": 506, "keys": ["AAA"], "key_count": 407, "alarm_above": 20,
           "confirmed_at": None, "alarm_sent_at": None, "history": []}
    da.hold_path(root).parent.mkdir(parents=True, exist_ok=True)
    da.hold_path(root).write_text(json.dumps(doc))
    settle(api, NIGHTS[1], random.Random(4))
    rc, rep = run(1)
    assert rc == da.HOLD_EXIT and rep["verdict"] == "OK" and da.active_hold(root) == doc
    assert "506 stored value(s) of past bars in 407 key(s)" in da.hold_line(doc) and "routine" not in da.hold_line(doc)
    assert da.confirm_hold(root, NOW) is not None and run(1)[0] == 0


def test_a_bar_the_live_path_no_longer_reads_never_holds(tmp_path):
    """30 Dec 2026: 2,730 changes of three days of 2019, 2021 and 2022 held the store, and the weekly decision
    waited for a person. A rewritten bar inside the live window still holds, whatever its field, and so do the two
    values of an old bar that reach today's numbers: its close, and a volume the adjusted series did not follow."""
    from kaibot.engine.daily_view import StoreLoader

    # the live view of a session up to a month before the fetch starts after every bar left out here
    assert db.UNREAD_AFTER_DAYS >= StoreLoader.LOOKBACK_DAYS + 30
    edge = NOW.astimezone(db.ET).date() - timedelta(days=db.UNREAD_AFTER_DAYS)
    old, inside = edge - timedelta(days=1), edge
    stored = pa.table({"date": [old, inside, *DAYS[-12:]]})

    def rows(d):
        return [{"key": "A", "date": d.isoformat(), "field": f, "old": 10.0, "new": 20.0, "seen_at": NOW.isoformat()}
                for f in db.REVISION_FIELDS]

    n, both = len(db.REVISION_FIELDS), {old.isoformat(), inside.isoformat()}
    assert db.routine_count(stored, rows(old), both) == n - 1  # all but the close
    assert db.routine_count(stored, rows(old)) == n - 2  # the volume too, when nothing vouches for it
    assert db.routine_count(stored, rows(inside), both) == 0
    rep = db.write_revisions_report(tmp_path, NOW, {"A": 2730}, {"A": 2730})
    assert rep["verdict"] == "OK" and rep["values"] == 2730 and da.hold_on_alarm(tmp_path, rep, NOW) is None


@pytest.mark.parametrize("raw, ref, together", [
    (1.05, 1.05, True), (1.05, 1.0, False), (1.05, 1.0505, True), (1.05, 1.052, False),
    (1.0, 1.05, False),  # only the adjusted series moved
    (0.0, 0.0, False), (float("nan"), 1.0, False), (1.05, float("nan"), False)])
def test_an_old_volume_is_left_out_only_when_both_series_moved_together(raw, ref, together):
    d = DAYS[0]

    def t(v):
        return pa.table({"date": [d], "v": [v]})

    # the adjusted series is on another basis (a later 4-for-1 split): only its change counts
    got = db.volume_moved_together(t(1e6), t(1e6 * raw), t(4e6), t(4e6 * ref))
    assert got == ({d.isoformat()} if together else set())
    assert db.volume_moved_together(t(1e6), t(1.05e6), None, t(4e6)) == set()
    assert db.volume_moved_together(t(1e6), t(1.05e6), t(4e6), None) == set()
    assert db.volume_moved_together(t(1e6), t(1.05e6), pa.table({"date": [DAYS[1]], "v": [4e6]}), t(4.2e6)) == set()


@pytest.mark.parametrize("age, fields, follows, holds", [
    (45, {"l": 0.9, "v": 5.0}, True, False),  # the night of 30 Dec
    (45, {"l": 0.9, "h": 1.1, "o": 1.01, "vw": 1.01}, False, False),
    (45, {"v": 1.05}, False, True),  # the split check would call every stock's old day another basis
    (45, {"c": 1.001}, True, True),
    (15, {"l": 0.9, "v": 5.0}, True, True)])
def test_a_download_with_old_days_rewritten_goes_on_by_itself(store, monkeypatch, age, fields, follows, holds):
    """The same through the whole download, with a short live window: every stock's bar of one day rewritten."""
    root, api, run = store
    monkeypatch.setattr(db, "UNREAD_AFTER_DAYS", 40)
    assert run(0, no_reference=False)[0] == 0  # the adjusted series, as stored on the live Mac
    api.adjusted_follows = follows
    api.scale(SYMS, back(NIGHTS[1], age), **fields)
    rc, rep = run(1, no_reference=False)
    assert rep["values"] == len(fields) * len(SYMS) == len(db.read_revisions(root))
    assert (da.active_hold(root) is not None) is holds and rc == (da.HOLD_EXIT if holds else 0)
    assert rep["counted"] == (rep["values"] if holds else 0)
