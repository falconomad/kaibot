"""R23-ENGINE-1 (audit loop, Dec 2026): a Custom rule's week and month limits read the closes as they were booked. After
a split booked a night late one of them is wrong (the old shares at the new price), so a true fall of 12% passed a 10%
limit, or a pot that lost nothing was held for the rest of the month. The close itself, the next session's start
equity, the statement and the pages keep the booked figure."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date

import pytest
from test_failsafe_drills import DAY1, DAY2, MD
from test_r22_peak_official_close import DAY3, DAY4, Drill, after, split

from kaibot.engine.ledger import Ledger
from kaibot.engine.owner_limits import past_of, paused
from kaibot.strategies import momentum as mom

TREND = mom.VERSIONS["trend_momentum"]
RULES = {"week": replace(TREND, week_loss=0.10), "month": replace(TREND, month_loss=0.10)}
WHY = {"week": "week_loss", "month": "month_loss"}
# the three sessions before the week or month ends, then the first three of the next one, and the session asked for
DAYS = {"week": ("2026-01-07", "2026-01-08", "2026-01-09", "2026-01-12", "2026-01-13", "2026-01-14", "2026-01-15"),
        "month": ("2026-03-27", "2026-03-30", "2026-03-31", "2026-04-01", "2026-04-02", "2026-04-06", "2026-04-07")}
C, D = 30, 50  # shares at 100 dollars each: 30% and 50% of the pot


def entries(days, c, d, *, on, booked, ratio, fills=()):
    """The journal of a book with C and D: `c`, `d` their closes, day by day; C's split of `ratio` with ex-date `on` is
    booked in the morning of `booked`."""
    out = [("run", {"run_id": 1, "amount": 10_000.0}),
           *(("fill", {"run_id": 1, "strategy": MD, "symbol": s, "side": "buy", "qty": q, "px": 100.0,
                       "session": days[0]}) for s, q in (("C", C), ("D", D)))]
    for day, pc, pd in zip(days, c, d, strict=False):
        if day == booked:
            out.append(("split", {"run_id": 1, "symbol": "C", "ratio": ratio, "ex_date": on,
                                  "ref": f"split:C:{on}:{ratio:g}"}))
        out += [("fill", {"run_id": 1, "strategy": MD, **f, "session": day}) for f in fills if f["ts"][:10] == day]
        out.append(("mark", {"run_id": 1, "session": day, "prices": {f"{MD}|C": pc, f"{MD}|D": pd}}))
    return out


def asked(kind, es, day=None):
    """What the limit says for the session after the last close, and each close's value as the limits read it."""
    b = Ledger.fold(es).book(1)
    past = past_of(b, MD)
    return paused(RULES[kind], past, date.fromisoformat(day or DAYS[kind][len(b.closes)])), [v for _, v in past.closes]


@pytest.mark.parametrize("kind", DAYS)
def test_a_true_fall_after_a_late_2_for_1_at_the_end_is_not_let_through(kind):
    """The period's last close reads 8,500 for 10,000. The next day D loses 24%: 12% of the pot, read as a rise."""
    days = DAYS[kind]
    es = entries(days, [100, 100, 50, 50], [100, 100, 100, 76], on=days[2], booked=days[3], ratio=2.0)
    assert asked(kind, es) == (WHY[kind], [10_000, 10_000, 10_000, 8_800])
    b = Ledger.fold(es).book(1)
    assert [c.close_equity_venue for c in b.closes] == [10_000, 10_000, 8_500, 8_800]  # as booked
    assert b.closes[3].start_equity == 8_500


@pytest.mark.parametrize("kind", DAYS)
def test_no_fall_after_a_late_reverse_split_at_the_end_is_no_pause(kind):
    """1-for-2: the last close reads 13,000 for 10,000, and the next day's true 10,000 was a fall of 23%."""
    days = DAYS[kind]
    es = entries(days, [100, 100, 200, 200], [100] * 4, on=days[2], booked=days[3], ratio=0.5)
    assert asked(kind, es) == (None, [10_000] * 4)
    lower = entries(days, [100, 100, 200, 200], [100, 100, 100, 76], on=days[2], booked=days[3], ratio=0.5)
    assert asked(kind, lower)[0] == WHY[kind]


@pytest.mark.parametrize("kind", DAYS)
def test_a_late_split_within_the_week_or_month(kind):
    """The close in question is one of the period's own: 2-for-1 looked like a fall of 15% and held the buys to its
    end; 1-for-2 hid a true one of 12% (it had recovered the day after)."""
    days = DAYS[kind]
    up = entries(days, [100, 100, 100, 50, 50], [100] * 5, on=days[3], booked=days[4], ratio=2.0)
    assert asked(kind, up) == (None, [10_000] * 5)
    down = entries(days, [100, 100, 100, 200, 200], [100, 100, 100, 76, 100], on=days[3], booked=days[4], ratio=0.5)
    assert asked(kind, down) == (WHY[kind], [10_000, 10_000, 10_000, 8_800, 10_000])


@pytest.mark.parametrize("kind", DAYS)
@pytest.mark.parametrize("ratio", [2.0, 0.5, 0.1])
def test_a_split_booked_two_nights_late_puts_both_closes_right(kind, ratio):
    days, px = DAYS[kind], 100 / ratio
    es = entries(days, [100, px, px, px, px], [100, 100, 100, 95, 100], on=days[1], booked=days[3], ratio=ratio)
    why, values = asked(kind, es)
    assert why is None and values == pytest.approx([10_000, 10_000, 10_000, 9_750, 10_000])


@pytest.mark.parametrize("kind", DAYS)
def test_an_official_close_read_after_the_split_was_booked_counts(kind):
    """The last minute said 50, the official close is 48: 60 true shares at it. A second entry corrects the first."""
    days = DAYS[kind]
    es = entries(days, [100, 100, 50], [100] * 3, on=days[2], booked=None, ratio=2.0)
    es.append(("split", {"run_id": 1, "symbol": "C", "ratio": 2.0, "ex_date": days[2], "ref": "split:C:x:2"}))
    for px in (49.0, 48.0):
        es.append(("official_close", {"run_id": 1, "session": days[2], "prices": {f"{MD}|C": px}}))
        assert asked(kind, es)[1] == [10_000, 10_000, 7_000 + 60 * px]


@pytest.mark.parametrize("kind", DAYS)
def test_shares_traded_at_the_new_price_are_not_split(kind):
    """On the split's day 10 more were bought at 50, or 10 sold: only the 30 held before it doubled."""
    days = DAYS[kind]
    for side, sign in (("buy", 1), ("sell", -1)):
        es = entries(days, [100, 100, 50, 50], [100] * 4, on=days[2], booked=days[3], ratio=2.0, fills=[
            {"symbol": "C", "side": side, "qty": 10, "px": 50.0, "ts": f"{days[2]}T19:00:00+00:00"}])
        assert asked(kind, es) == (None, [10_000] * 4), sign


@pytest.mark.parametrize("kind", DAYS)
def test_a_split_on_its_own_day_and_a_real_crash_are_read_as_booked(kind):
    days = DAYS[kind]
    es = entries(days, [100, 100, 100, 50], [100] * 4, on=days[3], booked=days[3], ratio=2.0)
    assert asked(kind, es) == (None, [10_000] * 4)
    crash = entries(days, [100, 100, 100, 50, 50], [100, 100, 100, 100, 100], on=days[3], booked=None, ratio=2.0)
    assert asked(kind, crash) == (WHY[kind], [10_000] * 3 + [8_500] * 2)  # half of C lost, no split
    wrong = entries(days, [100, 100, 100, 99, 50], [100, 100, 100, 76, 76], on=days[3], booked=days[4], ratio=2.0)
    assert asked(kind, wrong)[1][3] == 30 * 99 + 50 * 76 + 2_000  # listed as of that day, but at the old price


def test_what_the_ledger_books_is_as_before_and_only_the_limits_read_the_true_value():
    """The run without these limits: nothing of its book moves, whatever the split record holds beside it."""
    days = DAYS["month"]
    es = entries(days, [100, 100, 50, 50], [100, 100, 100, 76], on=days[2], booked=days[3], ratio=2.0)
    lg = Ledger.fold(es)
    want = json.dumps(lg.snapshot(1), sort_keys=True)
    past_of(lg.book(1), MD)
    assert json.dumps(lg.snapshot(1), sort_keys=True) == want  # reading changes nothing
    assert paused(TREND, past_of(lg.book(1), MD), date(2026, 4, 2)) is None  # neither limit is set
    plain = Ledger.fold([e for e in es if e[0] != "split"]).book(1)
    assert past_of(plain, MD).closes == tuple((c.session, c.close_equity_venue) for c in plain.closes)


@pytest.mark.parametrize("ratio", [2.0, 0.5])
def test_the_live_engine_reads_the_true_close_and_books_the_same_one(tmp_path, monkeypatch, ratio):
    """DAY2's split is listed on DAY3's morning. A restart, and the journal folded again, say the same."""
    d = Drill(tmp_path, monkeypatch, held=("A", "C"), paid=after(100 / ratio), listed={DAY3: [split("C", ratio)]})
    d.count("C", 60 * ratio)
    d.day(DAY2)
    d.evening(DAY2)
    booked = 4_000 + 6_000 / ratio
    closes = lambda: dict(d.eng.daily.account.past(MD).closes)  # noqa: E731
    assert closes()[DAY2] == pytest.approx(booked)  # nobody knows of the split yet
    d.day(DAY3, 0, 3)
    for _ in range(2):
        assert closes() == pytest.approx({DAY1: 10_000, DAY2: 10_000})
        c = d.book.closes[-1]
        assert (c.session, c.close_equity, c.close_equity_venue) == (DAY2, pytest.approx(booked), pytest.approx(booked))
        d.restart()
    d.day(DAY3, 3)
    d.evening(DAY3)
    d.day(DAY4, 0, 2)
    assert closes() == pytest.approx({DAY1: 10_000, DAY2: 10_000, DAY3: 10_000})
    again = Ledger.fold(d.eng.journal.entries()).book(d.w.rid)
    assert dict(past_of(again, MD).closes) == closes()
    row = [r for r in d.w.store.tables["ledger_day"] if r["session"] == DAY2][-1]
    assert row["close_equity"] == pytest.approx(booked)  # the statement and the pages
