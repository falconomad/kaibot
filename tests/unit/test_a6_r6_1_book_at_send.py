"""Audit 6, R6-1 (#1559), the remainder: the risk gate's book checks run on the live path at send time.

Before: `gate.evaluate` (gross, sector, overnight, gap) had no live caller; the multi-day book was limited by the
builder alone (sized at the previous close), then per order by the value cap, the cash budget and (#1706) the hard
per-name ceiling. Nothing re-checked the sector or the gross / overnight caps against the finished book.

Now `gate.book_room` (pure) gives the $ a buy may still add without taking the whole book (every rule's holdings
and working buys, at send-time prices) past BOOK_HARD_CEILINGS: per name, gross with the cash floor, overnight and
sector. The send step cuts a buy to the whole shares that fit, or withholds it. The gap scenario stays the
builder's (see `book_room`'s docstring for why a send-time copy would add nothing)."""

from __future__ import annotations

import dataclasses
import math

import pytest
from test_presend_gate import NOW, POL, Quoted, data  # noqa: F401  (the module's fixture)

from kaibot.engine import live_daily as ld
from kaibot.engine.daily import momentum_limits
from kaibot.engine.execution import PreSendGate
from kaibot.risk.gate import BOOK_HARD_CEILINGS, BookLimits, book_room

LIM = BOOK_HARD_CEILINGS  # name 20, gross 100 with a 1% floor (99), overnight 100, sector 40


def test_r6_1_book_room_empty_book_is_the_name_ceiling():
    room, why = book_room("A", 100_000.0, {}, {"A": "XLK"})
    assert room == pytest.approx(20_000.0) and why == "name_pct"


def test_r6_1_book_room_sector_binds():
    book = {"B": 15_000.0, "C": 20_000.0}
    room, why = book_room("A", 100_000.0, book, {"A": "XLK", "B": "XLK", "C": "XLK"})
    assert room == pytest.approx(5_000.0) and why == "sector_pct"


def test_r6_1_book_room_a_stock_without_a_sector_is_its_own_sector():
    book = {"B": 15_000.0, "C": 20_000.0}
    room, why = book_room("A", 100_000.0, book, {"B": "XLK", "C": "XLK"})
    assert room == pytest.approx(20_000.0) and why == "name_pct"


def test_r6_1_book_room_gross_binds_with_the_cash_floor():
    book = {f"S{i}": 16_000.0 for i in range(6)}  # 96%
    sectors = {f"S{i}": f"X{i}" for i in range(6)} | {"A": "XA"}
    room, why = book_room("A", 100_000.0, book, sectors)
    assert room == pytest.approx(3_000.0) and why == "gross_pct"


def test_r6_1_book_room_counts_what_the_name_already_holds():
    room, why = book_room("A", 100_000.0, {"A": 12_000.0}, {"A": "XLK"})
    assert room == pytest.approx(8_000.0) and why == "name_pct"


def test_r6_1_book_room_is_never_negative():
    room, _ = book_room("A", 100_000.0, {"A": 50_000.0}, {"A": "XLK"})
    assert room == 0.0


@pytest.mark.parametrize("eq", [math.nan, math.inf, 0.0, -1.0])
def test_r6_1_book_room_fails_closed_on_equity(eq):
    assert book_room("A", eq, {}, {}) == (0.0, "inputs_finite")


@pytest.mark.parametrize("v", [math.nan, math.inf, -1.0])
def test_r6_1_book_room_fails_closed_on_a_holding(v):
    assert book_room("A", 100_000.0, {"B": v}, {}) == (0.0, "inputs_finite")


def test_r6_1_book_room_property_the_finished_book_stays_inside_every_cap():
    hyp = pytest.importorskip("hypothesis")
    st = hyp.strategies
    syms = st.sampled_from(["A", "B", "C", "D", "E"])
    secs = st.sampled_from(["X1", "X2", None])

    @hyp.settings(max_examples=300, deadline=None)
    @hyp.given(eq=st.floats(1_000, 1e7), book=st.dictionaries(syms, st.floats(0, 1e6), max_size=5),
               sectors=st.dictionaries(syms, secs, max_size=5), sym=syms)
    def prop(eq, book, sectors, sym):
        room, _ = book_room(sym, eq, book, sectors, LIM)
        assert room >= 0 and math.isfinite(room)
        if room <= 0:
            return
        after = dict(book)
        after[sym] = after.get(sym, 0.0) + room
        total = sum(after.values())
        assert after[sym] <= eq * LIM.max_name_pct / 100 + 1e-6
        assert total <= eq * min(LIM.max_gross_pct, 100 - LIM.min_cash_pct) / 100 + 1e-6
        assert total <= eq * LIM.max_overnight_pct / 100 + 1e-6
        own = sectors.get(sym) or f"own:{sym}"
        in_sector = sum(v for s, v in after.items() if (sectors.get(s) or f"own:{s}") == own)
        assert in_sector <= eq * LIM.max_sector_pct / 100 + 1e-6

    prop()


def test_r6_1_book_room_takes_tighter_limits():
    tight = BookLimits(max_sector_pct=5.0)
    room, why = book_room("A", 100_000.0, {}, {"A": "XLK"}, tight)
    assert room == pytest.approx(5_000.0) and why == "sector_pct"


@pytest.mark.parametrize("cap,word", [(dict(max_sector_pct=1.0), "sector"), (dict(max_gross_pct=1.0), "gross")])
def test_r6_1_no_buy_takes_the_book_past_a_hard_ceiling_at_send(data, tmp_path, monkeypatch, cap, word):  # noqa: F811
    tight = dataclasses.replace(ld.BOOK_HARD_CEILINGS, **cap)  # every planned buy is above 1% of equity
    monkeypatch.setattr(ld, "BOOK_HARD_CEILINGS", tight)
    s = __import__("kaibot.strategies.momentum", fromlist=["VERSIONS"]).VERSIONS["trend_momentum"]
    h = Quoted(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.run()
    intents = [b for *_, b in h.journal.entries(kinds=("om_intent",)) if b.get("side") == "buy"
               and b.get("purpose") != "stop"]
    held = [b for *_, b in h.journal.entries(kinds=("md_withheld",)) if b.get("side") == "buy"]
    assert intents or held
    for b in intents:
        v = b["meta"]["presend"]
        assert v["result"] == "cut" and word in v["why"], v
    assert all(word in b["why"] for b in held if "ceiling" in b["why"])


# --- #1782 merge captain (seed 162): one held stock without a send-time price must not block every buy ----------
# Seed 162 (summer, book loop): on 08-05 D is held (its buy's fill was booked late that morning), has no quote on
# the carry pass (only the plan's stocks are quoted), no sizing close (not in the plan) and no usable ledger mark,
# so `_book_room` gave room $0 and the carried buy of B, far inside every ceiling, was withheld all session.
# Now a holding without a send-time price is valued at the higher of its last close and its cost (`held_value`),
# and the book fails closed only when a holding has none of them (its total cannot be bounded).

from kaibot.risk.gate import held_value  # noqa: E402


def test_r6_1_seed162_held_value_prefers_the_send_price():
    assert held_value(16.0, 150.0, 140.0, 160.0) == pytest.approx(2_400.0)


def test_r6_1_seed162_held_value_without_a_price_is_the_higher_of_close_and_cost():
    assert held_value(16.0, None, 140.0, 151.18) == pytest.approx(16 * 151.18)
    assert held_value(16.0, None, 155.0, 151.18) == pytest.approx(16 * 155.0)
    assert held_value(16.0, math.nan, None, 151.18) == pytest.approx(16 * 151.18)
    assert held_value(16.0, 0.0, 140.0, None) == pytest.approx(16 * 140.0)


@pytest.mark.parametrize("bad", [None, math.nan, math.inf, 0.0, -3.0, True])
def test_r6_1_seed162_held_value_is_none_only_when_nothing_bounds_it(bad):
    assert held_value(16.0, bad, bad, bad) is None
    assert held_value(16.0, bad, bad, 151.18) == pytest.approx(16 * 151.18)


@pytest.mark.parametrize("q", [math.nan, math.inf, -1.0])
def test_r6_1_seed162_held_value_refuses_bad_shares(q):
    assert held_value(q, 150.0, 140.0, 160.0) is None


def test_r6_1_book_room_property_a_missing_price_is_valued_conservatively():
    """A holding without a send-time price: bounded by its last close or cost, it never blocks another name's buy
    that the book has room for, and it never gives more room than the book at any price up to that bound."""
    hyp = pytest.importorskip("hypothesis")
    st = hyp.strategies
    px = st.one_of(st.none(), st.just(math.nan), st.floats(1, 1_000))
    holding = st.tuples(st.floats(1, 2_000), px, px, px)  # shares, send price, last close, cost
    syms = st.sampled_from(["A", "B", "C", "D", "E"])

    @hyp.settings(max_examples=300, deadline=None)
    @hyp.given(eq=st.floats(10_000, 1e7), held=st.dictionaries(syms, holding, max_size=5), sym=syms,
               cut=st.floats(0, 1))
    def prop(eq, held, sym, cut):
        values = {s: held_value(q, p, c, k) for s, (q, p, c, k) in held.items()}
        if any(v is None for v in values.values()):
            return  # unbounded: the caller fails closed (the engine test below)
        for s, (q, p, c, k) in held.items():
            ok = [x for x in (c, k) if x is not None and math.isfinite(x) and x > 0]
            if not (p is not None and math.isfinite(p) and p > 0):
                assert values[s] >= q * max(ok) - 1e-6  # never below its last close or its cost
        room, _ = book_room(sym, eq, values, {})
        assert room >= 0 and math.isfinite(room)
        cheaper = {s: v * cut for s, v in values.items()}  # the book at any price up to the bound
        assert room <= book_room(sym, eq, cheaper, {})[0] + 1e-6
        if all(s == sym for s in held):
            return
        # the unpriced names do not zero the room: it is exactly the bounded book's room
        exp = min(eq * 20 / 100 - values.get(sym, 0.0), eq * 99 / 100 - sum(values.values()),
                  eq * 40 / 100 - values.get(sym, 0.0))
        assert room == pytest.approx(max(exp, 0.0), abs=1e-6)

    prop()


class _Acct:
    def __init__(self, held, costs):
        self._held, self._costs = held, costs

    def held(self, rule):
        return self._held.get(rule, {})

    def costs(self, rule):
        return self._costs.get(rule, {})

    def cash(self):  # the last close's equity was 100,000
        def base(rule, s, mark):
            return mark if mark is not None and mark == mark else self._costs.get(rule, {}).get(s, 0.0)

        return 100_000.0 - sum(q * base(r, s, m) for r, h in self._held.items() for s, (q, m) in h.items())


class _OM:
    def working(self, symbol=None):
        return []


def _fake(held, costs, closes):
    import types
    fake = types.SimpleNamespace(rules=[types.SimpleNamespace(name="trend_momentum")], account=_Acct(held, costs),
                                 om=_OM(), _unbooked=lambda: [],
                                 _book_closes=lambda state, syms: {s: closes[s] for s in syms
                                                                              if s in closes})
    fake.presend_gate, fake.now = PreSendGate(), lambda: NOW
    fake._held_prices = types.MethodType(ld.LiveDaily._held_prices, fake)
    return fake


def test_r6_1_seed162_an_unpriced_holding_does_not_block_another_buy():
    """Seed 162 as a unit case: D held 16 shares, no quote, no sizing close, a bad mark; B's carried buy of 22 at
    102.31 on a ~$100k book. Before: (0.0, "book (no price for D)"). Now D is valued at its cost."""
    fake = _fake({"trend_momentum": {"D": (16.0, None)}}, {"trend_momentum": {"D": 151.18}}, {})
    state = {"equity": 100_000.0, "sectors": {}, "session": None}
    room, what = ld.LiveDaily._book_room(fake, "B", state, lambda s, side: 102.31 if s == "B" else None)
    assert room == pytest.approx(20_000.0) and what == "name"
    assert room >= 22 * 102.31


def test_r6_1_seed162_an_unpriced_holding_takes_the_higher_of_close_and_cost():
    fake = _fake({"trend_momentum": {"D": (100.0, math.nan)}}, {"trend_momentum": {"D": 100.0}}, {"D": 900.0})
    state = {"equity": 100_000.0, "sectors": {}, "session": None}
    room, what = ld.LiveDaily._book_room(fake, "B", state, lambda s, side: 50.0 if s == "B" else None)
    assert room == pytest.approx(9_000.0) and what == "gross"  # 99_000 - 100 * 900


def test_r6_1_seed162_a_holding_nothing_bounds_still_fails_closed():
    fake = _fake({"trend_momentum": {"D": (16.0, None)}}, {}, {})
    state = {"equity": 100_000.0, "sectors": {}, "session": None}
    room, what = ld.LiveDaily._book_room(fake, "B", state, lambda s, side: 102.31 if s == "B" else None)
    assert room == 0.0 and "no price for D" in what
