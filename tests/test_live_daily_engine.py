"""Issue #206: the live daily path inside the engine (engine/core.py + engine/live_daily.py), on the simulated venue
of the S80 drills (test_failsafe_drills.Account: DAY1, DAY2).

A multi-day rule that wants B decides after DAY1's close; on DAY2 the engine sends a near-close DAY market buy at
15:50 through the order manager (issue #333); it fills at the next minute's bar; the close-minus-5 flatten (intraday
sleeves only) leaves the holding alone; the fill is booked once to the engine's ledger as a multi-day sleeve; the
account guard, the drift check and the reconciliation all know it. A restart between the order and the fill books it
exactly once. With KAIBOT_MULTIDAY off the engine has no daily path and refuses one.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from test_failsafe_drills import DAY1, DAY2, MD, Account, beat, frames

from kaibot.engine import live_daily as ld
from kaibot.engine.core import Engine, FlattenIncomplete
from kaibot.engine.daily import DailyData
from kaibot.engine.journal import Journal
from kaibot.risk.profiles import load_profiles, rule_book_limits
from kaibot.strategies import momentum as mom
from kaibot.strategies import registry
from kaibot.strategies.base import TargetList

POL = load_profiles()["balanced"]
SEND = 379  # the tick whose clock reads 15:50:07: the near-close send window opens (issue #333)


@dataclass(frozen=True)
class WantsB(mom.TrendMomentum):
    """trend_momentum's name, holding policy and sizing settings; its decision: hold B."""

    def decision_day(self, prev, fill) -> bool:
        return True

    def on_event(self, ctx):
        if "B" in ctx.held:
            return None
        return TargetList(self.name, ctx.fill_session, {"B": 1.0}, features={"keep": [], "buy": ["B"], "sell": {}},
                          resize=False)


def daily_view(px_b: float) -> DailyData:
    """300 sessions to DAY1 of B (rising to px_b) and SPY: enough history for ATR and dollar volume."""
    n = 300
    dates = np.busday_offset(np.datetime64(DAY1), -np.arange(n)[::-1], roll="backward").astype("datetime64[D]")
    c = np.column_stack([np.linspace(px_b * 0.8, px_b, n) * (1 + 0.004 * np.sin(np.arange(n))),
                         np.linspace(380, 420, n)])
    c[-1, 0] = px_b
    h, lo, v = c * 1.01, c * 0.99, np.full(c.shape, 2e6)
    return DailyData(dates=dates, symbols=["B", "SPY"], sig_c=c.copy(), sig_h=h, sig_l=lo, raw_o=c.copy(),
                     raw_c=c.copy(), raw_h=h, raw_l=lo, v_first=v * 0.02, v_last=v * 0.02, raw_v=v,
                     stocks=np.array([0]), spy=1, sig_unfilled_c=c.copy())


class DailyAccount(Account):
    def __init__(self, tmp_path, monkeypatch, gap_b=1.0, book_end=None, view=True, failed_check=None, dropped=None):
        monkeypatch.setenv("KAIBOT_MULTIDAY", "on")
        self.has_view, self.failed_check, self.dropped = view, failed_check, dict(dropped or {})
        f = frames()["B"]
        self.px_b = float(f[f["ts"] < f["ts"].iloc[0] + timedelta(hours=6, minutes=30)]["c"].iloc[-1])
        self.view = daily_view(self.px_b)
        s = WantsB()
        lim = ld.live_limits(s, POL, rule_book_limits(MD, "balanced", research=True))
        if book_end is not None:
            lim = replace(lim, run_drawdown_end_pct=book_end)
        self.rule = ld.Rule(s, ld.live_builder(s, lim))
        super().__init__(tmp_path, gap_b=gap_b)
        self.broker.wash_check = True  # Alpaca's wash-trade rule (QA-Ops review of #207)
        self.broker.shorting_enabled = False  # as Alpaca reports it once shorting is off (paper_start step 3)

    def load(self, k: date, now):
        if self.failed_check:  # StoreLoader: the store fails a hard integrity check (kaibot.ingest.daily_integrity)
            raise ld.StoreFailedCheck(self.failed_check)
        if str(k) != DAY1 or not self.has_view:
            raise ld.DataNotReady(f"the daily store has no SPY bar for {k} (run ./scripts/fetch_daily.sh)")
        self.view.dropped = dict(self.dropped)  # StoreLoader: stocks the integrity gate left out tonight (#230)
        return self.view

    def engine(self, journal=None) -> Engine:
        eng = super().engine(journal)
        eng.daily = ld.for_engine(eng, self.load, rules=[self.rule])
        return eng

    def md_orders(self):
        """The daily path's orders at the venue (near-close DAY market orders since #333)."""
        return [o for o in self.broker.orders.values()
                if str(o.get("client_order_id")).startswith(f"kb{self.rid}-{MD}-")
                and "-flatten-" not in str(o.get("client_order_id"))  # M9 1.8 (#433): the engine's flatten sale
                and (o["type"], o["time_in_force"]) == ("market", "day")]


def test_the_engine_sends_the_daily_decision_at_the_next_session_and_books_its_fill_once(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    dec = [b for *_, b in a.eng.journal.entries(kinds=("md_decision",))]
    assert [(b["session"], b["fill_session"], b["target"]["weights"]) for b in dec] == [(DAY1, DAY2, [["B", 1.0]])]
    assert a.md_orders() == []  # nothing is sent on the evening of the decision
    a.ticks(a.open2, 0, SEND)
    assert a.md_orders() == []  # nothing before 15:50 (issue #333)
    a.ticks(a.open2, SEND, SEND + 1)  # 15:50: the send step
    (o,) = a.md_orders()
    assert o["symbol"] == "B" and o["side"] == "buy" and float(o["qty"]).is_integer() and float(o["qty"]) >= 1
    assert o["client_order_id"].startswith(f"kb{a.rid}-{MD}-B-20260804-buy-")
    qty = float(o["qty"])
    a.ticks(a.open2, SEND + 1, 390)  # the 15:55 flatten is intraday only: the multi-day buy is not sold
    assert a.eng.day.flattened and a.md_orders()[0]["status"] == "filled"
    assert not [x for x in a.broker.orders.values() if x["symbol"] == "B" and x["side"] == "sell"]
    assert a.eng.account_clean and a.eng.kill is None  # the guard and the drift check know the order
    a.after_close(a.open2)
    b = a.eng.ledger.book(a.rid)
    assert b.sleeves[(MD, "B")].qty == qty and float(a.broker.pos["B"]["qty"]) == qty
    fills = [x for *_, x in a.eng.journal.entries(kinds=("fill",)) if x.get("symbol") == "B"]
    assert len(fills) == 1 and fills[0]["strategy"] == MD and fills[0]["run_id"] == a.rid
    assert a.eng.recon.check("test").diffs == []  # the ledger matches the venue
    for _ in range(3):  # later ticks book nothing again and send nothing
        a.eng.tick()
    assert len([x for *_, x in a.eng.journal.entries(kinds=("fill",)) if x.get("symbol") == "B"]) == 1
    assert len(a.md_orders()) == 1
    kinds = [e["type"] for e in a.store.tables["event"]]
    assert "multi_day_decision" in kinds and "multi_day_orders" in kinds and "multi_day_fill" in kinds
    assert "multi_day_waiting" in kinds  # DAY2's evening view is not there: no decision (fail closed)
    assert "multi_day_error" not in kinds


def test_a_restart_between_the_order_and_the_fill_books_the_fill_once(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND + 1)
    (o,) = a.md_orders()
    eng = a.restart()  # killed right after the send, the near-close order not filled yet
    assert eng.daily is not None and "B" in eng.daily.working_symbols()
    assert eng.account_clean  # the resting order is the engine's own, not "unknown"
    a.ticks(a.open2, SEND + 1, 390)
    assert len(a.md_orders()) == 1  # not sent again
    a.after_close(a.open2)
    fills = [x for *_, x in eng.journal.entries(kinds=("fill",)) if x.get("symbol") == "B"]
    assert len(fills) == 1 and eng.ledger.book(a.rid).sleeves[(MD, "B")].qty == float(o["qty"])


def test_without_the_flag_there_is_no_daily_path(monkeypatch, tmp_path):
    from kaibot.engine import __main__ as entry

    monkeypatch.delenv("KAIBOT_MULTIDAY", raising=False)
    assert entry.daily_path() is None
    eng = Engine(None, None, None, {}, set(), journal=Journal())
    assert eng.daily is None
    with pytest.raises(registry.RefusedStrategy, match="KAIBOT_MULTIDAY=on"):
        Engine(None, None, None, {}, set(), journal=Journal(), daily=lambda e: object())
    monkeypatch.setenv("KAIBOT_MULTIDAY", "on")
    assert callable(entry.daily_path())  # trend_momentum is enabled in config/profiles.yaml (#205)


# ---------------------------------------------------------------- the book's own run end (stakeholder, 13 Nov 2026)


def test_the_book_end_closes_the_multi_day_book_and_leaves_the_intraday_run_alone(tmp_path, monkeypatch):
    """B (held by the multi-day book since DAY1) opens DAY2 30% lower. The run's equity falls far below the intraday
    run end (Balanced 8%), but that end is measured without the book's P&L, so the run goes on. The book's own end
    (5% here) is reached: journalled, a halt, the book sold at market, no new multi-day trade."""
    a = DailyAccount(tmp_path, monkeypatch, gap_b=0.7, book_end=5.0)
    a.ticks(a.open1, 0, 30)
    px = float(a.eng.market.last_close("B"))  # the book holds 40 B from DAY1 (no stop: the prereg has none)
    a.broker.pos["B"] = {"qty": 40, "avg_entry_price": px}
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": 40, "px": px,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260803-buy-1", "session": DAY1})
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    peak = a.eng._book_peak(a.rid)
    assert peak is not None
    a.ticks(a.open2, 0, 4)
    ends = [b for *_, b in a.eng.journal.entries(kinds=("md_book_end",))]
    assert len(ends) == 1 and ends[0]["drawdown_pct"] >= 5 and ends[0]["end_pct"] == 5.0
    assert any(h["kind"] == "book_drawdown" for h in a.store.tables["halt"])
    assert not any(h["kind"] == "run_drawdown" for h in a.store.tables["halt"])  # the intraday end did not trip
    assert a.eng.run is not None and a.eng.run["status"] == "running"
    assert "B" not in a.broker.pos  # the book is sold
    assert a.eng.daily.account.book_ended() and a.eng.kill is None  # no drift: the sale is booked
    b = a.eng.ledger.book(a.rid)
    assert (MD, "B") not in b.sleeves and b.realized_by[MD] < 0
    assert a.eng._status(4)["multi_day"]["book"] == "ended"
    a.ticks(a.open2, 4, 390)
    a.after_close(a.open2)
    assert a.md_orders() == []  # the decision of DAY1 is not sent: the book is closed for this run
    assert len([b for *_, b in a.eng.journal.entries(kinds=("md_book_end",))]) == 1  # once
    eng = a.restart()
    assert eng.daily.account.book_ended() and eng._book_peak(a.rid) == peak  # both survive a restart


def test_without_the_daily_path_the_run_end_sells_no_sleeve_and_fails_closed(tmp_path):
    """Flag off, with a sleeve booked after the start (an engine that step 2 of #445 no longer starts, built here by
    hand): the same gap reaches the run end measured on the whole run, multi-day sleeve included (S80). M10 1.20
    step 4 (#445): the older direct sale is gone, so the flatten cancels and sends nothing for B and is incomplete
    (`FlattenIncomplete`, counted by the main loop): the engine sends no sale of B (a 30% gap fills B's own
    broker-held stop at the venue, as the fail-safes intend). With the daily path the book has its own end and is
    sold through the order manager (the test above)."""
    a = Account(tmp_path, gap_b=0.7)
    a.day1()
    errors = a.ticks(a.open2, 0, 4, catch=True)
    assert errors and isinstance(errors[0], FlattenIncomplete) and list(errors[0].left) == ["B"]
    assert "no order manager" in str(errors[0])
    assert not a.sells("B")  # no market sale: only the stop, which the engine did not send now
    assert not [o for o in a.broker.orders.values() if str(o.get("client_order_id")).startswith("kbfl-")]
    assert not list(a.eng.journal.entries(kinds=("md_exit_intent", "md_exit")))
    assert a.eng.daily is None and not list(a.eng.journal.entries(kinds=("md_book_end", "md_book_peak")))


def test_the_heartbeat_says_plainly_when_the_daily_store_was_not_refreshed(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch, view=False)
    a.ticks(a.open1, 0, 390)
    st = a.after_close(a.open1) or a.eng.tick()
    assert "daily store" in st["multi_day"]["rules"][MD]["waiting"]
    a.ticks(a.open2, 0, SEND + 2)
    st = a.eng._status(1)
    assert st["multi_day"]["note"].startswith(f"{MD}: no decision today: daily store not refreshed")
    kinds = [e["type"] for e in a.store.tables["event"]]
    assert "multi_day_no_decision" in kinds and a.md_orders() == []


def test_the_heartbeat_says_plainly_when_the_daily_prices_failed_the_check(tmp_path, monkeypatch):
    """A daily store that fails a hard integrity check: no decision, no order, and the heartbeat says why."""
    why = f"1 bad bar in 1 key: B {DAY1} ohlc_order"
    a = DailyAccount(tmp_path, monkeypatch, failed_check=why)
    a.ticks(a.open1, 0, 390)
    st = a.after_close(a.open1) or a.eng.tick()
    assert st["multi_day"]["rules"][MD]["waiting"] == why
    assert not list(a.eng.journal.entries(kinds=("md_decision",)))
    a.ticks(a.open2, 0, SEND + 2)
    st = a.eng._status(1)
    assert st["multi_day"]["note"] == f"{MD}: no decision today: daily prices failed the check ({why})"
    ev = [e for e in a.store.tables["event"] if e["type"] == "multi_day_no_decision"]
    assert ev and a.md_orders() == []


# ---------------------------------------------------------------- QA-Ops review of #207: venue conflicts


@dataclass(frozen=True)
class SellsB(mom.TrendMomentum):
    def decision_day(self, prev, fill) -> bool:
        return True

    def on_event(self, ctx):
        return TargetList(self.name, ctx.fill_session, {}, features={"keep": [], "buy": [], "sell": {"B": "exit"}},
                          resize=False)


def _book_b(a, qty=40):
    """The multi-day book holds `qty` B from DAY1 (booked as the daily path books a fill; no stop: the prereg has
    none)."""
    a.ticks(a.open1, 0, 30)
    px = float(a.eng.market.last_close("B"))
    a.broker.pos["B"] = {"qty": qty, "avg_entry_price": px}
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": qty, "px": px,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260803-buy-1", "session": DAY1})
    return px


def test_a_watchdog_stop_placed_while_the_engine_hung_is_adopted_and_cancelled_before_the_sale(tmp_path,
                                                                                             monkeypatch):
    """The engine hung (no restart) and the watchdog put an emergency stop on B. The rule's sale must not be refused
    session after session: the stop is adopted, cancelled (the rule has no stop), and then the sale goes out once."""
    from kaibot.broker.protocol import OrderRequest

    a = DailyAccount(tmp_path, monkeypatch)
    a.rule = type(a.rule)(SellsB(), a.rule.builder)
    a.eng.daily._rules = lambda r=[a.rule]: r
    px = _book_b(a)
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    wd = a.broker.submit(OrderRequest("B", "sell", 40, "stop", "gtc", "kbwd-trend_momentum-B-20260803210000-wdstop",
                                      stop_price=round(px * 0.9, 2)))
    a.ticks(a.open2, 0, SEND + 3)
    assert a.broker.orders[wd["id"]]["status"] == "canceled"
    assert any(b["coid"] == wd["client_order_id"] for *_, b in a.eng.journal.entries(kinds=("stop_adopted",)))
    (sale,) = [o for o in a.md_orders() if o["side"] == "sell"]
    assert float(sale["qty"]) == 40
    a.ticks(a.open2, SEND + 3, 390)
    a.after_close(a.open2)
    assert "B" not in a.broker.pos and (MD, "B") not in a.eng.ledger.book(a.rid).sleeves
    assert len([o for o in a.md_orders() if o["side"] == "sell"]) == 1 and a.eng.kill is None


def test_the_intraday_rule_leaves_a_multi_day_stock_alone(tmp_path, monkeypatch):
    """Alpaca refuses an order against an open opposite-side market or stop order in the symbol (taught to SimBroker),
    and one position holds both books' shares: an intraday entry in B while the book holds it is vetoed, so the
    15:55 flatten can never be refused; A trades as before."""
    from test_engine import fake_candidate

    a = DailyAccount(tmp_path, monkeypatch)
    _book_b(a)
    fake_candidate(a.eng, "B", at=(54,))
    a.ticks(a.open1, 30, 70)
    sig = [s for s in a.store.tables.get("signal", []) if s.get("symbol") == "B" and s.get("mode") == "live"]
    assert sig and all(s.get("rules_veto") == "multi_day_symbol" for s in sig)
    assert not [o for o in a.broker.orders.values() if o["symbol"] == "B" and o.get("order_class") == "bracket"]


def test_simbroker_refuses_a_wash_trade_as_alpaca_does(tmp_path, monkeypatch):
    import pytest as _pt

    from kaibot.broker.protocol import BrokerError, OrderRequest

    a = DailyAccount(tmp_path, monkeypatch)
    _book_b(a)
    a.broker.submit(OrderRequest("B", "sell", 10, "stop", "gtc", "x1", stop_price=1.0))
    with _pt.raises(BrokerError, match="wash trade"):
        a.broker.submit(OrderRequest("B", "buy", 5, "market", "cls", "x2"))
    a.broker.submit(OrderRequest("B", "sell", 5, "market", "cls", "x3"))  # the same side is fine


def test_a_daily_order_waits_while_an_opposite_order_is_open():
    """The daily path's own check, before it sends: an open opposite-side market or stop order (or armed leg) in the
    symbol that is not its own working order refuses the target with a reason; the target loop retries it."""
    orders = [{"id": "s1", "symbol": "B", "side": "sell", "type": "stop", "status": "new", "legs": []},
              {"id": "e1", "symbol": "C", "side": "buy", "type": "market", "status": "filled",
               "legs": [{"id": "e1s", "symbol": "C", "side": "sell", "type": "stop", "status": "new"},
                        {"id": "e1t", "symbol": "C", "side": "sell", "type": "limit", "status": "new"}]},
              {"id": "mine", "symbol": "D", "side": "sell", "type": "market", "status": "new", "legs": []},
              {"id": "lim", "symbol": "E", "side": "sell", "type": "limit", "status": "new", "legs": []}]
    opp = ld.opposite_orders(orders, {"mine"})
    assert opp == {"B": {"sell"}, "C": {"sell"}, "E": {"sell"}}  # #211: an opposite limit blocks a market order

    class Acct:
        def entry_block(self):
            return None

        def allows(self, *a):
            return None

    g = ld._Gate(Acct())
    g.opposite = opp
    assert "wash trade" in g.allows("B", "buy") and g.allows("B", "sell") is None
    assert "wash trade" in g.allows("C", "buy") and g.allows("D", "buy") is None
    assert "wash trade" in g.allows("E", "buy")


def test_multi_day_buys_wait_while_shorting_is_on(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    a.broker.shorting_enabled = True
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND + 2)
    assert a.md_orders() == []
    assert "multi_day_shorting_on" in [e["type"] for e in a.store.tables["event"]]
    a.broker.shorting_enabled = False
    a.eng.daily._shorting_day = None  # (read again at the next session; here: at once)
    a.ticks(a.open2, SEND + 2, SEND + 4)
    assert [o["side"] for o in a.md_orders()] == ["buy"]


def test_t6_10_an_account_answer_without_shorting_enabled_counts_as_on(tmp_path, monkeypatch):
    """T6-10 (#1688): the account answer arrives without the `shorting_enabled` field (a proxy's error page parsed as
    `{"status": "ACTIVE"}`). Unreadable counts as ON (fail closed): the buys wait and `multi_day_shorting_on` is
    written, exactly as for an account with shorting on. Once the field reads false, the buy goes out."""
    a = DailyAccount(tmp_path, monkeypatch)
    real = a.broker.account
    a.broker.account = lambda: {k: v for k, v in real().items() if k != "shorting_enabled"}
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND + 2)
    assert a.md_orders() == []
    assert "multi_day_shorting_on" in [e["type"] for e in a.store.tables["event"]]
    a.broker.account = real  # the field is back (shorting off)
    a.eng.daily._shorting_day = None  # (read again at the next session; here: at once)
    a.ticks(a.open2, SEND + 2, SEND + 4)
    assert [o["side"] for o in a.md_orders()] == ["buy"]


def test_one_failed_account_read_at_the_send_does_not_cost_the_sessions_buys(tmp_path, monkeypatch):
    """#929: the send's shorting read meets one 429. Shorting counts as on for that pass (fail closed), and the
    account is read again at the next pass of the same window: the buy goes out that session."""
    from kaibot.broker.protocol import BrokerError

    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND)
    real, calls = a.broker.account, []

    def once(*args, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise BrokerError(429, "rate limited")
        return real(*args, **kw)

    monkeypatch.setattr(a.broker, "account", once)
    a.ticks(a.open2, SEND, SEND + 1)
    assert a.md_orders() == [] and a.eng.daily.shorting is True  # the failed read: buys wait this pass
    a.ticks(a.open2, SEND + 1, SEND + 3)
    assert [o["side"] for o in a.md_orders()] == ["buy"]  # read again at the next pass: the buy went out
    assert a.eng.daily.shorting is False and len(calls) == 2  # and read once more only: the session is read


def test_an_account_that_cannot_be_read_is_tried_a_bounded_number_of_times(tmp_path, monkeypatch):
    """#929: an account read that keeps failing is tried again once per pass, at most SHORTING_READS_MAX times a
    session; buys stay refused (fail closed) the whole time."""
    from kaibot.broker.protocol import BrokerError

    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND)
    calls = []

    def down(*args, **kw):
        calls.append(1)
        raise BrokerError(503, "down")

    monkeypatch.setattr(a.broker, "account", down)
    monkeypatch.setattr(ld, "SHORTING_READS_MAX", 3)
    a.ticks(a.open2, SEND, SEND + 7)
    assert a.md_orders() == [] and a.eng.daily.shorting is True
    assert len(calls) == 3


def test_on_an_early_close_the_send_window_is_the_close_less_10_to_less_3_minutes():
    from datetime import date, time

    lv = ld.LiveDaily(None, Journal(), lambda: None, [], None, None, next_session=lambda d: d,
                      prev_session=lambda d: d, session_close=lambda d: time(13, 0) if d.day == 27 else time(16, 0))
    early, normal = date(2026, 11, 27), date(2026, 11, 25)  # the day after Thanksgiving; a normal day
    assert (lv.send_from(early), lv.send_until(early)) == (time(12, 50), time(12, 57))
    assert (lv.send_from(normal), lv.send_until(normal)) == (time(15, 50), time(15, 57))  # issue #333
    assert lv.policy_for(early).close == time(13, 0) and lv.policy_for(normal).style == "near_close"
    assert ld.calendar_close({"close": "13:00"}) == time(13, 0) and ld.calendar_close(None) is None


# ---------------------------------------------------------------- Product call on #207: retired across runs


def _ended_book(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch, gap_b=0.7, book_end=5.0)
    _book_b(a)
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, 4)
    assert a.eng.daily.account.book_ended()
    return a


def test_a_rule_whose_book_ended_stays_retired_across_restarts_new_journals_and_runs(tmp_path, monkeypatch):
    monkeypatch.delenv("KAIBOT_REENABLE", raising=False)
    a = _ended_book(tmp_path, monkeypatch)
    (r,) = [b for *_, b in a.eng.journal.entries(kinds=("md_retired",))]
    assert r["rule"] == MD and r["session"] == DAY2 and r["drawdown_pct"] >= 5
    (h,) = [x for x in a.store.tables["halt"] if x["kind"] == "multi_day_retired"]
    assert f"rule={MD};" in h["reason"]
    note = a.eng._status(4)["multi_day"]["note"]
    assert note.startswith(f"{MD} retired: book fell ") and note.endswith(f"% from its peak on {DAY2}")
    assert a.eng.daily.active() == []
    eng = a.restart()  # a restart
    assert eng.daily.retirement(MD) is not None and eng.daily.active() == []
    fresh = a.engine(journal=Journal(tmp_path / "another.sqlite"))  # a new journal: the store's row keeps it
    fresh.startup()
    assert fresh.daily.retirement(MD)["source"] == "store" and fresh.daily.active() == []
    fresh.journal.close()
    # a new run: the rule is still retired (a new run does not restart it)
    a.store.insert("command", {"kind": "new_run", "payload": {"amount_usd": 10_000, "level": "balanced"},
                               "idempotency_key": "k-new", "applied_at": None})
    a.ticks(a.open2, 4, 20, catch=True)
    a.eng.apply_commands()
    assert a.eng.daily.active() == [] and a.eng.daily.after_close(date.fromisoformat(DAY2)) == []


def test_only_an_explicit_dated_reenable_brings_the_rule_back_once(tmp_path, monkeypatch):
    monkeypatch.delenv("KAIBOT_REENABLE", raising=False)
    a = _ended_book(tmp_path, monkeypatch)
    monkeypatch.setenv("KAIBOT_REENABLE", MD)  # no date: refused
    eng = a.restart()
    assert eng.daily.retirement(MD) is not None
    monkeypatch.setenv("KAIBOT_REENABLE", f"{MD}:2026-01-01")  # the wrong date: refused
    eng = a.restart()
    assert eng.daily.retirement(MD) is not None
    refused = [e["payload"] for e in a.store.tables["event"] if e["type"] == "multi_day_reenable_refused"]
    ident = eng.daily.retirement(MD)["retirement_id"]
    assert ident.startswith(f"{DAY2}.") and len(refused) == 2 and f"{MD}:{ident}" in refused[-1]["why"]
    assert eng.daily.status()["rules"][MD]["reenable"] == f"KAIBOT_REENABLE={MD}:{ident}"
    monkeypatch.setenv("KAIBOT_REENABLE", f"{MD}:{DAY2}")  # the date alone no longer names the retirement (#211)
    eng = a.restart()
    assert eng.daily.retirement(MD) is not None
    monkeypatch.setenv("KAIBOT_REENABLE", f"{MD}:{ident}")
    eng = a.restart()
    assert eng.daily.retirement(MD) is None and [r.name for r in eng.daily.active()] == [MD]
    (re,) = [b for *_, b in eng.journal.entries(kinds=("md_reenabled",))]
    assert re["rule"] == MD and re["retired_session"] == DAY2 and re["by"] == "KAIBOT_REENABLE"
    assert re["retirement_id"] == ident
    assert [x for x in a.store.tables["halt"] if x["kind"] == "multi_day_reenabled"]
    assert "multi_day_reenabled" in [e["type"] for e in a.store.tables["event"]]
    eng = a.restart()  # the flag still in the .env: nothing more is written
    assert len([b for *_, b in eng.journal.entries(kinds=("md_reenabled",))]) == 1
    fresh = a.engine(journal=Journal(tmp_path / "another.sqlite"))  # the store also says re-enabled
    monkeypatch.delenv("KAIBOT_REENABLE")
    fresh.startup()
    assert fresh.daily.retirement(MD) is None


def test_the_send_window_reads_the_calendar_once_per_session_not_per_tick():
    """QA-Ops second key on #207: `in_window` runs at every tick; the session's close is read once (a failed read is
    tried again)."""
    from datetime import date, time

    calls = []

    def close(d):
        calls.append(d)
        if len(calls) == 1:
            raise RuntimeError("calendar unreachable")
        return time(13, 0)

    lv = ld.LiveDaily(None, Journal(), lambda: None, [], None, None, next_session=lambda d: d,
                      prev_session=lambda d: d, session_close=close)
    d = date(2026, 11, 27)
    assert lv.send_until(d) == time(12, 57)  # unreadable: the local calendar's early close (QA-Ops audit, 25 Nov)
    assert [lv.send_until(d) for _ in range(5)] == [time(12, 57)] * 5
    assert calls == [d, d]


# ---------------------------------------------------------------- QA-Ops audit (25 Nov 2026): early-close fallback


def _unreadable_calendar(events=None):
    def close(d):
        raise RuntimeError("calendar unreachable")

    return ld.LiveDaily(None, Journal(), lambda: None, [], None, None, next_session=lambda d: d,
                        prev_session=lambda d: d, session_close=close,
                        event=(lambda kind, body: events.append((kind, body))) if events is not None else
                        (lambda kind, body: None))


@pytest.mark.parametrize("day", ["2026-11-27", "2026-12-24"])
def test_a_failed_calendar_read_on_an_early_close_sends_before_the_1300_close(day):
    """A failed read on the day after Thanksgiving (27 Nov 2026) or Christmas Eve (24 Dec 2026): the local calendar
    gives the 13:00 close, so the window is 12:50-12:57 ET and nothing is sent at 15:50 (after the close)."""
    from datetime import date, datetime, time

    events: list = []
    lv = _unreadable_calendar(events)
    d = date.fromisoformat(day)
    assert (lv.send_from(d), lv.send_until(d)) == (time(12, 50), time(12, 57))
    assert lv.policy_for(d).close == time(13, 0)
    et = ld.NY
    assert lv.in_window(datetime.combine(d, time(12, 52), et))
    for hm in (time(12, 57), time(13, 0), time(15, 50), time(15, 55)):
        assert not lv.in_window(datetime.combine(d, hm, et))
    assert events == []  # the local calendar knew the day: no alarm (a warning in the log)


def test_a_failed_calendar_read_on_a_regular_day_keeps_the_1550_window():
    from datetime import date, time

    lv = _unreadable_calendar()
    assert (lv.send_from(date(2026, 11, 25)), lv.send_until(date(2026, 11, 25))) == (time(15, 50), time(15, 57))


def test_the_engines_calendar_without_a_close_is_a_failed_read():
    """A broker calendar with no row (or no close) for the day is a failed read in the live engine, so the local
    calendar decides, not 16:00. A replay's calendar that names no close still means the regular close."""
    from datetime import date, time

    d = date(2026, 11, 27)
    with pytest.raises(ValueError):
        ld.engine_close(None, d)
    with pytest.raises(ValueError):
        ld.engine_close({"date": str(d)}, d)
    assert ld.engine_close({"close": "13:00"}, d) == time(13, 0)
    lv = ld.LiveDaily(None, Journal(), lambda: None, [], None, None, next_session=lambda d: d,
                      prev_session=lambda d: d, session_close=lambda day: ld.engine_close(None, day))
    assert lv.send_until(d) == time(12, 57) and lv.send_until(date(2026, 11, 30)) == time(15, 57)
    replay = ld.LiveDaily(None, Journal(), lambda: None, [], None, None, next_session=lambda d: d,
                          prev_session=lambda d: d)
    assert replay.send_until(date(2023, 7, 3)) == time(15, 57)


def test_no_calendar_at_all_is_taken_as_a_possible_early_close_with_one_event():
    """Outside the local calendar's years and the broker's calendar unreadable: nothing after 12:57 ET (the window of
    an early close, 12:50-12:57), and one `multi_day_close_unknown` event per session, not one per tick."""
    from datetime import date, datetime, time

    events: list = []
    lv = _unreadable_calendar(events)
    d = date(2030, 7, 1)  # a regular Monday, past LOCAL_CLOSE_YEARS
    assert d.year not in ld.LOCAL_CLOSE_YEARS
    for _ in range(4):
        assert (lv.send_from(d), lv.send_until(d)) == (time(12, 50), time(12, 57))
    assert not lv.in_window(datetime.combine(d, time(15, 52), ld.NY))
    assert not lv.in_window(datetime.combine(d, time(12, 58), ld.NY))
    assert [k for k, _ in events] == ["multi_day_close_unknown"]
    body = events[0][1]
    assert body["session"] == "2030-07-01" and (body["send_from"], body["send_until"]) == ("12:50", "12:57")
    assert "calendar unreachable" in body["error"]

    def broken(kind, body):
        raise RuntimeError("store down")

    lv = _unreadable_calendar()
    lv.event = broken  # an event that cannot be written never stops the window
    assert lv.send_until(d) == time(12, 57)


def test_the_local_early_closes_match_the_deadman_table_and_the_nyse_rules():
    """LOCAL_EARLY_CLOSES is the same as migration 0017's 13:00 rows and kaibot.ingest.nyse_sessions' early closes,
    for every year it covers."""
    import re
    from datetime import date, time, timedelta

    from kaibot.engine.config import ROOT
    from kaibot.ingest import nyse_sessions

    sql = (ROOT / "migrations" / "0017_deadman_early_close.sql").read_text()
    table = {date.fromisoformat(d) for d, c in re.findall(r"\('(\d{4}-\d{2}-\d{2})', '?([0-9:]+|null)'?", sql)
             if c == "13:00"}
    years = set(ld.LOCAL_CLOSE_YEARS)
    assert {d for d in table if d.year in years} == set(ld.LOCAL_EARLY_CLOSES)
    assert set(ld.LOCAL_EARLY_CLOSES.values()) == {time(13, 0)}
    d, rules = date(min(years), 1, 1), set()
    while d.year <= max(years):
        if nyse_sessions.early_close(d):
            rules.add(d)
        d += timedelta(days=1)
    assert rules == set(ld.LOCAL_EARLY_CLOSES)


# ---------------------------------------------------------------- #211: follow-ups of the QA-Ops review of #207


def test_a_stale_reenable_line_never_reenables_a_same_date_retirement(tmp_path, monkeypatch):
    """#211 (QA-Ops 3): re-enabled, then retired again on the SAME date (a new run that day): the old line in the .env
    names the first retirement's id only and is refused; the rule stays retired."""
    monkeypatch.delenv("KAIBOT_REENABLE", raising=False)
    a = _ended_book(tmp_path, monkeypatch)
    first = a.eng.daily.retirement(MD)["retirement_id"]
    monkeypatch.setenv("KAIBOT_REENABLE", f"{MD}:{first}")
    eng = a.restart()
    assert eng.daily.retirement(MD) is None
    eng.daily.retire(MD, run_id=a.rid, session=DAY2, drawdown_pct=22.0, end_pct=21.0, peak=10_000.0, equity=7_800.0)
    second = eng.daily.retirement(MD)["retirement_id"]
    assert second != first and second.startswith(f"{DAY2}.")
    eng = a.restart()  # the stale line is still set
    assert eng.daily.retirement(MD)["retirement_id"] == second
    assert len([b for *_, b in eng.journal.entries(kinds=("md_reenabled",))]) == 1
    why = [e["payload"]["why"] for e in a.store.tables["event"] if e["type"] == "multi_day_reenable_refused"][-1]
    assert second in why


def _broker_falls_too(a, bad):
    """M9 1.1: a price far from the last close counts for the book end only when the broker's own price agrees.
    While `bad["on"]`, the broker marks B 50% down as well (a fall seen in both sources, as a real one is)."""
    real = a.broker.positions

    def positions():
        out = real()
        if bad["on"] and "B" in out and out["B"].get("current_price"):
            out["B"] = {**out["B"], "current_price": str(float(out["B"]["current_price"]) * 0.5)}
        return out

    a.broker.positions = positions


def test_one_bad_print_never_retires_the_rule(tmp_path, monkeypatch):
    """#211 (QA-Ops 1): a breach seen on one check only is journalled and dropped; the book ends only when the
    breach holds on two checks at least a minute apart. M9 1.1: a bad print in the minute bars alone (the broker's
    price did not move) is not even a breach."""
    a = DailyAccount(tmp_path, monkeypatch, book_end=5.0)
    _book_b(a)
    real = a.eng._md_price
    bad = {"on": False}
    a.eng._md_price = lambda sym: real(sym) * 0.5 if bad["on"] else real(sym)  # a bad print of B
    a.ticks(a.open1, 30, 40)
    bad["on"] = True
    a.ticks(a.open1, 40, 42)  # two ticks with a bad bar price, the broker's price normal
    bad["on"] = False
    assert not [b for *_, b in a.eng.journal.entries(kinds=("md_book_breach",))]
    assert not a.eng.daily.account.book_ended()
    _broker_falls_too(a, bad)
    bad["on"] = True
    a.ticks(a.open1, 42, 43)  # one tick with a price both sources show
    bad["on"] = False
    a.ticks(a.open1, 43, 45)
    assert [b for *_, b in a.eng.journal.entries(kinds=("md_book_breach",))]
    assert not a.eng.daily.account.book_ended() and a.eng.daily.retirement(MD) is None
    bad["on"] = True
    a.ticks(a.open1, 45, 46)
    assert not a.eng.daily.account.book_ended()  # first check of a new breach
    a.ticks(a.open1, 46, 47)  # the next minute: confirmed
    assert a.eng.daily.account.book_ended() and a.eng.daily.retirement(MD) is not None


def test_simbroker_models_opposite_limit_orders_as_alpaca_does(tmp_path, monkeypatch):
    """#211 (QA-Ops 2): an open opposite limit order refuses a new market or stop order, and a new limit order whose
    price reaches it; a limit that does not reach it is accepted."""
    import pytest as _pt

    from kaibot.broker.protocol import BrokerError, OrderRequest

    a = DailyAccount(tmp_path, monkeypatch)
    _book_b(a)
    a.broker.submit(OrderRequest("B", "sell", 10, "limit", "day", "l1", limit_price=200.0))
    for req in (OrderRequest("B", "buy", 1, "market", "cls", "m1"),
                OrderRequest("B", "buy", 1, "stop", "day", "s1", stop_price=300.0),
                OrderRequest("B", "buy", 1, "limit", "day", "l2", limit_price=200.0)):
        with _pt.raises(BrokerError, match="wash trade"):
            a.broker.submit(req)
    a.broker.submit(OrderRequest("B", "buy", 1, "limit", "day", "l3", limit_price=150.0))  # below the sell: fine


def test_every_heartbeat_carries_the_experiment_label_with_the_flag_on(tmp_path, monkeypatch):
    """#211 (Product): `detail.experiments` was only in the in-session heartbeat; the dashboard's label and limits
    vanished after the close. With KAIBOT_MULTIDAY=on every heartbeat carries it: closed, idle, preparing, after the
    close; with the flag off none does."""
    a = DailyAccount(tmp_path, monkeypatch)
    a.eng.strategies = {lv: ["dip_reversal", MD] for lv in ("conservative", "balanced", "aggressive")}
    a.eng.ex_dividends = lambda day, symbols: []  # a rule that holds across sessions needs an ex-date source
    a.eng.experiments = []  # as after a start with the market closed
    beats = []
    a.eng.on_progress = beats.append
    a.clock.t = a.open1 - timedelta(minutes=20)  # before the open: closed, preparing the history
    st = a.eng.tick()
    assert st["state"] == "market_closed" and st["experiments"][0]["strategy"] == MD
    assert st["experiments"][0]["label"].startswith("Experiment")
    assert all(b.get("experiments") for b in beats if b.get("state") == "preparing")
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    st = a.eng.tick()  # after the close, with the decision step
    assert st["state"] == "market_closed" and st["experiments"][0]["strategy"] == MD
    assert a.eng._daily_status({"state": "idle"})["experiments"]
    monkeypatch.setenv("KAIBOT_MULTIDAY", "off")
    assert "experiments" not in a.eng._daily_status({"state": "market_closed"})


def _crash_bad(eng, real, bad):
    eng._md_price = lambda sym: real(sym) * 0.5 if bad["on"] else real(sym)


def test_a_restart_between_the_two_checks_does_not_drop_a_real_breach(tmp_path, monkeypatch):
    """QA-Ops second key on #213: the first breach is journalled (`md_book_breach`), so a restart between the two
    checks keeps it; an engine restarting every minute during a crash still ends the book at the next check, never
    later. A breach that a later check dropped (`md_book_breach_clear`) is not brought back by a restart."""
    a = DailyAccount(tmp_path, monkeypatch, book_end=5.0)
    _book_b(a)
    real = type(a.eng)._md_price.__get__(a.eng)
    bad = {"on": False}
    _broker_falls_too(a, bad)  # M9 1.1: the fall is in the bars and at the broker
    a.ticks(a.open1, 30, 40)
    bad["on"] = True  # a one-off print, then a restart, then normal prices: dropped, not revived
    _crash_bad(a.eng, real, bad)
    a.ticks(a.open1, 40, 41)
    bad["on"] = False
    a.ticks(a.open1, 41, 42)
    assert [b for *_, b in a.eng.journal.entries(kinds=("md_book_breach_clear",))]
    eng = a.restart()
    bad["on"] = True
    _crash_bad(eng, type(eng)._md_price.__get__(eng), bad)
    a.ticks(a.open1, 42, 43)
    assert not eng.daily.account.book_ended()  # the dropped breach was not revived: this is a first check
    for k in range(43, 47):  # a crash loop: one check per process
        eng = a.restart()
        _crash_bad(eng, type(eng)._md_price.__get__(eng), bad)
        a.ticks(a.open1, k, k + 1)
        if eng.daily.account.book_ended():
            break
    assert k == 43, "the breach must be confirmed at the first check after the restart"
    assert eng.daily.retirement(MD) is not None
    assert len([b for *_, b in eng.journal.entries(kinds=("md_book_breach",))]) == 2


def test_two_checks_seconds_apart_never_end_the_book(tmp_path, monkeypatch):
    """Audit 8, T8-8: the 60 seconds between the two checks (`BREACH_CONFIRM_S`). A restart inside a breach makes the
    next check seconds after the first, on the same minute bar: the same bad print would confirm itself and retire
    the rule for good. The breach stays journalled, and the check a minute after it confirms it."""
    a = DailyAccount(tmp_path, monkeypatch, book_end=5.0)
    _book_b(a)
    bad = {"on": False}
    _broker_falls_too(a, bad)
    a.ticks(a.open1, 30, 40)
    bad["on"] = True
    _crash_bad(a.eng, type(a.eng)._md_price.__get__(a.eng), bad)
    a.ticks(a.open1, 40, 41)
    for s in (12, 24, 36):  # started again and again within the minute
        eng = a.restart()
        _crash_bad(eng, type(eng)._md_price.__get__(eng), bad)
        a.clock.t += timedelta(seconds=12)
        eng.tick()
        assert eng.book_line["drawdown_pct"] > 5.0, "the check was made"
        assert not eng.daily.account.book_ended() and eng.daily.retirement(MD) is None, f"confirmed after {s} s"
    assert len([b for *_, b in eng.journal.entries(kinds=("md_book_breach",))]) == 1
    a.ticks(a.open1, 41, 42)
    assert eng.daily.account.book_ended()


def test_a_breach_from_an_earlier_session_confirms_nothing(tmp_path, monkeypatch):
    """Backend-quant review of 6c93c89: both checks of a confirmation fall in one session. A breach journalled on
    DAY1 (never cleared: the engine stopped) does not confirm DAY2's first breach; DAY2 needs its own two checks."""
    a = DailyAccount(tmp_path, monkeypatch, gap_b=0.7, book_end=5.0)
    _book_b(a)
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    a.eng.journal.append("md_book_breach", {"run_id": a.rid, "peak": 10_000.0, "equity": 9_000.0,
                                            "drawdown_pct": 10.0, "end_pct": 5.0,
                                            "ts": (a.open1 + timedelta(hours=6)).isoformat()})
    eng = a.restart()
    a.ticks(a.open2, 0, 1)
    assert not eng.daily.account.book_ended()  # DAY2's first check
    a.ticks(a.open2, 1, 2)
    assert eng.daily.account.book_ended()  # confirmed a minute later


def test_a_failed_check_keeps_the_positions_and_sells_nothing(tmp_path, monkeypatch):
    """QA-Ops review of #234. The book holds 40 B and the store fails the integrity check on the evening: no
    decision, so at the next session nothing is sold and nothing is bought. "No decision" never means "sell"."""
    why = f"1 bad bar in 1 key: ZZZ {DAY1} ohlc_order"  # a stock the rule neither holds nor ranks
    a = DailyAccount(tmp_path, monkeypatch, failed_check=why)
    a.ticks(a.open1, 0, 30)
    px = float(a.eng.market.last_close("B"))
    a.broker.pos["B"] = {"qty": 40, "avg_entry_price": px}
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": 40, "px": px,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260803-buy-1", "session": DAY1})
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    assert not list(a.eng.journal.entries(kinds=("md_decision",)))
    a.ticks(a.open2, 0, 390)
    assert a.md_orders() == []
    assert not [o for o in a.broker.orders.values() if o["symbol"] == "B"]  # no sale, no buy, at any time in force
    assert float(a.broker.pos["B"]["qty"]) == 40 and a.eng.ledger.book(a.rid).sleeves[(MD, "B")].qty == 40
    sends = [b for *_, b in a.eng.journal.entries(kinds=("md_send",))]
    assert [(b["session"], b["targets"], b.get("note")) for b in sends] == [(DAY1, [], "no decision"),
                                                                             (DAY2, [], "no decision")]
    assert a.eng.kill is None and a.eng.account_clean
    kinds = [e["type"] for e in a.store.tables["event"]]
    assert "multi_day_error" not in kinds and kinds.count("multi_day_waiting") == 1  # said once, not every tick


def test_a_check_that_fails_after_the_decision_sends_nothing_new(tmp_path, monkeypatch):
    """QA-Ops review of #234. The decision was taken on a good store; the engine restarts and, at the send step,
    the store fails the check: the decided buy is not sent (the view cannot be read), and nothing is sold."""
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    assert len(list(a.eng.journal.entries(kinds=("md_decision",)))) == 1
    a.failed_check = f"1 bad bar in 1 key: ZZZ {DAY1} bad_price"
    a.restart()
    a.ticks(a.open2, 0, 390)
    assert a.md_orders() == [] and not [o for o in a.broker.orders.values() if o["symbol"] == "B"]
    kinds = [e["type"] for e in a.store.tables["event"]]
    assert "multi_day_error" not in kinds and "multi_day_waiting" in kinds


def test_a_failed_check_leaves_the_books_own_protection_working(tmp_path, monkeypatch):
    """QA-Ops review of #234. While the store fails the check the held book is still protected: B opens 30% lower
    and the book's run end (5% here) sells it at market, exactly as with a good store."""
    a = DailyAccount(tmp_path, monkeypatch, gap_b=0.7, book_end=5.0,
                     failed_check=f"1 bad bar in 1 key: ZZZ {DAY1} ohlc_order")
    a.ticks(a.open1, 0, 30)
    px = float(a.eng.market.last_close("B"))
    a.broker.pos["B"] = {"qty": 40, "avg_entry_price": px}
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": 40, "px": px,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260803-buy-1", "session": DAY1})
    a.ticks(a.open1, 30, 390)
    a.after_close(a.open1)
    assert float(a.broker.pos["B"]["qty"]) == 40 and not list(a.eng.journal.entries(kinds=("md_decision",)))
    a.ticks(a.open2, 0, 4)
    assert len([b for *_, b in a.eng.journal.entries(kinds=("md_book_end",))]) == 1
    assert any(h["kind"] == "book_drawdown" for h in a.store.tables["halt"])
    assert "B" not in a.broker.pos and a.eng.daily.account.book_ended() and a.eng.kill is None


def _hold_b(a):
    a.ticks(a.open1, 0, 30)
    px = float(a.eng.market.last_close("B"))
    a.broker.pos["B"] = {"qty": 40, "avg_entry_price": px}
    a.eng._book("fill", {"run_id": a.rid, "strategy": MD, "symbol": "B", "side": "buy", "qty": 40, "px": px,
                         "fees": 0.0, "coid": f"kb{a.rid}-{MD}-B-20260803-buy-1", "session": DAY1})
    a.ticks(a.open1, 30, 390)


def test_a_held_stock_that_fails_the_check_is_kept_and_the_rule_decides(tmp_path, monkeypatch):
    """#230 (QA-Ops proposal, point 3), changed by #1523 (audit 6, D6-2): the gate dropped B from the evening's view
    and the rule holds B. B is never routed through the "not in the view" path (which sells it) and never resized
    on prices that failed: it is kept exactly as it is, and the rule decides the rest (it used to make no decision
    at all, so one flagged holding froze every sale and buy of the rule). The event and the heartbeat say so."""
    why = f"1 bad bar in 1 key: B {DAY1} ohlc_order"
    a = DailyAccount(tmp_path, monkeypatch, dropped={"B": why})
    _hold_b(a)
    a.after_close(a.open1)
    decs = [b for *_, b in a.eng.journal.entries(kinds=("md_decision",))]
    assert len(decs) == 1 and decs[0]["target"]["features"]["kept_as_is"] == {"B": why}
    assert decs[0]["target"]["weights"][0] == ["B", 1.0] and decs[0]["held"] == {"B": 40}
    ev = [e for e in a.store.tables["event"] if e["type"] == "multi_day_held_kept"]
    assert len(ev) == 1 and ev[0]["payload"]["kept"] == {"B": why}
    a.ticks(a.open2, 0, 390)
    assert not [o for o in a.broker.orders.values() if o["symbol"] == "B"]
    assert float(a.broker.pos["B"]["qty"]) == 40
    note = a.eng._status(1)["multi_day"]["note"]
    assert note == f"{MD}: kept B as held: daily prices failed the check ({why})"


def test_a_stock_that_is_not_held_is_left_out_and_the_rule_decides(tmp_path, monkeypatch):
    """#230 (QA-Ops proposal, point 2): the gate dropped ZZZ, which the rule does not hold: it decides on the rest
    as usual (buys B at the next session), and the event and the heartbeat name what was left out."""
    why = f"1 bad bar in 1 key: ZZZ {DAY1} bad_price"
    a = DailyAccount(tmp_path, monkeypatch, dropped={"ZZZ": why})
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    assert len(list(a.eng.journal.entries(kinds=("md_decision",)))) == 1
    ev = [e for e in a.store.tables["event"] if e["type"] == "multi_day_view_dropped"]
    assert len(ev) == 1 and ev[0]["payload"]["dropped"] == {"ZZZ": why}
    a.ticks(a.open2, 0, SEND + 2)
    assert [o["symbol"] for o in a.md_orders()] == ["B"]
    note = a.eng._status(1)["multi_day"]["note"]
    assert note == f"{MD}: decided without ZZZ: daily prices failed the check ({why})"

def test_a_daily_step_failing_every_tick_is_one_event_until_it_recovers(tmp_path, monkeypatch):
    """QA-Ops follow-up (Health shows the last 80 events of its types): a step that fails the same way at every tick
    writes one `multi_day_error`, not one a minute; once it works again, the next failure is an event again."""
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    broken = {"on": True}
    real = a.eng.daily.send

    def send(day):
        if broken["on"]:
            raise RuntimeError("venue unreachable")
        return real(day)

    a.eng.daily.send = send
    a.ticks(a.open2, 0, 20)  # 20 ticks, the same failure each time

    def errors():
        return [e for e in a.store.tables["event"] if e["type"] == "multi_day_error"]

    assert len(errors()) == 1 and "venue unreachable" in str(errors()[0])
    broken["on"] = False
    a.ticks(a.open2, 20, 22)
    broken["on"] = True
    a.ticks(a.open2, 22, 25)
    assert len(errors()) == 2


# ---------------------------------------------------------------- #333 (QA-Ops second key): the fail-safes at 15:5x


def _killed_after_the_near_close_fill(tmp_path, monkeypatch) -> tuple[DailyAccount, float]:
    """DAY2: the near-close buy of B goes out at 15:50, fills, is booked at 15:51, and the engine dies at 15:52, before
    the fail-safes' flatten window (watchdog 15:55, dead-man 15:56). B was not held at DAY1's close."""
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND + 2)  # 15:50 send, 15:51 the fill booked
    (o,) = a.md_orders()
    assert o["status"] == "filled" and a.eng.ledger.book(a.rid).sleeves[(MD, "B")].qty == float(o["qty"])
    return a, float(o["qty"])


def test_a_near_close_buy_booked_before_the_engine_dies_is_multi_day_for_the_dead_man(tmp_path, monkeypatch):
    """#333: the dead-man reads the last session's ledger_position rows. Without today's rows the 15:50 buy of B would
    be intraday shares to it, and it would sell them (here: DELETE /v2/positions, no multi-day share known)."""
    from pg_harness import DeadmanDb

    a, qty = _killed_after_the_near_close_fill(tmp_path, monkeypatch)
    rows = [r for r in a.store.tables.get("ledger_position", []) if str(r["session"]) == DAY2 and r["symbol"] == "B"]
    assert [(r["strategy"], float(r["qty"]), r["priced"]) for r in rows] == [(MD, qty, False)]
    db = DeadmanDb(tmp_path)
    try:
        db.beat(a.clock())
        db.run(a.rid)
        for s in sorted({str(r["session"]) for r in a.store.tables.get("ledger_position", [])}):
            db.ledger(a.rid, s, [(r["strategy"], r["symbol"], r["qty"], r["stop_px"])
                                 for r in a.store.tables["ledger_position"] if str(r["session"]) == s])
        said = []
        for k in range(SEND + 2, 390):  # 15:52 ... 15:59, once a minute (pg_cron)
            a.clock.t = a.open2 + timedelta(minutes=k, seconds=2)
            said.append(db.check(a.clock()))
            db.pump(a.broker)
            a.broker.advance(pd.Timestamp(a.open2 + timedelta(minutes=k + 1)))
        assert said[0] == "engine alive" and any(x.startswith("acted") for x in said)
        assert float(a.broker.pos["B"]["qty"]) == qty  # kept: the multi-day buy is not sold as intraday shares
        assert not [o for o in a.broker.orders.values() if o["symbol"] == "B" and o["side"] == "sell"
                    and o["type"] != "stop"]
    finally:
        db.stop()


def test_a_near_close_buy_booked_before_the_engine_dies_is_multi_day_for_the_watchdog(tmp_path, monkeypatch):
    """#333: the on-laptop watchdog reads the engine's journal: the booked 15:50 buy is a multi-day sleeve, and its
    15:55 flatten (intraday shares only) leaves it alone."""
    from kaibot.engine.watchdog import Watchdog, book_reader

    a, qty = _killed_after_the_near_close_fill(tmp_path, monkeypatch)
    beat(a.store, a.clock())
    wd = Watchdog(a.broker, a.store, now=a.clock, book=book_reader(a.jpath, a.store))
    for k in range(SEND + 2, 390):
        a.clock.t = a.open2 + timedelta(minutes=k, seconds=30)
        wd.step()
        a.broker.advance(pd.Timestamp(a.open2 + timedelta(minutes=k + 1)))
    assert wd.flattened_on is not None  # the flatten ran
    assert float(a.broker.pos["B"]["qty"]) == qty
    assert not [o for o in a.broker.orders.values() if o["symbol"] == "B" and o["side"] == "sell"
                and o["type"] != "stop"]


# ---------------------------------------------------------------- Product, 19 Nov 2026: no stop by design


def _bought_b(tmp_path, monkeypatch, store_refuses: bool = False):
    a = DailyAccount(tmp_path, monkeypatch)
    if store_refuses:  # production before migration 0028: the check constraint refuses the new value
        real = a.store.upsert

        def upsert(table, row, on_conflict):
            if table == "ledger_position" and row.get("stop_state") == "none_by_design":
                raise RuntimeError('POST ledger_position -> 400: {"code":"23514","message":"new row for relation '
                                   '\\"ledger_position\\" violates check constraint '
                                   '\\"ledger_position_stop_state_check\\""}')
            return real(table, row, on_conflict)

        a.store.upsert = upsert
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, 390)
    a.after_close(a.open2)
    rows = [r for r in a.store.tables["ledger_position"] if str(r["session"]) == DAY2 and r["symbol"] == "B"]
    assert len(rows) == 1 and float(rows[0]["qty"]) > 0
    return a, rows[0]


def test_a_sleeve_of_a_rule_without_a_stop_is_written_as_none_by_design(tmp_path, monkeypatch):
    """The momentum rules exit by their target list (no stop in either pre-registration): their rows say
    `none_by_design`, not `missing`, so the dashboard's alarm only counts sleeves that should have a broker stop."""
    a, row = _bought_b(tmp_path, monkeypatch)
    assert row["stop_state"] == "none_by_design" and row["stop_px"] is None
    assert a.eng._stop_state("dip_reversal", False) == "missing"  # an intraday sleeve without its stop: an alarm
    assert a.eng._stop_state(MD, True) == "resting"


def test_before_migration_0028_the_engine_writes_missing_and_says_so_once(tmp_path, monkeypatch):
    """Until 0028 is applied the database refuses `none_by_design`: the row is written as before (`missing`), never
    lost (the fail-safes read these rows), and one event says why."""
    a, row = _bought_b(tmp_path, monkeypatch, store_refuses=True)
    assert row["stop_state"] == "missing"
    ev = [e for e in a.store.tables["event"] if e["type"] == "stop_state_fallback"]
    assert len(ev) == 1 and "0028" in ev[0]["payload"]["action"]


def test_the_book_line_after_the_close_never_breaches_ends_or_sells(tmp_path, monkeypatch):
    """QA-Ops on #339: the line at the close marks may be past the book end (27% for Hunter, 21% here), yet the check
    after the close journals no breach, ends nothing and sends nothing, also when it runs again a minute later or
    after a restart. And a book that already ended is not sold with the market closed."""
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, 390)
    a.after_close(a.open2)
    assert "B" in a.broker.pos
    n_orders = len(a.broker.orders)
    for i in range(2):
        eng = a.eng if i == 0 else a.restart()
        eng._book_pnl = lambda live=True, now=None: -5_000.0  # half the pot gone at the close marks
        eng.book_line = None
        for _ in range(3):
            eng._book_line_marked()
            a.clock.t = a.clock.t + timedelta(minutes=2)
        line = eng._daily_status({"state": "market_closed"})["multi_day"]["book_line"]
        assert line["drawdown_pct"] > line["end_pct"] and line["ended"] is False
        kinds = {k for _, _, k, _ in eng.journal.entries(kinds=("md_book_breach", "md_book_end"))}
        assert kinds == set()
        assert len(a.broker.orders) == n_orders and "B" in a.broker.pos
    monkeypatch.setattr(type(a.eng.daily.account), "book_ended", lambda self: True)
    a.eng._book_line_marked()
    assert len(a.broker.orders) == n_orders and "B" in a.broker.pos  # an ended book: not sold with the market closed


# ---------------------------------------------------------------- follow-up of #333: a fill after the engine died


def _killed_right_after_the_send(tmp_path, monkeypatch, fill: bool = True):
    """DAY2: the engine sends the near-close buy of B at 15:50 and dies at once. The venue fills it in the 15:50
    minute (`fill`); nobody books it. Returns the account, the order's shares and today's ledger_position rows as
    they were when the venue got the first order."""
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    seen: dict = {}
    real = a.broker.submit

    def submit(req):
        seen.setdefault("rows", [dict(r) for r in a.store.tables.get("ledger_position", [])
                                 if str(r["session"]) == DAY2])
        return real(req)

    a.broker.submit = submit
    if not fill:
        a.broker.script.hold("B", bars=None)
    a.ticks(a.open2, 0, SEND + 1)  # the 15:50 tick sends; the engine dies right after it
    a.broker.submit = real
    (o,) = a.md_orders()
    assert o["status"] in ("new", "accepted")
    if fill:
        a.broker.advance(pd.Timestamp(a.open2 + timedelta(minutes=SEND + 1)))  # the 15:50 bar fills it
        assert o["status"] == "filled" and (MD, "B") not in a.eng.ledger.book(a.rid).sleeves  # not booked
    return a, float(o["qty"]), seen["rows"]


def test_todays_rows_carry_the_planned_buy_before_the_venue_gets_the_order(tmp_path, monkeypatch):
    """Follow-up of #333: just before the send, today's ledger_position rows hold each planned buy at its target
    shares (unpriced), so the fail-safes count a fill that lands after the engine died as multi-day shares."""
    a, qty, rows = _killed_right_after_the_send(tmp_path, monkeypatch)
    assert [(r["strategy"], r["symbol"], float(r["qty"]), r["priced"], r["opened_session"]) for r in rows] == [
        (MD, "B", qty, False, DAY2)]
    ev = [e["payload"] for e in a.store.tables["event"] if e["type"] == "positions_rewritten"]
    assert any(p["why"] == "daily-path buys about to be sent" for p in ev)


def test_a_near_close_fill_after_the_engine_died_is_kept_by_the_dead_man(tmp_path, monkeypatch):
    """The window QA-Ops left open on #337: the buy fills after the engine's last tick. The dead-man (migrations
    0019/0022, run in a local Postgres) reads today's rows, which already carry B: B is kept, not sold as intraday."""
    from pg_harness import DeadmanDb

    a, qty, _ = _killed_right_after_the_send(tmp_path, monkeypatch)
    db = DeadmanDb(tmp_path)
    try:
        db.beat(a.clock())
        db.run(a.rid)
        for s in sorted({str(r["session"]) for r in a.store.tables.get("ledger_position", [])}):
            db.ledger(a.rid, s, [(r["strategy"], r["symbol"], r["qty"], r["stop_px"])
                                 for r in a.store.tables["ledger_position"] if str(r["session"]) == s])
        said = []
        for k in range(SEND + 1, 390):  # 15:51 ... 15:59, once a minute (pg_cron)
            a.clock.t = a.open2 + timedelta(minutes=k, seconds=2)
            said.append(db.check(a.clock()))
            db.pump(a.broker)
            a.broker.advance(pd.Timestamp(a.open2 + timedelta(minutes=k + 1)))
        assert any(x.startswith("acted") for x in said)
        assert float(a.broker.pos["B"]["qty"]) == qty  # kept as multi-day
        assert not [o for o in a.broker.orders.values() if o["symbol"] == "B" and o["side"] == "sell"
                    and o["type"] != "stop"]
    finally:
        db.stop()


def test_a_near_close_fill_after_the_engine_died_is_kept_by_the_watchdog(tmp_path, monkeypatch):
    """The watchdog reads the engine's journal first: the daily path's buy intent of today (journalled before the
    venue call) counts as multi-day shares, so its 15:55 flatten leaves the unbooked fill alone."""
    from kaibot.engine.watchdog import Watchdog, book_reader

    a, qty, _ = _killed_right_after_the_send(tmp_path, monkeypatch)
    beat(a.store, a.clock())
    wd = Watchdog(a.broker, a.store, now=a.clock, book=book_reader(a.jpath, a.store, now=a.clock))
    for k in range(SEND + 1, 390):
        a.clock.t = a.open2 + timedelta(minutes=k, seconds=30)
        wd.step()
        a.broker.advance(pd.Timestamp(a.open2 + timedelta(minutes=k + 1)))
    assert wd.flattened_on is not None
    assert float(a.broker.pos["B"]["qty"]) == qty
    assert not [o for o in a.broker.orders.values() if o["symbol"] == "B" and o["side"] == "sell"
                and o["type"] != "stop"]


def test_a_planned_buy_that_never_fills_is_zeroed_at_the_close(tmp_path, monkeypatch):
    """Engine alive: the planned row of a buy the venue let expire is zeroed by the close's rows (nothing is held),
    and the fail-safes never see shares the broker does not hold (they cap at the broker's count anyway)."""
    a, qty, rows = _killed_right_after_the_send(tmp_path, monkeypatch, fill=False)
    assert [float(r["qty"]) for r in rows] == [qty]
    a.ticks(a.open2, SEND + 1, 390)
    a.after_close(a.open2)
    today = [r for r in a.store.tables["ledger_position"] if str(r["session"]) == DAY2 and r["symbol"] == "B"]
    assert [float(r["qty"]) for r in today] == [0.0] and "B" not in a.broker.pos
    assert [e for e in a.store.tables["event"] if e["type"] == "multi_day_unfilled"]


def test_a_buy_the_target_loop_sends_on_a_later_tick_still_has_its_row_for_the_dead_man(tmp_path, monkeypatch):
    """QA-Ops on #342: the send hook runs once per rule and session. When the first tick skips a buy (here a wash-
    trade wait) and another sleeve's fill rewrites today's rows before the next tick, the planned buy keeps its row:
    the dead-man keeps the fill that lands after the engine died at the second tick. The close forgets the plan."""
    from pg_harness import DeadmanDb

    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    g, calls = a.eng.daily.gate, []
    real_allows = g.allows

    def allows(symbol, side, purpose="target", qty=None):
        calls.append(symbol)
        if len(calls) == 1:
            return f"an open sell market or stop order in {symbol} (Alpaca refuses a wash trade): waiting"
        return real_allows(symbol, side, purpose, qty)

    g.allows = allows
    a.ticks(a.open2, 0, SEND + 1)  # 15:50: B is planned, then skipped by the loop
    assert a.md_orders() == []
    a.eng._md_filled = True  # another sleeve's daily fill was booked: today's rows are written again
    a.ticks(a.open2, SEND + 1, SEND + 2)  # 15:51: B goes out, and the engine dies right after this tick
    (o,) = a.md_orders()
    qty = float(o["qty"])
    rows = [r for r in a.store.tables["ledger_position"] if str(r["session"]) == DAY2 and r["symbol"] == "B"]
    assert [float(r["qty"]) for r in rows] == [qty]
    a.broker.advance(pd.Timestamp(a.open2 + timedelta(minutes=SEND + 2)))
    assert o["status"] == "filled" and (MD, "B") not in a.eng.ledger.book(a.rid).sleeves  # filled, not booked
    db = DeadmanDb(tmp_path)
    try:
        db.beat(a.clock())
        db.run(a.rid)
        for s in sorted({str(r["session"]) for r in a.store.tables.get("ledger_position", [])}):
            db.ledger(a.rid, s, [(r["strategy"], r["symbol"], r["qty"], r["stop_px"])
                                 for r in a.store.tables["ledger_position"] if str(r["session"]) == s])
        said = []
        for k in range(SEND + 2, 390):
            a.clock.t = a.open2 + timedelta(minutes=k, seconds=2)
            said.append(db.check(a.clock()))
            db.pump(a.broker)
            a.broker.advance(pd.Timestamp(a.open2 + timedelta(minutes=k + 1)))
        assert any(x.startswith("acted") for x in said)
        assert float(a.broker.pos["B"]["qty"]) == qty  # kept as multi-day
        assert not [x for x in a.broker.orders.values() if x["symbol"] == "B" and x["side"] == "sell"
                    and x["type"] != "stop"]
    finally:
        db.stop()


def test_the_close_forgets_the_planned_buys(tmp_path, monkeypatch):
    """QA-Ops on #342: a planned buy the venue let expire is zeroed by the close, and a rewrite after the close
    (a late fill booked) does not bring its row back."""
    a, qty, rows = _killed_right_after_the_send(tmp_path, monkeypatch, fill=False)
    a.ticks(a.open2, SEND + 1, 390)
    a.after_close(a.open2)
    a.eng._md_rows(date.fromisoformat(DAY2), "a late fill booked")
    today = [r for r in a.store.tables["ledger_position"] if str(r["session"]) == DAY2 and r["symbol"] == "B"]
    assert [float(r["qty"]) for r in today] == [0.0] and "B" not in a.broker.pos


def _session_ends(a) -> dict[str, dict]:
    return {e["payload"]["day"]: e["payload"] for e in a.store.tables["event"] if e["type"] == "session_end"}


def test_session_end_counts_the_daily_paths_filled_orders_as_trades(tmp_path, monkeypatch):
    """#1140 (9 Dec 2026: two multi-day sells filled, `session_end` said `trades: 0`): the session's summary counts
    the daily path's orders that filled that session. `daily_result.trades` stays the intraday round trips."""
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, 390)
    a.after_close(a.open2)
    (o,) = a.md_orders()
    assert o["status"] == "filled"
    ends = _session_ends(a)
    assert ends[DAY1]["trades"] == 0 and ends[DAY1]["multi_day_filled"] == 0  # the decision's evening: no order
    assert ends[DAY2]["trades"] == 1 and ends[DAY2]["multi_day_filled"] == 1 and ends[DAY2]["intraday_trades"] == 0
    rows = {r["session"]: r for r in a.store.tables["daily_result"]}
    assert rows[DAY2]["trades"] == 0  # the intraday gate's count is unchanged


def test_session_end_counts_a_fill_sent_before_a_restart(tmp_path, monkeypatch):
    """#1140: the count is read from the order manager's records, folded from the journal, so an engine restarted
    between the send and the fill still reports the session's filled order."""
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND + 1)
    a.restart()
    a.ticks(a.open2, SEND + 1, 390)
    a.after_close(a.open2)
    assert _session_ends(a)[DAY2]["multi_day_filled"] == 1
    assert a.eng.daily.filled_orders(DAY1) == 0 and a.eng.daily.filled_orders(DAY2) == 1


@pytest.mark.parametrize("field,value", [("account_status", "ACCOUNT_UPDATED"), ("trading_blocked", True),
                                         ("account_blocked", True)])
def test_a_restricted_account_holds_buys_back_and_pages_once(tmp_path, monkeypatch, field, value):
    """#1146 (final platforms audit, G3): the per-session account read also requires status ACTIVE and both
    blocked flags false. Restricted: no buy is sent, one critical `account_restricted` event (it pages through the
    registry, #833); once the account is open again the buy goes out at the next read."""
    from kaibot.engine import event_names as en

    assert en.severity("account_restricted") == "critical"
    a = DailyAccount(tmp_path, monkeypatch)
    setattr(a.broker, field, value)
    a.ticks(a.open1, 0, 390)
    a.after_close(a.open1)
    a.ticks(a.open2, 0, SEND + 3)
    assert a.md_orders() == []
    ev = [e for e in a.store.tables["event"] if e["type"] == "account_restricted"]
    assert len(ev) == 1  # said once, not at every read
    assert "multi_day_shorting_on" not in [e["type"] for e in a.store.tables["event"]]
    setattr(a.broker, field, {"account_status": "ACTIVE"}.get(field, False))
    a.eng.daily._shorting_day = None  # (read again at the next session; here: at once)
    a.ticks(a.open2, SEND + 3, SEND + 5)
    assert [o["side"] for o in a.md_orders()] == ["buy"]
    assert a.eng.daily.restricted is None and a.eng.daily.gate.restricted is None


def test_a_restricted_account_still_lets_sales_out():
    """#1146: the block is on buys only (the existing entry block's rule): a sale is never held back by it."""

    class Acct:
        def entry_block(self):
            return None

        def allows(self, *a):
            return None

    g = ld._Gate(Acct())
    g.restricted = "trading_blocked"
    assert "restricted" in g.allows("B", "buy") and g.allows("B", "sell") is None


@pytest.mark.parametrize("acct,why", [
    ({"status": "ACTIVE", "trading_blocked": False, "account_blocked": False}, None),
    ({"status": "active", "trading_blocked": "false"}, None),
    ({"status": "ACCOUNT_CLOSED"}, "status ACCOUNT_CLOSED"),
    ({}, "status not reported"),
    ({"status": "ACTIVE", "trading_blocked": "true"}, "trading_blocked"),
    ({"status": "ACTIVE", "trading_blocked": True, "account_blocked": True}, "trading_blocked, account_blocked"),
])
def test_account_restriction_reads_alpacas_fields_fail_closed(acct, why):
    assert ld.account_restriction(acct) == why
