"""R4-ENGINE-2 and -3: a corporate action that is already booked, or older than the run's purchase, is no alarm and
blocks no buy. One the venue really has not applied still does both."""

from __future__ import annotations

from dataclasses import replace

import pytest
from test_audit4_1204_unapplied_actions import TODAY, Eng, _said

from kaibot.engine.corp_guard import Link
from kaibot.engine.ledger import Action, Ledger

EX = "2026-12-07"
SPIN = Link("spin_off", "GE", "GEV", EX, 0.25, "store-ca:1")


def fill(day, side="buy", qty=10.0, run_id=1, **kw):
    return "fill", {"run_id": run_id, "strategy": "s", "symbol": "GE", "side": side, "qty": qty, "px": 40.0,
                    "fees": 0.0, "ts": f"{day}T20:51:00+00:00", "session": day, **kw}


def spun(new="GEV", on=EX, run_id=1):
    return "spinoff", {"run_id": run_id, "symbol": "GE", "new_symbol": new, "ex_date": on, "qty": 2.0, "cost": 0.0,
                       "ref": "alpaca-ca:1"}


def engine(links, *entries):
    """An engine whose journal holds `entries` and whose run 1 holds GE at the venue under its old count."""
    e, led = Eng(links, {"GE": {"qty": "10"}}), Ledger()
    for r in (1, 2):
        led.apply("run", {"run_id": r, "amount": 9000.0})
    for kind, body in entries:
        e.journal.append(kind, body)
        led.apply(kind, body)
    return e, led.book(1)


def named(symbol, entry):
    return entry[0], {**entry[1], "symbol": symbol}


OLD = named("OLD", fill("2026-12-01"))
RENAMED = "symbol_change", {"run_id": 1, "symbol": "OLD", "new_symbol": "GE", "ex_date": "2026-12-03", "ref": "x"}
MERGED = "stock_merger", {"run_id": 1, "symbol": "OLD", "new_symbol": "GE", "ex_date": "2026-12-03", "ratio": 1.0,
                          "qty": 10.0, "cash": 0.0, "cost": 400.0, "ref": "m"}
SPUN_IN = "spinoff", {"run_id": 1, "symbol": "OLD", "new_symbol": "GE", "ex_date": "2026-12-03", "qty": 10.0,
                      "cost": 40.0, "ref": "s"}
CREDITED = "split_credit", {"run_id": 1, "symbol": "GE", "ex_date": "2026-12-03", "ratio": 2.0, "qty": 10.0,
                            "cost": 0.0, "sleeves": {"s": 10.0}, "ref": "c"}
# the review of round 4: shares held over EX that no fill of GE shows, then a trade of GE after it
BROUGHT_IN = [[OLD, how, trade] for how in (RENAMED, MERGED, SPUN_IN, CREDITED)
              for trade in (fill("2026-12-09", qty=2.0), fill("2026-12-09", "sell", qty=2.0))]


@pytest.mark.parametrize("entries", BROUGHT_IN)
def test_shares_another_action_brought_in_are_never_settled_by_the_fills_of_the_new_ticker(entries):
    e, b = engine([SPIN], *entries)
    assert b.qty_by_symbol()["GE"] in (8.0, 12.0)
    e._unapplied_actions(b, TODAY)
    assert set(e._ca_unapplied) == {"GE"} and len(_said(e)) == 1
    assert not e._split_before_buys(b, SPLIT)
    topped_up = entries[-1][1]["side"] == "buy"
    assert e._split_after_buy(b, SPLIT, TODAY) is topped_up  # in doubt: said; a part sold only: booked


@pytest.mark.parametrize("posted", ["2026-12-03", "2026-12-08"])  # the ex-date, or the day the venue's row came
def test_a_split_booked_before_it_counts_for_what_was_held_over_it(posted):
    """10 bought, 20 after the split, 10 sold: 10 were held over EX, though the fills alone add up to none."""
    split = "split", {"run_id": 1, "symbol": "GE", "ex_date": posted, "ratio": 2.0, "ref": "split:GE:2026-12-03:2"}
    e, b = engine([SPIN], fill("2026-12-01"), split, fill("2026-12-04", "sell"), fill("2026-12-09"))
    assert b.qty_by_symbol()["GE"] == 20.0
    e._unapplied_actions(b, TODAY)
    assert set(e._ca_unapplied) == {"GE"} and len(_said(e)) == 1
    assert not e._split_before_buys(b, SPLIT) and e._split_after_buy(b, SPLIT, TODAY)


def test_another_runs_ticker_change_does_not_reopen_it():
    e, b = engine([SPIN], ("symbol_change", {**RENAMED[1], "run_id": 2}), fill("2026-12-09"))
    e._unapplied_actions(b, TODAY)
    assert e._ca_unapplied == {} and e._split_before_buys(b, SPLIT)


@pytest.mark.parametrize("entries", [
    [fill("2026-12-09")],  # bought two days after it
    [fill(EX)],  # bought on the ex-date: without the new shares
    [fill("2026-12-01", run_id=2), fill("2026-12-09")],  # the old run held it over the date, this run did not
    [fill("2026-12-01"), spun()],  # booked (the store's id is not Alpaca's), the new shares sold since
])
def test_a_spin_off_that_is_booked_or_older_than_the_purchase_is_no_alarm(entries):
    e, b = engine([SPIN], *entries)
    e._unapplied_actions(b, TODAY)
    assert e._ca_unapplied == {} and _said(e) == []


@pytest.mark.parametrize("link,entries", [
    (SPIN, [fill("2026-12-01")]),
    (SPIN, [fill("2026-12-01"), fill("2026-12-09")]),  # a part was held over it
    (SPIN, [fill("2026-12-01"), spun(run_id=2)]),  # booked in another run
    (SPIN, [fill("2026-12-01"), spun(new="OTHER")]),  # another spin-off of that day is booked, this one is not
    (SPIN, [fill("2026-12-01"), spun(on="2026-11-30")]),
    (SPIN, [("position", {"run_id": 1, "strategy": "s", "symbol": "GE", "qty": 10.0, "px": 40.0,
                          "session": "2026-12-09"})]),  # taken over: nobody knows since when it was held
    # the old ticker cannot be bought any more once these are applied: still open, whenever the shares were bought
    (Link("symbol_change", "GE", "GEN", EX, None, "x:2"), [fill("2026-12-09")]),
    (Link("cash_merger", "GE", "", EX, 41.0, "x:3"), [fill("2026-12-09")]),
    (Link("stock_merger", "GE", "ACQ", EX, 0.5, "x:4"), [fill("2026-12-09")]),
])
def test_an_action_the_venue_really_has_not_applied_still_alarms_and_blocks(link, entries):
    e, b = engine([link], *entries)
    e._unapplied_actions(b, TODAY)
    assert set(e._ca_unapplied) == {"GE"} and len(_said(e)) == 1


SPLIT = Action("GE", EX, "split", ratio=2.0, ref=f"split:GE:{EX}:2", row_ref="alpaca:9")


@pytest.mark.parametrize("entries,nothing", [
    ([fill("2026-12-01", run_id=2), fill("2026-12-09")], True),  # the old run's split
    ([fill("2026-12-01"), fill("2026-12-04", "sell"), fill("2026-12-09")], True),  # sold before it, bought after it
    ([fill(EX)], False),  # on the ex-date the count is in doubt
    ([fill("2026-12-01"), fill("2026-12-09")], False),
    ([("position", {"run_id": 1, "strategy": "s", "symbol": "GE", "qty": 10.0, "px": 40.0,
                    "session": "2026-12-09"})], False),
])
def test_a_split_before_every_purchase_of_the_run_is_nothing_to_book(entries, nothing):
    e, b = engine([], *entries)
    assert e._split_before_buys(b, SPLIT) is nothing
    if not nothing:
        assert e._split_after_buy(b, SPLIT, TODAY) and len(_said(e)) == 1
    assert not e._split_before_buys(b, replace(SPLIT, ref="alpaca:9"))  # no ex-date on record: in doubt
