"""Audit 8, round 6: the engine off for seven evenings or more.

Before: `LiveDaily._lookback` knew the run was deciding before the gap only from a record in the last 7 closes. After a
longer gap the missed weekly decision was neither taken nor journalled as lost, and an unsent decision from before the
gap was sent instead. The table is on the real NYSE calendar (trend_momentum, back on Mon 4 Jan 2027); the path tests
run the live daily path on SimBroker (the harness of test_d6_2_held_split_suspect.py)."""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace

import pytest
import test_d6_2_held_split_suspect as X
import test_live_daily as T

from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import DailyData
from kaibot.engine.journal import Journal
from kaibot.ingest import nyse_sessions as ny
from kaibot.strategies import momentum as mom

TREND, BAND = mom.VERSIONS["trend_momentum"], mom.VERSIONS["mom_12_1_band"]
JAN4, DEC29, DEC22, DEC15 = date(2027, 1, 4), date(2026, 12, 29), date(2026, 12, 22), date(2026, 12, 15)


def _step(d: date, s: int) -> date:
    d += timedelta(days=s)
    while not ny.is_session(d):
        d += timedelta(days=s)
    return d


def _evenings(a: date, b: date) -> list[date]:
    return [a + timedelta(days=n) for n in range((b - a).days + 1) if ny.is_session(a + timedelta(days=n))]


def _rec(d: date, run=7, rule="r", **kw):
    return {"run_id": run, "strategy": rule, "session": str(d), "fill_session": str(_step(d, 1)), "target": None, **kw}


class _Live(ld.LiveDaily):
    """The look-back alone: the real methods and a real journal, the real calendar, no broker."""

    def __init__(self, path, recs=(), strategy=TREND, now=datetime(2027, 1, 4, 14, 40, tzinfo=ld.NY)):
        self.now, self.events, self.reads = (lambda: now), [], 0
        self.journal = Journal(path / "j.sqlite", now=self.now)
        for b in recs:
            self.journal.append("md_decision", b)
        self.account = SimpleNamespace(run_id=lambda: 7, book_ended=lambda: False)
        self.event = lambda k, b: self.events.append((k, b))
        self.next_session = lambda d: _step(d, 1)
        self.active = lambda: [SimpleNamespace(name="r", strategy=strategy)]

    def prev_session(self, d):
        self.reads += 1
        return _step(d, -1)

    def lost(self):
        return [(b["session"], b["why"]) for *_, b in self.journal.entries(kinds=("md_decision_lost",))]


NEWER = "a newer decision day replaced it"


@pytest.mark.parametrize("last, lost", [
    (date(2026, 12, 28), []), (date(2026, 12, 24), []), (date(2026, 12, 23), []), (DEC22, []),
    (date(2026, 12, 21), [DEC22]), (date(2026, 12, 18), [DEC22]), (date(2026, 12, 14), [DEC22, DEC15])])
def test_back_on_4_january_the_29_december_decision_is_taken_whatever_the_gap(tmp_path, last, lost):
    live = _Live(tmp_path, [_rec(d) for d in _evenings(date(2026, 12, 1), last)])
    for _ in range(3):  # again at later ticks: nothing twice
        assert live._lookback(JAN4) == {DEC29: {"r"}}
    assert live.lost() == [(str(d), NEWER) for d in lost]
    assert [k for k, _ in live.events] == ["multi_day_decision_lost"] * len(lost)


@pytest.mark.parametrize("back, due", [(date(2026, 12, 31), DEC29), (JAN4, DEC29), (date(2027, 1, 5), DEC29),
                                       (date(2027, 1, 6), None), (date(2027, 1, 7), date(2027, 1, 5))])
def test_what_is_due_depends_on_the_return_and_not_on_the_length_of_the_gap(tmp_path, back, due):
    """Back on 6 Jan, the evening before (5 Jan) is itself the decision day: `catch_up` takes it, 29 Dec is lost."""
    live = _Live(tmp_path, [_rec(d) for d in _evenings(date(2026, 12, 1), date(2026, 12, 18))])
    assert live._lookback(back) == ({due: {"r"}} if due else {})
    assert (str(DEC29) in dict(live.lost())) is (due != DEC29)


def test_a_monthly_decision_beyond_five_sessions_is_lost_and_not_made_up(tmp_path):
    days = [d for d in _evenings(date(2026, 11, 2), date(2027, 1, 15)) if BAND.decision_day(d, _step(d, 1))]
    d = days[-1]
    back = d
    for _ in range(9):
        back = _step(back, 1)
    live = _Live(tmp_path, [_rec(x) for x in _evenings(date(2026, 12, 1), _step(d, -1))], BAND)
    assert live._lookback(back) == {} == live._lookback(back)
    assert live.lost() == [(str(d), "no daily prices within 5 sessions")]


def test_a_very_long_gap_is_bounded(tmp_path):
    live = _Live(tmp_path, [_rec(d) for d in _evenings(date(2026, 1, 5), date(2026, 3, 2))])
    assert live._lookback(JAN4) == {DEC29: {"r"}}
    assert live.reads <= ld.LOST_LOOKBACK and 3 <= len(live.lost()) <= 5
    n = live.lost()
    assert live._lookback(date(2027, 1, 5)) == {DEC29: {"r"}} and live.lost() == n  # the next day: nothing older


def test_a_new_run_a_new_journal_and_a_rule_that_was_off_have_nothing_to_make_up(tmp_path):
    old = _evenings(date(2026, 12, 1), date(2026, 12, 18))
    off = _evenings(date(2026, 12, 21), date(2026, 12, 31))
    cases = {"new journal": [], "another run": [_rec(d, run=6) for d in old],
             "first evening": [_rec(d, run=6) for d in old] + [_rec(date(2026, 12, 31))],
             "another rule only": [_rec(d, rule="x") for d in old],
             "switched off, another rule on": [_rec(d) for d in old] + [_rec(d, rule="x") for d in off]}
    for name, recs in cases.items():
        (tmp_path / name).mkdir()
        live = _Live(tmp_path / name, recs)
        assert live._lookback(JAN4) == {} and live.lost() == [], name
    (tmp_path / "again").mkdir()
    live = _Live(tmp_path / "again", [_rec(d) for d in old])
    live.journal.append("md_reenabled", {"rule": "r", "ts": "2027-01-04T14:00:00+00:00"})  # retired in between
    assert live._lookback(JAN4) == {} and live.lost() == []


def test_two_rules_off_together_are_both_made_up_also_after_the_first_was(tmp_path):
    old = _evenings(date(2026, 12, 1), date(2026, 12, 18))
    live = _Live(tmp_path, [_rec(d, rule=r) for d in old for r in ("r", "x")] + [_rec(DEC29, rule="x", late=True)])
    assert live._lookback(JAN4) == {DEC29: {"r"}}


# ---------------------------------------------------------------- the whole path on SimBroker
I0 = X.I0


class Killed(BaseException):
    pass


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("gap")
    uni, _ = T._stamped_store(root)
    m, _ = dr.load_store(root, uni, "today", "2000-01-01", "2100-01-01")
    full = DailyData.from_market(m)
    days = [i for i in range(I0 + 5, I0 + 60) if X.S.decision_day(full.day(i), full.day(i + 1))]
    return full, root, uni, days


@pytest.fixture(autouse=True)
def _quiet():
    logging.disable(logging.CRITICAL)
    yield
    logging.disable(logging.NOTSET)


def _harness(world, tmp_path, last: int):
    """The engine up from I0 to the evening of session `last`."""
    full, root, uni, _ = world

    class H(X._H):
        def __init__(self):
            self.root, self.uni = root, uni
            T.Harness.__init__(self, full, X.S, ld.live_builder(X.S, X.momentum_limits(X.S, T.POL, 100.0)), tmp_path)

    h = H()
    h.evening(I0 - 1)
    for i in range(I0, last + 1):
        h.session(i)
    return h


def _bodies(h, kind):
    return [b for *_, b in h.journal.entries(kinds=(kind,))]


@pytest.mark.parametrize("missed", [6, 7, 12])
def test_the_missed_weekly_decision_is_taken_and_sent_late_after_any_gap(world, tmp_path, missed):
    full, *_, days = world
    kd = days[4]
    back = kd + 4  # three closes after the decision day's: as 29 Dec -> 4 Jan
    h = _harness(world, tmp_path, back - 1 - missed)
    h.restart()
    h.session(back)
    dec = h.decision(full.day(kd))
    assert dec is not None and dec["late"] is True and dec["target"] is not None
    (send,) = [b for b in _bodies(h, "md_send") if b["session"] == str(full.day(back))]
    assert (send["decided"], send["late_of"]) == (str(full.day(kd)), str(full.day(kd + 1)))
    assert h.orders_on(full.day(back))
    want = [str(full.day(k)) for k in reversed(days[:4]) if k > back - 1 - missed]
    assert [b["session"] for b in _bodies(h, "md_decision_lost")] == want
    h.session(back + 1)
    assert [b["session"] for b in _bodies(h, "md_decision_lost")] == want  # once


def test_killed_in_the_middle_of_making_up_it_goes_on_at_the_next_start(world, tmp_path):
    """The previous evening's record is written, the missed decision's is not: before, the new record alone was the
    look-back's anchor and the decision was gone."""
    full, *_, days = world
    kd, back = days[3], days[3] + 4
    h = _harness(world, tmp_path, back - 13)
    h.restart()
    real = h.journal.append

    def append(kind, body, *a, **k):
        if kind == "md_decision" and body["session"] == str(full.day(kd)):
            raise Killed
        return real(kind, body, *a, **k)

    h.journal.append = append
    h.clock.set(T._at(full.day(back), time(9, 29)))
    with pytest.raises(Killed):
        h.live.catch_up(full.day(back))
    assert h.decision(full.day(back - 1)) is not None and h.decision(full.day(kd)) is None
    lost = _bodies(h, "md_decision_lost")
    h.restart()
    h.session(back)
    assert h.decision(full.day(kd))["late"] is True and h.orders_on(full.day(back))
    assert _bodies(h, "md_decision_lost") == lost and len(lost) == len({b["session"] for b in lost})


def _unsent_with_sales(world, tmp_path):
    """A world whose last evening is a decision day whose list sells and buys, and never sent."""
    full, *_, days = world
    for n, k in enumerate(days[1:6]):
        (tmp_path / str(n)).mkdir()
        h = _harness(world, tmp_path / str(n), k)
        tl = ld.target_from_json(h.decision(full.day(k))["target"])
        held = h.account.held(X.S.name)
        if ld.decided_sales(tl, held) and set(tl.weights) - set(held):
            return h, k, tl, held
    pytest.fail("the fixture has no such decision")


def test_a_replaced_decision_sends_its_sales_and_never_its_buys(world, tmp_path):
    """The decision of day k was never sent; the next decision day's prices are not in. Its exits go out, its buys do
    not; the day after, with the prices, the newer decision is taken and sent."""
    full, *_ = world
    h, k, tl, held = _unsent_with_sales(world, tmp_path)
    newer, back = k + 5, k + 8
    assert X.S.decision_day(full.day(newer), full.day(newer + 1))
    h.restart()
    load, blocked = h.live.load, [True]

    class Load:
        def __call__(self, d, now):
            if blocked[0] and d == full.day(newer):
                raise ld.DataNotReady("not in yet")
            return load(d, now)

        def __getattr__(self, name):
            return getattr(load, name)

    h.live.load = Load()
    h.session(back)
    sales = ld.decided_sales(tl, held)
    (send,) = [b for b in _bodies(h, "md_send") if b["session"] == str(full.day(back))]
    assert {s: w for s, q, p, w in send["targets"] if q == 0} == sales and not send.get("late_of")
    assert h.orders_on(full.day(back)) == sorted((s, "sell") for s in sales)
    skipped = [b["skipped"] for n, b in h.events if n == "multi_day_carry" and b["session"] == str(full.day(back))]
    assert skipped == [{s: NEWER for s in tl.weights if s not in held}]
    blocked[0] = False
    h.session(back + 1)
    (send,) = [b for b in _bodies(h, "md_send") if b["session"] == str(full.day(back + 1))]
    assert send["decided"] == str(full.day(newer)) and "equity" in send


def test_an_unsent_decision_no_decision_day_has_replaced_is_still_sent_whole(world, tmp_path):
    full, *_ = world
    h, k, tl, held = _unsent_with_sales(world, tmp_path)
    h.restart()
    h.session(k + 3)
    (send,) = [b for b in _bodies(h, "md_send") if b["session"] == str(full.day(k + 3))]
    assert send["late_of"] == str(full.day(k + 1)) and any(p == "buy" for _, _, p, _ in send["targets"])
