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
from test_presend_gate import POL, Quoted, data  # noqa: F401  (the module's fixture)

from kaibot.engine import live_daily as ld
from kaibot.engine.daily import momentum_limits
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
