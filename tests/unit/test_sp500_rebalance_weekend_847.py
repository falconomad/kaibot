"""#847 (release step) and #846 (rows dated in the future): the S&P 500 quarterly rebalance of Mon 21 Dec 2026
(LNG and ROIV in, ARE and MOS out, in effect before that day's open; announced by S&P DJI on 4 Dec), across the
weekend of 18 to 21 Dec. Pins what the live daily path does with it; correct by design (see the comment on #847).

The membership is read by the decision's ROW, not by the clock. `Membership` (ingest/sp500_pit) is built on the
machine's date (`today`: the rows in force), but the decision core reads only `member[k]`, the mask row of the close it
decides on (engine/daily.DailyData.ok, `DailyView.ok`). Every clock the engine can run on (the Mac in Berlin, a UTC
container, New York) has `today >= k`, so the row of k is the same on any of them, and a row dated after k is never
read for k: no look-ahead, and the same answer the research runner gives on the same rows (decision 15, one core).

What happens, with trend_momentum (the only enabled rule; weekly, its fill session is the first of the week on a
Wednesday or later):

- Fri 18 Dec after the close: no decision (the next session, Mon 21, is not a fill session). Nothing is planned for
  Monday on Friday evening.
- Mon 21 Dec, 15:50 ET send: no new decision; the carry-over of the 16 Dec decision's short buys checks the rule's
  universe at k = Fri 18 Dec, the last close: ARE and MOS still members, LNG and ROIV not. A carried buy of ARE or MOS
  can go out that day (the one-session lag of a rule decided on closes), LNG and ROIV cannot.
- Tue 22 Dec send: the carry reads k = Mon 21: ARE and MOS are "not buyable: universe", LNG and ROIV can be.
- Tue 22 Dec after the close: the first decision after the change (fill Wed 23 Dec). A held ARE or MOS is out of the
  ranked universe, so it is sold ("rank", choice 4 / 6 of the pre-registration) at Wednesday's near close; LNG and
  ROIV are ranked like any member (on the full-index view; the narrow view of 288 never trades their SYMBOL@ASOF keys).

The change log has no announcement date, so the rule cannot use the 4 Dec announcement: its ten years of research do
not have it either, and live and research must read the same rows. The rows are planted here when the committed log
does not hold them yet (PR #1079 enters them); they are never written to the committed files."""

from __future__ import annotations

import dataclasses
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from kaibot.engine import daily_report as dr
from kaibot.engine.daily import DailyData, carry_targets, decide_after_close
from kaibot.ingest import nyse_sessions as ns
from kaibot.ingest import sp500_pit as pit
from kaibot.strategies.momentum import VERSIONS, TrendMomentum

D = date
ET, BERLIN = ZoneInfo("America/New_York"), ZoneInfo("Europe/Berlin")
FRI, MON, TUE, WED = D(2026, 12, 18), D(2026, 12, 21), D(2026, 12, 22), D(2026, 12, 23)
REBALANCE = pit.Change(MON, ("LNG", "ROIV"), ("ARE", "MOS"), "test: S&P DJI release of 4 Dec 2026 (PR #1079)")
IN, OUT = ("LNG", "ROIV"), ("ARE", "MOS")
# the store's keys: ARE outside the universe file (fetched 12 Nov as of STORE_DAY), MOS in it, the two additions as
# the night fetch after 21 Dec names them (the as-of date of their first session)
STORE_KEYS = {"ARE": "ARE@2026-11-05", "MOS": "MOS", "LNG": "LNG@2026-12-21", "ROIV": "ROIV@2026-12-21"}


def changes() -> list[pit.Change]:
    base = pit.read_changes()
    return base if any(c.date == MON for c in base) else [*base, REBALANCE]


def membership(today: date) -> pit.Membership:
    m = pit.Membership(changes(), pit.read_ticker_map(), pit.read_universe(), today)
    return m.attach([k for k in STORE_KEYS.values() if "@" in k])


def clock_dates(ts_et: datetime) -> set[date]:
    """The machine dates one instant has on the clocks the engine may run on (New York, a UTC container, the Mac)."""
    return {ts_et.astimezone(z).date() for z in (ET, UTC, BERLIN)}


# when the engine reads the membership around the weekend (ET): Friday's after-close step, the weekend, Monday's
# near-close send, Tuesday's send and Tuesday's after-close decision
CLOCKS = {
    "fri after close": datetime(2026, 12, 18, 20, 15, tzinfo=ET),
    "sat": datetime(2026, 12, 19, 12, 0, tzinfo=ET),
    "sun evening (Berlin is on Monday)": datetime(2026, 12, 20, 19, 0, tzinfo=ET),
    "mon send": datetime(2026, 12, 21, 15, 50, tzinfo=ET),
    "tue send": datetime(2026, 12, 22, 15, 50, tzinfo=ET),
    "tue after close (Berlin is on Wednesday)": datetime(2026, 12, 22, 20, 15, tzinfo=ET),
}


@pytest.mark.parametrize("when", list(CLOCKS))
def test_the_row_of_a_close_is_the_same_on_every_clock_and_a_later_row_is_never_read_for_it(when):
    for today in clock_dates(CLOCKS[when]):
        m = membership(today)
        fri = m.members_on(FRI)
        assert set(OUT) <= fri and not set(IN) & fri  # Friday's close: the old list, whatever the clock says
        if today < MON:  # #846: the announced row is entered but not in force yet
            assert [c.date for c in m.pending] == [MON]
            assert set(OUT) <= m.current() and not set(IN) & m.current()
        else:
            assert m.pending == []
            for d in (MON, TUE):
                assert set(IN) <= m.members_on(d) and not set(OUT) & m.members_on(d)
            # #846: the removed member keeps the key the store names (a held ARE is still found in the view)
            assert m.keys("ARE") == [STORE_KEYS["ARE"]] and m.keys("LNG") == [STORE_KEYS["LNG"]]


def test_the_live_mask_flips_at_the_row_of_21_dec_only():
    days = ns.sessions(D(2026, 12, 16), D(2026, 12, 24))
    cols = list(STORE_KEYS.values())
    for today in (MON, WED):  # Monday's send, the Mac's date at Tuesday's decision
        mask = membership(today).mask(np.array(days, dtype="datetime64[D]"), cols)
        for t, d in enumerate(days):
            old = d < MON
            assert [bool(x) for x in mask[t]] == [old, old, not old, not old], d
    # on Friday evening the 21 Dec row is not in force: rows up to 18 Dec are the same as on Monday
    fri = membership(FRI).mask(np.array(days[:3], dtype="datetime64[D]"), cols[:2])
    assert fri.all()


def test_trend_momentum_plans_nothing_on_friday_and_first_decides_after_the_close_of_22_dec():
    rule = VERSIONS["trend_momentum"]
    days = ns.sessions(D(2026, 12, 14), D(2026, 12, 31))
    decides = [(k, f) for k, f in zip(days, days[1:], strict=False) if rule.decision_day(k, f)]
    assert decides == [(D(2026, 12, 15), D(2026, 12, 16)), (TUE, WED), (D(2026, 12, 29), D(2026, 12, 30))]


@pytest.fixture(scope="module")
def data() -> DailyData:
    """The committed daily fixture on the sessions that end 24 Dec 2026, four of its stocks named ARE, MOS, LNG and
    ROIV, their membership the live mask (`Membership.mask` on the store's keys, Monday's clock)."""
    m, _ = dr.load_fixture()
    d = DailyData.from_market(m)
    days = ns.sessions(D(2023, 1, 1), D(2026, 12, 24))[-len(d.dates):]
    symbols = list(d.symbols)
    for old, new in zip(("P01", "P02", "P03", "P04"), STORE_KEYS, strict=True):
        symbols[symbols.index(old)] = new
    dates = np.array(days, dtype="datetime64[D]")
    member = np.array(d.member, dtype=bool, copy=True)
    live = membership(MON).mask(dates, list(STORE_KEYS.values()))
    for j, sym in enumerate(STORE_KEYS):
        member[:, symbols.index(sym)] = live[:, j]
    return dataclasses.replace(d, dates=dates, symbols=symbols, member=member)


def test_the_view_of_each_close_holds_that_closes_members(data):
    rule = TrendMomentum()
    for k_day, members in ((FRI, OUT), (MON, IN), (TUE, IN)):
        v = data.view(data._row[k_day])
        _, ok, _ = rule.signals(v)
        assert {s for s in STORE_KEYS if ok[v.col(s)]} == set(members), k_day


def test_friday_decides_nothing_and_tuesday_sells_a_held_removed_member(data):
    rule, held = TrendMomentum(), {"ARE": 10.0, "MOS": 10.0, "P00": 10.0}
    assert decide_after_close(rule, data, data._row[FRI], MON, held) is None
    assert decide_after_close(rule, data, data._row[MON], TUE, held) is None
    tl = decide_after_close(rule, data, data._row[TUE], WED, held)
    assert tl is not None and tl.session == WED
    sell = tl.features["sell"]
    assert sell.get("ARE") == "rank" and sell.get("MOS") == "rank"  # out of the ranked universe: sold Wednesday
    assert "ARE" not in tl.features["buy"] and "MOS" not in tl.features["buy"]
    assert set(tl.features["sell_when"]) == set(held)


def test_monday_carries_on_fridays_list_and_tuesday_on_mondays(data):
    """The carry-over of the 16 Dec decision's buys: Monday's send reads k = Fri 18 Dec (ARE and MOS still members,
    LNG and ROIV not), Tuesday's reads k = Mon 21 Dec (the new list)."""
    rule = TrendMomentum()
    fill_i = data._row[D(2026, 12, 16)]
    plan = [(s, 10, "buy") for s in STORE_KEYS]
    for k_day, carried, out in ((FRI, OUT, IN), (MON, IN, OUT)):
        _, note = carry_targets(rule, "trend_momentum", plan, {}, data, fill_i, data._row[k_day], {})
        assert {s for s, *_ in note["carried"]} == set(carried), k_day
        assert {s: note["skipped"][s] for s in out} == {s: "not buyable: universe" for s in out}, k_day
