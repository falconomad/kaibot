"""R17-ENGINE-1 (audit loop, round 17): a split whose ratio a float cannot hold (11 for 10, 1 for 10, 1 for 3, 6 for 5)
left a sleeve at 27.000000000000004 shares, and the order policy refused every later sale or resize of that stock
("whole shares only (27)"), day after day, while `sale_unsent` said the engine was down or slow.

1. The ledger books a count within 1e-9 of a whole number as that whole number, wherever it does arithmetic on one. A
   real fraction stays. Cash and cost do not move. An old journal is repaired by its replay.
2. The target loop hands the policy a whole number when the difference is within 1e-9 of one.
3. `sale_unsent` says why the send held a sale back, when it did."""

from __future__ import annotations

import math
from fractions import Fraction
from types import SimpleNamespace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_a8_r12_refused_part_sale import said
from test_order_manager import DAY, manager, venue

from kaibot.broker.faulty import INEXACT_SPLIT_RATIOS, SPLIT_RATIOS
from kaibot.engine import live_daily as ld
from kaibot.engine.execution import ExecutionPolicy
from kaibot.engine.ledger import Ledger
from kaibot.engine.reconcile import compare
from kaibot.engine.targets import Target, reconcile_targets

POL, Q = ExecutionPolicy("marketable_limit"), {"B": (64.9, 65.0)}
RATIOS = (*SPLIT_RATIOS, *INEXACT_SPLIT_RATIOS, 0.5, 0.05, 1.05, 4 / 3, 1.4, 1.0125)


def fill(qty, side="buy", strategy="s", symbol="B", px=20.0, ts="2027-01-04T15:00:00+00:00", **kw):
    return ("fill", {"run_id": 1, "strategy": strategy, "symbol": symbol, "side": side, "qty": qty, "px": px,
                     "fees": 0.0, "ts": ts, **kw})


def split(ratio, **kw):
    return ("split", {"run_id": 1, "symbol": "B", "ex_date": "2027-01-05", "ratio": ratio, "ref": "x", **kw})


def fold(*entries):
    return Ledger.fold([("run", {"run_id": 1, "amount": 100000.0}), *entries]).book(1)


def clean(q: float) -> bool:
    """Whole, or with a real fraction: never beside a whole number."""
    return q == round(q) or abs(q - round(q)) > 1e-9


# ---------------------------------------------------------------- 1. the ledger
def test_the_holding_of_the_finding_is_27_shares_after_the_sale_of_its_half_share():
    b = fold(fill(25), split(1.1, whole=True, kept=True, price=18.0))
    assert b.sleeves[("s", "B")].qty == pytest.approx(27.5)
    b = fold(fill(25), split(1.1, whole=True, kept=True, price=18.0),
             fill(0.5, "sell", px=18.0, ts="2027-01-05T14:31:00+00:00", purpose="split_fraction"))
    assert b.sleeves[("s", "B")].qty == 27.0


@pytest.mark.parametrize("ratio, qty, want", [(0.1, 30, 3.0), (1.1, 30, 33.0), (1.1, 50, 55.0), (1.4, 45, 63.0),
                                              (1.2, 15, 18.0), (1 / 3, 27, 9.0)])
@pytest.mark.parametrize("kw", [{}, {"price": 18.0}, {"price": 18.0, "whole": True}], ids=["live", "cash", "whole"])
def test_a_split_that_leaves_whole_shares_leaves_a_whole_number(ratio, qty, want, kw):
    b = fold(fill(qty), split(ratio, **kw))
    assert b.sleeves[("s", "B")].qty == want
    assert b.cash == 100000.0 - qty * 20.0 and b.sleeves[("s", "B")].cost == qty * 20.0
    assert b.realized_venue == 0.0


def test_a_real_fraction_stays_as_it_is():
    assert fold(fill(25), split(1.1)).sleeves[("s", "B")].qty == 25 * 1.1
    assert fold(fill(1), split(1 + 2e-9)).sleeves[("s", "B")].qty == 1 + 2e-9
    assert fold(fill(0.1), fill(0.2)).sleeves[("s", "B")].qty == 0.1 + 0.2
    assert fold(fill(1), split(1.3333)).sleeves[("s", "B")].qty == 1.3333


def test_a_late_fill_from_before_the_split_a_merger_a_spin_off_and_an_import_end_whole_too():
    late = fold(fill(20), split(1.1), fill(10, ts="2027-01-04T15:01:00+00:00"))
    assert late.sleeves[("s", "B")].qty == 33.0
    part = fold(fill(20), split(1.1, whole=True, price=18.0), fill(10, "sell", ts="2027-01-04T15:01:00+00:00"))
    assert part.sleeves[("s", "B")].qty == 11.0
    two = (fill(7), fill(42, strategy="t"))
    on = {"run_id": 1, "symbol": "B", "new_symbol": "C", "ex_date": "2027-01-05"}
    for kind, body in (("stock_merger", {**on, "qty": 49 * 11, "ratio": 11.0}),
                       ("spinoff", {**on, "qty": 49 * 11, "cost": 10.0, "ref": "y"}),
                       ("spinoff", {**on, "symbol": "SOLD", "qty": 49 * 11, "cost": 10.0, "ref": "z",
                                    "sleeves": {"s": 7.0, "t": 42.0}})):
        b = fold(*two, (kind, body))
        assert (b.sleeves[("s", "C")].qty, b.sleeves[("t", "C")].qty) == (77.0, 462.0), kind
    imported = fold(("position", {"run_id": 1, "strategy": "s", "symbol": "B", "qty": 27.000000000000004, "px": 20.0,
                                  "session": "2027-01-04"}))
    assert imported.sleeves[("s", "B")].qty == 27.0
    renamed = fold(fill(3), fill(0.1 + 0.2, symbol="C"), fill(0.7, symbol="C"), ("symbol_change", on))
    assert renamed.sleeves[("s", "C")].qty == 4.0


def test_an_old_journal_that_sold_the_float_itself_folds_to_nothing_left():
    """Written before the fix: the owner's sell everything sold 27.000000000000004 shares."""
    b = fold(fill(25), split(1.1, whole=True, kept=True, price=18.0),
             fill(0.5, "sell", ts="2027-01-05T14:31:00+00:00"),
             fill(27.000000000000004, "sell", px=18.0, ts="2027-01-06T15:00:00+00:00"))
    assert not b.sleeves and b.cash == pytest.approx(100000 - 500 + 10 + 27 * 18)


@settings(max_examples=400, deadline=None)
@given(counts=st.lists(st.integers(1, 400), min_size=1, max_size=3), ratio=st.sampled_from(RATIOS),
       kept=st.booleans(), late=st.integers(0, 60), again=st.sampled_from((None, *RATIOS)))
def test_after_any_split_and_the_sale_of_its_fraction_every_count_is_whole_and_every_sale_goes_out(
        counts, ratio, kept, late, again):
    names = [f"s{i}" for i in range(len(counts))]
    log = [fill(q, strategy=n) for n, q in zip(names, counts, strict=True)]
    for k, r in enumerate(x for x in (ratio, again) if x is not None):
        day = f"2027-01-0{5 + k}"
        kw = {"whole": True, "price": 18.0, "kept": kept}
        log.append(split(r, **kw) if k == 0 else ("split", {**split(r, **kw)[1], "ex_date": day, "ref": "x2"}))
        if late and k == 0:
            log.append(fill(late, strategy=names[0], ts="2027-01-04T15:01:00+00:00"))
        b = fold(*log)
        for (n, _), s in b.sleeves.items():  # corporate._sell_split_fractions' own arithmetic
            assert clean(s.qty), (n, s.qty)
            part = s.qty - math.floor(s.qty + 1e-9)
            if part > 1e-9:
                log.append(fill(round(part, 9), "sell", strategy=n, ts=f"{day}T14:31:00+00:00",
                                purpose="split_fraction"))
        b = fold(*log)
        assert all(s.qty == round(s.qty) for s in b.sleeves.values()), {k: v.qty for k, v in b.sleeves.items()}
        exact = [Fraction(q) for q in counts]
        if k == 0 and not late and not kept:  # the venue's whole count: nothing gained or lost by the snap
            total = float(sum(exact)) * r
            assert sum(s.qty for s in b.sleeves.values()) == math.floor(total + 1e-9)
    for n, s in [(k[0], s) for k, s in b.sleeves.items()]:
        v, clock = venue()
        v.pos["B"] = {"symbol": "B", "qty": int(s.qty), "avg_entry_price": 20.0}
        om, _, _ = manager(v, clock)
        res = reconcile_targets(om, POL, [Target(n, "B", 0, "sell")], {(n, "B"): s.qty}, now=clock(), session=DAY,
                                quotes=Q)
        assert [(o.side, o.qty) for o in res.sent] == [("sell", s.qty)] and not res.skipped


@settings(max_examples=200, deadline=None)
@given(st.lists(st.tuples(st.sampled_from(("buy", "sell")), st.integers(1, 50)), min_size=1, max_size=12),
       st.sampled_from((None, 2, 3, 0.5)))
def test_a_history_of_whole_shares_folds_as_plain_arithmetic(trades, ratio):
    """Without such a split nothing changes, to the last bit: the count is the sum the ledger always made."""
    q, log = 0.0, []
    for side, n in trades:
        if side == "sell" and n > q:
            continue
        q += n if side == "buy" else -n
        log.append(fill(n, side))
    if ratio is not None and q * ratio == int(q * ratio):
        q *= ratio
        log.append(split(ratio))
    s = fold(*log).sleeves.get(("s", "B"))
    assert (s.qty if s else 0.0) == q


# ---------------------------------------------------------------- 2. the target loop
def loop(held, shares, purpose="sell"):
    b, clock = venue()
    om, _, _ = manager(b, clock)
    return reconcile_targets(om, POL, [Target("rule", "B", shares, purpose)], {("rule", "B"): held}, now=clock(),
                             session=DAY, quotes=Q)


@pytest.mark.parametrize("held, shares, want", [
    (27.000000000000004, 0, ("sell", 27)), (27.000000000000004, 20, ("sell", 7)), (26.999999999999996, 0, ("sell", 27)),
    (27.000000000000004, 30, ("buy", 3)), (7.999999999999999, 10, ("buy", 2))])
def test_a_difference_beside_a_whole_number_is_sent_as_that_number(held, shares, want):
    res = loop(held, shares)
    assert [(o.side, o.qty) for o in res.sent] == [want] and not res.skipped


def test_the_policy_still_refuses_a_real_fraction_and_the_loop_leaves_a_met_target_alone():
    res = loop(27.4, 30)
    assert not res.sent and "whole shares only (2.6)" in res.skipped[0][1]
    res = loop(27.000000000000004, 27)
    assert not res.sent and not res.skipped


# ---------------------------------------------------------------- the reconciliation
def test_the_share_check_calls_the_repaired_count_and_the_old_float_equal_to_the_venue():
    for mine in (27.0, 27.000000000000004):
        assert compare({"B": mine}, {"B": {"qty": "27"}}).diffs == []
    assert compare({"B": 27.0}, {"B": {"qty": "27.5"}}).diffs


# ---------------------------------------------------------------- 3. the alarm's reason
WHY = "A: whole shares only (2.5)"


def held_back(monkeypatch, *, memory=None, events=()):
    """`said` (the alarm for one due sale of A) with what the send wrote of its last try."""
    monkeypatch.setattr(ld.LiveDaily, "_held_why", memory or {}, raising=False)
    store = SimpleNamespace(select=lambda table, params: [
        {"type": "multi_day_orders", "payload": p} for p in events] if table == "event" else [])
    monkeypatch.setattr(ld.LiveDaily, "store", store, raising=False)
    ((_, body),) = said([])
    return body


def test_a_sale_the_order_policy_refused_is_said_with_the_policys_own_words(monkeypatch):
    body = held_back(monkeypatch, memory={("r", "2026-08-05"): {"A": WHY}})
    assert body["held_back"] == [["r", "A", WHY]]
    assert WHY in body["action"] and "down or slow" not in body["action"]


def test_after_a_restart_the_reason_is_read_from_the_sends_own_event(monkeypatch):
    rows = [{"strategy": "r", "session": "2026-08-05", "skipped": [["A", "waiting"], ["B", "x"]]},
            {"strategy": "r", "session": "2026-08-05", "skipped": [["A", WHY]]},
            {"strategy": "other", "session": "2026-08-05", "skipped": [["A", "not this rule"]]},
            {"strategy": "r", "session": "2026-08-04", "skipped": [["A", "another day"]]}]
    body = held_back(monkeypatch, events=rows)
    assert body["held_back"] == [["r", "A", WHY]] and "down or slow" not in body["action"]


def test_without_a_reason_the_alarm_says_what_it_said(monkeypatch):
    body = held_back(monkeypatch)
    assert "held_back" not in body and "the engine was down or slow" in body["action"]
