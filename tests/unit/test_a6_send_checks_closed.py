"""Audit 6, R6-4 (#1562) and R6-1's value cap (#1559): the send-time checks fail closed for buys.

R6-4: when `account.equity()` or the book's limits raised while the pre-send gate loaded, the value cap became None
(no cap) and the cash floor $0, with a log line only; and `PreSendGate.check` with no quote and no sizing close
returned None (no check at all). Now such a pass withholds every buy (sales still go) and raises one
`multi_day_error` event (step `presend_limits`) per session; the gate withholds a buy it has no price for.

R6-1 (the sub-point): the per-order value cap is 1.1 x the level's name cap, 22% of equity at Hunter, above the 20%
hard ceiling. Now a buy is also cut to the whole shares that keep the name (every rule's holding and working buys
in it, at the buy's price) within BOOK_HARD_CEILINGS.max_name_pct of equity."""

from __future__ import annotations

import dataclasses
import sys
from datetime import UTC, datetime

from test_presend_gate import POL, Quoted, _first_plan, _orders_on, data  # noqa: F401  (the module's fixture)

from kaibot.broker.sim import NY
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import momentum_limits
from kaibot.engine.execution import WITHHELD, CashCut, PreSendGate, name_ceiling_cut

NOW = datetime(2026, 11, 20, 20, 51, tzinfo=UTC)


def test_r6_4_a_buy_with_no_quote_and_no_close_is_withheld():
    why = PreSendGate().check("buy", 1_000_000, close=None, quote=None, now=NOW, max_value=100.0)
    assert isinstance(why, str) and why.startswith(WITHHELD) and "no price" in why
    assert PreSendGate().check("sell", 1_000_000, close=None, quote=None, now=NOW) is None


def test_r6_4_an_unreadable_equity_withholds_every_buy_of_the_pass_and_no_sale(data, tmp_path):  # noqa: F811
    (tmp_path / "dry").mkdir()
    s, day, buys, dry = _first_plan(data, tmp_path)
    h = Quoted(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    acct = h.live.account
    real = acct.equity

    def equity():
        now = h.clock().astimezone(NY)
        if now.date() == day and sys._getframe(1).f_code.co_name == "load":  # the gate's read only
            raise RuntimeError("equity read failed")
        return real()

    acct.equity = equity
    h.run()
    assert not [o for o in _orders_on(h, day) if o["side"] == "buy"]  # before: every buy went out uncapped
    held = [b for *_, b in h.journal.entries(kinds=("md_withheld",)) if b["session"] == str(day)]
    assert held and all("cannot be read" in b["why"] for b in held)
    ev = [b for k, b in h.events if k == "multi_day_error" and b.get("step") == "presend_limits"]
    assert len(ev) == 1 and ev[0]["session"] == str(day)


def test_r6_1_the_name_ceiling_cut_is_pure():
    assert name_ceiling_cut(10, 100.0, 2_000.0) is None
    cut = name_ceiling_cut(10, 100.0, 550.0)
    assert isinstance(cut, CashCut) and cut.shares == 5 and "ceiling" in cut.why
    why = name_ceiling_cut(10, 100.0, 50.0)
    assert isinstance(why, str) and why.startswith(WITHHELD)
    assert name_ceiling_cut(10, None, 50.0) is None  # no price: the cash budget withholds it already
    assert name_ceiling_cut(10, 100.0, None) is None


def test_r6_1_no_buy_takes_a_name_past_the_hard_ceiling(data, tmp_path, monkeypatch):  # noqa: F811
    tight = dataclasses.replace(ld.BOOK_HARD_CEILINGS, max_name_pct=1.0)  # every planned buy is above 1%
    monkeypatch.setattr(ld, "BOOK_HARD_CEILINGS", tight)
    s = __import__("kaibot.strategies.momentum", fromlist=["VERSIONS"]).VERSIONS["trend_momentum"]
    h = Quoted(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.run()
    buys = [o for o in h.broker.orders.values() if o["side"] == "buy"]
    intents = [b for *_, b in h.journal.entries(kinds=("om_intent",)) if b.get("side") == "buy"
               and b.get("purpose") != "stop"]
    assert intents and buys
    for b in intents:
        v = b["meta"]["presend"]
        assert v["result"] == "cut" and "ceiling" in v["why"], v
