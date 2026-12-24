"""Engine audit A3, D1: the run's own caps hold at the send, not only the hard ceilings.

Before: `book_room` was asked with BOOK_HARD_CEILINGS (gross 99%). The builder counts the plan's sales as filled, and
Careful and Balanced have spare cash, so while the sales did not fill the buys went out on top of the old names: 93%
invested at Careful (cap 30%) with every sale refused. Now `gate.send_limits`: the tighter of the run's own caps (the
level's or a Custom profile's), with one point of equity for the price move since the sizing close, and the ceilings.
"""

from __future__ import annotations

import math
from dataclasses import fields, replace
from datetime import timedelta

import pytest
from test_a6_r6_1_book_at_send import _fake
from test_presend_gate import NOW, POL, Quoted, data  # noqa: F401  (the module's fixture)

import kaibot.strategies.momentum as mom
from kaibot.broker.protocol import BrokerError
from kaibot.engine import live_daily as ld
from kaibot.risk.gate import (
    BOOK_FLOORS,
    BOOK_HARD_CEILINGS,
    CUSTOM_PAPER_CEILINGS,
    SEND_DRIFT_PCT,
    BookLimits,
    send_limits,
)
from kaibot.risk.profiles import rule_book_limits

S = mom.VERSIONS["trend_momentum"]
LEVELS = {"conservative": (31.0, 11.0), "balanced": (61.0, 16.0), "aggressive": (100.0, 20.0)}


def _limits(level):
    return ld.live_limits(S, POL, rule_book_limits(S.name, level, research=True))


@pytest.mark.parametrize("level", LEVELS)
def test_a_levels_caps_get_one_point_and_never_pass_the_ceiling(level):
    lim, got = _limits(level), send_limits(_limits(level))
    gross, name = LEVELS[level]
    assert SEND_DRIFT_PCT == 1.0
    assert got.max_gross_pct == got.max_overnight_pct == gross and got.max_name_pct == min(lim.max_name_pct + 1, name)
    assert got.max_sector_pct == 40.0 and got.min_cash_pct == 1.0  # already at the ceiling: no allowance
    assert (got.max_names, got.run_drawdown_end_pct) == (lim.max_names, lim.run_drawdown_end_pct)


def test_a_custom_runs_own_caps_bind_inside_the_paper_ceilings():
    own = replace(CUSTOM_PAPER_CEILINGS, max_gross_pct=50.0, max_overnight_pct=50.0, max_name_pct=25.0,
                  max_sector_pct=60.0, min_cash_pct=10.0)
    got = send_limits(own, CUSTOM_PAPER_CEILINGS)
    assert (got.max_gross_pct, got.max_name_pct, got.max_sector_pct, got.min_cash_pct) == (51.0, 26.0, 61.0, 9.0)
    assert send_limits(CUSTOM_PAPER_CEILINGS, CUSTOM_PAPER_CEILINGS) == CUSTOM_PAPER_CEILINGS
    assert send_limits(own).max_name_pct == 20.0  # not proven paper: the hard ceilings


def test_a_cap_of_zero_stays_zero_and_bad_numbers_are_refused():
    assert send_limits(replace(BookLimits(), max_overnight_pct=0.0)).max_overnight_pct == 0.0
    for bad in (math.nan, math.inf, -1.0, None, True):
        with pytest.raises(ValueError):
            send_limits(replace(BookLimits(), max_gross_pct=bad))


def test_the_send_limits_are_never_looser_than_the_ceilings_and_a_point_from_the_level():
    hyp = pytest.importorskip("hypothesis")
    st = hyp.strategies

    @hyp.settings(max_examples=300, deadline=None)
    @hyp.given(vals=st.fixed_dictionaries({f.name: st.floats(0, 100) for f in fields(BookLimits)}),
               ceil=st.sampled_from([BOOK_HARD_CEILINGS, CUSTOM_PAPER_CEILINGS]))
    def prop(vals, ceil):
        lim = BookLimits(**vals)
        got = send_limits(lim, ceil)
        for f in fields(BookLimits):
            a, g, c = getattr(lim, f.name), getattr(got, f.name), getattr(ceil, f.name)
            if f.name in BOOK_FLOORS:
                assert g >= c and g >= a - SEND_DRIFT_PCT - 1e-9
            else:
                assert g <= c and g <= a + SEND_DRIFT_PCT + 1e-9

    prop()


def test_the_room_is_measured_at_the_runs_own_limits():
    fake = _fake({"trend_momentum": {"D": (290.0, 100.0)}}, {}, {})  # 29% held
    state = {"equity": 100_000.0, "sectors": {}, "session": None, "limits": send_limits(_limits("conservative"))}

    def price(s, side):
        return 100.0

    assert ld.LiveDaily._book_room(fake, "B", state, price) == (pytest.approx(2_000.0), "gross")
    # the question "and once D's working sale of 200 fills": then the name cap binds. What a sale has filled is gone
    # already, what a buy has filled is held, booked or not
    fake._unbooked = lambda: [("D", "sell", 0.0, 200.0)]
    assert ld.LiveDaily._book_room(fake, "B", state, price) == (pytest.approx(2_000.0), "gross")
    assert ld.LiveDaily._book_room(fake, "B", state, price, sold=True) == (pytest.approx(11_000.0), "name")
    fake._unbooked = lambda: [("D", "sell", 200.0, 0.0)]
    assert ld.LiveDaily._book_room(fake, "B", state, price) == (pytest.approx(11_000.0), "name")
    fake._unbooked = lambda: [("C", "buy", 5.0, 5.0)]
    assert ld.LiveDaily._book_room(fake, "B", state, price) == (pytest.approx(1_000.0), "gross")


class _Day(Quoted):
    """Quotes and prompt fills at the session's real close, or (`move`) at the prior close moved by that share."""

    move: float | None = None

    def quoted(self, i, s):
        if self.move is None:
            return float(self.d.raw_c[i, self.d.col(s)])
        return super().quoted(i, s) * (1 + self.move)


def _run(data, level, path, refuse=None, prompt=False, move=None):  # noqa: F811
    """The live path on the repo's fixture; `refuse(day)`: the venue refuses the sales of that day. `prompt`: it
    fills each sale at once, as Alpaca paper does with a DAY market order (SimBroker waits for the closing print).
    Returns (the highest share invested right after a buy filled, the orders, the withheld reasons)."""
    from kaibot.engine.live_daily import NY

    path.mkdir()
    h = _Day(data, S, ld.live_builder(S, _limits(level)), path)
    h.move = move
    if refuse is not None:
        orig = h.broker.submit

        def submit(req):
            if req.side == "sell" and refuse(h.clock().astimezone(NY)):
                raise BrokerError(403, "rejected", "rejected")
            return orig(req)

        h.broker.submit = submit
    if prompt:
        sent = h.broker.submit

        def filled(req):
            got = sent(req)
            if req.side == "sell":
                o, now = h.broker.orders[got["id"]], h.clock()
                px = h.quoted(data.index_of(now.astimezone(NY).date()), req.symbol)
                h.broker._fill(o, o, float(o["qty"]), px, now)
            return got

        h.broker.submit = filled
    peak, mark = [], h.mark

    def seen(i):
        n = sum(o["side"] == "buy" for o in h.broker.orders.values())
        r = mark(i)
        v = sum(float(p["qty"]) * float(data.px[i, data.col(k)]) for k, p in h.broker.positions().items())
        peak.append((v / (v + h.broker.cash) * 100, n, str(data.day(i))))
        return r

    h.mark = seen
    h.run()
    orders = [(o["symbol"], o["side"], float(o["qty"])) for o in h.broker.orders.values()]
    held = [b["why"] for *_, b in h.journal.entries(kinds=("md_withheld",))]
    return peak, orders, held


@pytest.mark.parametrize(("level", "most"), [("conservative", 34.0), ("balanced", 64.0)])
def test_sales_that_never_fill_do_not_let_the_buys_past_the_levels_cap(data, tmp_path, level, most):  # noqa: F811
    """Before: 93.0% (Careful) and 99.0% (Balanced). What is over the cap now is the old names' own rise."""
    peak, _, held = _run(data, level, tmp_path / "r", refuse=lambda now: True)
    assert max(peak)[0] <= most, max(peak)
    assert any("gross ceiling" in w or "overnight ceiling" in w for w in held)


@pytest.mark.parametrize("move", [None, 0.03, -0.03])
@pytest.mark.parametrize("level", LEVELS)
def test_when_the_sales_fill_the_orders_are_what_they_were(data, tmp_path, monkeypatch, level, move):  # noqa: F811
    """No planned buy is refused for the day's own price move (the fixture's real closes; every session quoted 3% above
    or below the sizing close): once the sales fill, a minute later, the same buys go out whole. The live prices used
    to be set against the last close's equity, so a rise alone filled the cap."""
    _, now, _ = _run(data, level, tmp_path / "now", prompt=True, move=move)
    monkeypatch.setattr(ld.LiveDaily, "_book_room", lambda self, *a, **k: (None, "name"))  # no check at all
    _, before, _ = _run(data, level, tmp_path / "before", prompt=True, move=move)
    assert sum(side == "buy" for _, side, _ in now) >= 10 and sorted(now) == sorted(before)


def test_a_buy_waits_whole_for_the_working_sales_instead_of_being_cut(data, tmp_path):  # noqa: F811
    """SimBroker fills at the closing print, so here the plan's sales work through the whole window: a buy that fits
    only once they fill is withheld whole (and carried), as the cash check does it (audit 6, R6-2)."""
    _, _, held = _run(data, "conservative", tmp_path / "r")
    assert held and all("until the working sales fill" in w for w in held)


# --------------------------------------------- the equity on the same prices as the book (audit A3, D1b)


def _q(bid, ask, age_s=1.0):
    return {"bp": bid, "ap": ask, "t": (NOW - timedelta(seconds=age_s)).isoformat()}


def _room(level, held, quotes, sym="B"):
    fake = _fake({"trend_momentum": held}, {}, {})
    state = {"equity": 100_000.0, "sectors": {}, "session": None, "limits": send_limits(_limits(level)),
             "quotes": quotes}

    def price(s, side):
        return quotes[s]["ap"] if s in quotes else held.get(s, (0, 100.0))[1]

    return ld.LiveDaily._book_room(fake, sym, state, price)


@pytest.mark.parametrize(("level", "names", "cap"), [("conservative", 5, 0.31), ("balanced", 11, 0.61),
                                                     ("aggressive", 18, 0.99)])
@pytest.mark.parametrize("move", [0.03, -0.03])
def test_a_days_move_changes_the_book_and_the_equity_together(level, names, cap, move):
    held = {f"H{i}": (50.0, 100.0) for i in range(names)}
    px = 100 * (1 + move)
    room, what = _room(level, held, {s: _q(px, px) for s in held})
    invested = names * 50 * px
    assert what == "gross" and room == pytest.approx(cap * (100_000 - names * 5_000 + invested) - invested)


@pytest.mark.parametrize("quote", [_q(108.0, 108.0, 3600), _q(130.0, 130.0), _q(60.0, 60.0), _q(92.0, 92.0, 3600),
                                   _q(100.0, 200.0), _q(0.0, 108.0), _q(108.0, 95.0)])
@pytest.mark.parametrize("sym", ["B", "H0"])
def test_a_doubtful_price_of_a_holding_never_makes_room(quote, sym):
    held = {f"H{i}": (50.0, 100.0) for i in range(5)}
    level = {s: _q(100.0, 100.0) for s in held}
    assert _room("conservative", held, level | {"H4": quote}, sym)[0] <= _room("conservative", held, level, sym)[0]
