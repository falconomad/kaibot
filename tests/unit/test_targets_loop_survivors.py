"""#546 (weekly mutation testing), target `targets` (engine/targets.py), second pass: `reconcile_targets` (the target
loop: orders = target - (held + working), per sleeve), `targets_from_plan` and `working_shares`, on a fake order
manager. Each test states the whole `LoopResult`. Written for the survivors left after #1066 (54 in
`reconcile_targets`, 14 in `targets_from_plan`, 2 in `working_shares`)."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from kaibot.broker.protocol import OrderRequest
from kaibot.engine.execution import ExecutionRefused
from kaibot.engine.orders import OrderRecord, St
from kaibot.engine.targets import (
    LoopResult,
    Target,
    ended_with_session,
    reconcile_targets,
    targets_from_plan,
    working_shares,
)

NOW = datetime(2026, 8, 3, 19, 53, tzinfo=UTC)
S = "2026-08-03"


def rec(symbol="B", side="buy", qty=10.0, *, strategy="mom", state=St.ACCEPTED, purpose="target", booked=0.0,
        coid=None):
    return OrderRecord(coid=coid or f"kb7-{strategy}-{symbol}-20260803-{purpose}-{side}{qty:g}", strategy=strategy,
                       symbol=symbol, side=side, qty=qty, state=state, purpose=purpose, booked=booked, session=S)


class OM:
    def __init__(self, working=(), unbooked=None, sold=None, blocked=None, lost=None, orphans=(), resendable=True):
        self._working = list(working)
        self._unbooked, self._sold, self._blocked, self._lost = unbooked or {}, sold or {}, blocked or {}, lost or {}
        self._orphans, self._resendable = set(orphans), resendable
        self.cancelled, self.submitted, self.resent, self.coids = [], [], [], []

    def working(self, symbol=None, strategy=None):
        return [r for r in self._working if r.open and r.symbol == symbol and r.strategy == strategy]

    def unbooked(self, symbol, strategy=None, session=None):
        return self._unbooked.get((strategy, symbol), 0.0)

    def unbooked_sold(self, symbol, strategy, now):
        return self._sold.get((strategy, symbol))

    def blocked(self, symbol, but=None):
        return self._blocked.get(symbol)

    def lost_today(self, symbol, strategy, side, now):
        return self._lost.get((strategy, symbol, side))

    def cancel(self, coid):
        self.cancelled.append(coid)

    def next_coid(self, run, strategy, symbol, session, purpose, side):
        c = f"kb{run}-{strategy}-{symbol}-{session.replace('-', '')}-{purpose}-1"
        self.coids.append((run, strategy, symbol, session, purpose, side))
        return c

    def submit(self, req, **kw):
        self.submitted.append((req, kw))
        return ("sent", req.symbol, req.side, req.qty)

    def orphan(self, r, session):
        return r.coid in self._orphans and session == S

    def resendable(self, r):
        return self._resendable

    def resend(self, coid):
        self.resent.append(coid)
        return ("resent", coid)


class Policy:
    def __init__(self, refuse=()):
        self.refuse, self.calls = set(refuse), []

    def request(self, symbol, side, qty, now, coid, *, bid=None, ask=None):
        self.calls.append((symbol, side, qty, coid, bid, ask))
        if symbol in self.refuse:
            raise ExecutionRefused(f"{symbol}: no quote")
        return OrderRequest(symbol, side, qty, "market", "day", coid)


def loop(om, targets, held=None, policy=None, **kw):
    return reconcile_targets(om, policy or Policy(), targets, held or {}, now=NOW, session=S, run="7", **kw)


def t(symbol, shares, strategy="mom", purpose="target", meta=None):
    return Target(strategy, symbol, shares, purpose, meta or {})


# ------------------------------------------------------------------ the arithmetic and the order of sends
def test_target_less_held_less_working_and_sales_first_in_the_callers_order():
    om = OM(working=[rec("A", qty=4.0, booked=1.0), rec("A", "buy", 2.0, purpose="stop")])
    res = loop(om, [t("A", 10, meta={"why": 1}), t("C", 0), t("B", 5), t("D", 0)],
               held={("mom", "A"): 3.0, ("mom", "C"): 7.0, ("mom", "D"): 2.0, ("mom", "B"): 5.0})
    # A: 10 - 3 - 3 working (the stop does not count) = 4 more; but a working order of A: cancelled, decided again
    assert res.canceled == [rec("A", qty=4.0).coid] and om.cancelled == res.canceled
    assert [(r[1], r[2], r[3]) for r in res.sent] == [("C", "sell", 7.0), ("D", "sell", 2.0)]
    assert om.coids == [("7", "mom", "C", S, "target", "sell"), ("7", "mom", "D", S, "target", "sell")]


def test_buys_keep_the_callers_order_and_carry_purpose_session_and_meta():
    om = OM()
    p = Policy()
    res = loop(om, [t("B", 5, purpose="buy", meta={"why": 5}), t("A", 3)], policy=p, quotes={"B": (9.9, 10.1)})
    assert [(r[1], r[2], r[3]) for r in res.sent] == [("B", "buy", 5.0), ("A", "buy", 3.0)]
    assert om.submitted[0][1] == {"strategy": "mom", "purpose": "buy", "session": S, "meta": {"why": 5}}
    assert p.calls[0] == ("B", "buy", 5.0, "kb7-mom-B-20260803-buy-1", 9.9, 10.1)
    assert p.calls[1][4:] == (None, None)
    assert res == LoopResult(sent=res.sent)


def test_sells_first_off_keeps_the_callers_order():
    res = loop(OM(), [t("B", 5), t("C", 0)], held={("mom", "C"): 2.0}, sells_first=False)
    assert [(r[1], r[2]) for r in res.sent] == [("B", "buy"), ("C", "sell")]


def test_nothing_to_do_within_a_rounding_error():
    om = OM()
    assert loop(om, [t("A", 5)], held={("mom", "A"): 5.0 - 1e-10}) == LoopResult() and om.submitted == []


# ------------------------------------------------------------------ waits and refusals
def test_an_unbooked_fill_holds_a_buy_and_todays_sale():
    om = OM(unbooked={("mom", "A"): 3.0, ("mom", "B"): 3.0})
    res = loop(om, [t("A", 10), t("B", 0)], held={("mom", "B"): 5.0})
    assert res.skipped == [(("mom", "B"), "a fill the venue reported is not booked yet: waiting"),
                           (("mom", "A"), "a fill the venue reported is not booked yet: waiting")]
    assert res.sent == [] and res.aged == []


def test_an_old_unbooked_sale_lets_the_sale_go_for_what_is_left():
    om = OM(unbooked={("mom", "B"): 3.0}, sold={("mom", "B"): 2.0})
    res = loop(om, [t("B", 0)], held={("mom", "B"): 5.0})
    assert [(r[1], r[2], r[3]) for r in res.sent] == [("B", "sell", 3.0)]
    assert res.aged == [(("mom", "B"), "a fill of an earlier day is still not booked: the sale of 3 shares goes out "
                                       "without it (2 shares of unbooked sales left out)")]
    om = OM(unbooked={("mom", "B"): 3.0}, sold={("mom", "B"): 5.0})  # the unbooked sales took it all
    res = loop(om, [t("B", 0)], held={("mom", "B"): 5.0})
    assert res.sent == [] and res.skipped == [(("mom", "B"), "a fill the venue reported is not booked yet: waiting")]
    om = OM(unbooked={("mom", "B"): 1e-10})  # below the threshold: not waited for
    assert len(loop(om, [t("B", 0)], held={("mom", "B"): 5.0}).sent) == 1


def test_an_unconfirmed_working_order_is_neither_cancelled_nor_added_to():
    w = rec("A", state=St.UNKNOWN)
    res = loop(OM(working=[w], blocked={"A": "order x is unconfirmed"}), [t("A", 20)])
    assert res.skipped == [(("mom", "A"), "order x is unconfirmed")] and res.canceled == []
    res = loop(OM(working=[rec("A", state=St.SUBMITTED)]), [t("A", 20)])
    assert res.skipped == [(("mom", "A"), "unconfirmed order")]


def test_a_buy_called_lost_today_is_not_bought_twice_and_a_sale_still_goes():
    lost = SimpleNamespace(coid="kb7-mom-A-20260803-target-1")
    om = OM(lost={("mom", "A", "buy"): lost, ("mom", "B", "buy"): lost})
    res = loop(om, [t("A", 5), t("B", 0)], held={("mom", "B"): 2.0})
    assert res.skipped == [(("mom", "A"), "order kb7-mom-A-20260803-target-1 was called lost today and may still be "
                                          "at the venue: no second buy on its day")]
    assert [(r[1], r[2]) for r in res.sent] == [("B", "sell")]


def test_a_block_and_the_reconciliation():
    asked = []
    rc = SimpleNamespace(allows=lambda s, side, purpose, q: asked.append((s, side, purpose, q)) or (
        "differs" if s == "A" else None))
    res = loop(OM(blocked={"C": "blocked"}), [t("A", 5, purpose="buy"), t("B", 0), t("C", 1)],
               held={("mom", "B"): 4.0}, reconciler=rc)
    assert res.skipped == [(("mom", "A"), "differs"), (("mom", "C"), "blocked")]
    assert asked == [("B", "sell", "target", 4.0), ("A", "buy", "buy", 5.0)]
    assert [(r[1], r[2]) for r in res.sent] == [("B", "sell")]


def test_the_presend_gate_withholds_before_the_stop_is_released():
    released = []
    stops = SimpleNamespace(release=lambda key, left: released.append((key, left)) or True)
    gate = lambda tg, side, q: "spread" if tg.symbol == "A" else None  # noqa: E731
    res = loop(OM(), [t("A", 0), t("B", 1)], held={("mom", "A"): 4.0, ("mom", "B"): 4.0}, presend=gate, stops=stops)
    assert res.withheld == [(("mom", "A"), "sell", "spread")]
    assert released == [(("mom", "B"), 1.0)] and [(r[1], r[3]) for r in res.sent] == [("B", 3.0)]


def test_a_sale_whose_stop_holds_the_shares_is_deferred_and_a_buy_never_asks():
    stops = SimpleNamespace(release=lambda key, left: False)
    res = loop(OM(), [t("A", 0), t("B", 5)], held={("mom", "A"): 4.0}, stops=stops)
    assert res.deferred == [("mom", "A")] and [(r[1], r[2]) for r in res.sent] == [("B", "buy")]


def test_a_request_the_policy_refuses_is_skipped_with_its_reason():
    res = loop(OM(), [t("A", 5), t("B", 5)], policy=Policy(refuse={"A"}))
    assert res.skipped == [(("mom", "A"), "A: no quote")] and [r[1] for r in res.sent] == ["B"]


# ------------------------------------------------------------------ #775: an orphan of a dead process
def test_an_orphan_alone_is_sent_again_and_does_not_count_as_working():
    o = rec("A", qty=5.0, state=St.INTENT)
    om = OM(working=[o], orphans={o.coid})
    res = loop(om, [t("A", 5)], resend=True)
    assert res.sent == [("resent", o.coid)] and om.submitted == []
    res = loop(OM(working=[o], orphans={o.coid}), [t("A", 5)])  # resend off: it counts as working, nothing to do
    assert res == LoopResult()
    res = loop(OM(working=[o], orphans={o.coid}), [t("A", 7)])  # and more wanted waits for it
    assert res.skipped == [(("mom", "A"), "unconfirmed order")]


def test_an_orphan_that_cannot_go_again_says_why():
    o = rec("A", qty=5.0, state=St.INTENT)
    res = loop(OM(working=[o], orphans={o.coid}, resendable=False), [t("A", 5)], resend=True)
    assert res.skipped == [(("mom", "A"), f"order {o.coid} is unconfirmed (a restart): waiting for its lookup by "
                                          "client order id")]
    res = loop(OM(working=[o], orphans={o.coid}), [t("A", 5)], resend=True, presend=lambda *a: "spread")
    assert res.withheld == [(("mom", "A"), "buy", "spread")]
    s = rec("A", "sell", 5.0, state=St.INTENT)
    res = loop(OM(working=[s], orphans={s.coid}), [t("A", 0)], held={("mom", "A"): 5.0}, resend=True,
               stops=SimpleNamespace(release=lambda k, left: False))
    assert res.deferred == [("mom", "A")]


def test_an_orphan_beside_another_working_order_is_not_sent_again():
    o = rec("A", qty=5.0, state=St.INTENT)
    w = rec("A", qty=1.0, state=St.ACCEPTED)
    res = loop(OM(working=[o, w], orphans={o.coid}), [t("A", 6)], resend=True)
    assert res.sent == [] and res.skipped == [(("mom", "A"), "unconfirmed order")]


# ------------------------------------------------------------------ targets_from_plan, working_shares
def test_targets_from_plan_sales_first_then_by_key_with_purposes():
    plan = SimpleNamespace(targets={("m", "C"): 5, ("m", "A"): 0, ("m", "B"): 7, ("n", "A"): 3.9},
                           orders={("m", "A"): -4, ("m", "C"): 5, ("n", "A"): 1})
    out = targets_from_plan(plan, {("m", "C"): "buy"})
    assert out == [Target("m", "A", 0, "target"), Target("m", "B", 7, "target"), Target("m", "C", 5, "buy"),
                   Target("n", "A", 3, "target")]
    assert targets_from_plan(SimpleNamespace(targets={("m", "A"): 1}, orders={})) == [Target("m", "A", 1, "target")]


def test_working_shares_adds_buys_takes_sales_and_leaves_stops_out():
    om = OM(working=[rec("A", "buy", 10.0, booked=4.0), rec("A", "sell", 3.0), rec("A", "sell", 9.0, purpose="stop"),
                     rec("A", "buy", 2.0, strategy="other")])
    assert working_shares(om, ("mom", "A")) == 6.0 - 3.0
    assert working_shares(om, ("mom", "Z")) == 0


# ------------------------------------------------------------------ third pass (#546, after #1075)
EARLIER = "2026-07-31"


def old(symbol="A", side="buy", qty=10.0, tif="day", state=St.ACCEPTED, session=EARLIER, **kw):
    """An order of an earlier session (the venue expired a DAY, close or open order at that session's close)."""
    return OrderRecord(coid=f"kb7-mom-{symbol}-20260731-target-{side}{tif}", strategy="mom", symbol=symbol, side=side,
                       qty=qty, tif=tif, state=state, session=session, **kw)


def test_ended_with_session_only_an_earlier_sessions_confirmed_order_that_ends_with_its_session():
    assert all(ended_with_session(old(tif=tif), S) for tif in ("day", "cls", "opg"))
    assert not ended_with_session(old(tif="gtc"), S)  # a GTC order can still trade today
    assert not ended_with_session(old(session=S), S)  # today's own order
    assert not ended_with_session(old(session="2026-08-04"), S)
    for state in (St.INTENT, St.SUBMITTED, St.UNKNOWN):  # nobody confirmed it: not judged here
        assert not ended_with_session(old(state=state), S)
    assert ended_with_session(old(state=St.PARTIAL), S)
    assert not ended_with_session(old(), None) and not ended_with_session(old(), "")  # no session: every order
    assert not ended_with_session(old(session=""), S)  # an order without a session is never judged ended


def test_an_earlier_sessions_day_order_neither_counts_as_working_nor_is_cancelled():
    om = OM(working=[old("A", qty=10.0), old("A", "buy", 4.0, tif="gtc")])
    assert working_shares(om, ("mom", "A"), S) == 4.0  # only the GTC order can still trade
    assert working_shares(om, ("mom", "A")) == 14.0  # no session: every working order
    res = loop(om, [t("A", 10)])
    # 10 - 0 held - 4 (the GTC order) = 6: the GTC order works, so it is cancelled first and the buy waits
    assert res.canceled == [old("A", "buy", 4.0, tif="gtc").coid] and res.sent == []
    om = OM(working=[old("A", qty=10.0)])
    res = loop(om, [t("A", 10)])
    assert om.cancelled == [] and [(r[1], r[2], r[3]) for r in res.sent] == [("A", "buy", 10.0)]


def test_the_default_run_number_is_zero():
    om = OM()
    reconcile_targets(om, Policy(), [t("A", 1)], {}, now=NOW, session=S)
    assert om.coids == [("0", "mom", "A", S, "target", "buy")]


def test_one_share_to_buy_is_a_buy_and_one_to_sell_a_sale():
    res = loop(OM(), [t("A", 1), t("B", 4)], held={("mom", "B"): 5.0}, sells_first=False)
    assert [(r[1], r[2], r[3]) for r in res.sent] == [("A", "buy", 1.0), ("B", "sell", 1.0)]


def test_targets_without_a_difference_are_passed_over_and_the_next_one_still_goes():
    res = loop(OM(), [t("A", 5), t("B", 2)], held={("mom", "A"): 5.0})
    assert [(r[1], r[2], r[3]) for r in res.sent] == [("B", "buy", 2.0)]


def _scenarios():
    lost = SimpleNamespace(coid="kb7-mom-A-20260803-target-1")
    yield "unbooked", dict(om=OM(unbooked={("mom", "A"): 2.0}))
    yield "unconfirmed", dict(om=OM(working=[rec("A", state=St.SUBMITTED)]))
    yield "cancelled", dict(om=OM(working=[rec("A", qty=1.0)]))
    yield "lost", dict(om=OM(lost={("mom", "A", "buy"): lost}))
    yield "blocked", dict(om=OM(blocked={"A": "blocked"}))
    yield "withheld", dict(om=OM(), presend=lambda tg, side, q: "spread" if tg.symbol == "A" else None)
    yield "refused", dict(om=OM(), policy=Policy(refuse={"A"}))
    o = rec("A", qty=5.0, state=St.INTENT)
    yield "resent", dict(om=OM(working=[o], orphans={o.coid}), resend=True)


def test_every_target_passed_over_lets_the_next_target_go():
    for name, kw in _scenarios():
        om = kw.pop("om")
        res = loop(om, [t("A", 5), t("Z", 3)], sells_first=False, **kw)
        assert [(r[1], r[2], r[3]) for r in res.sent if r[0] == "sent"] == [("Z", "buy", 3.0)], name


def test_a_deferred_sale_lets_the_next_target_go():
    stops = SimpleNamespace(release=lambda key, left: key != ("mom", "A"))
    res = loop(OM(), [t("A", 0), t("Z", 3)], held={("mom", "A"): 4.0}, stops=stops, sells_first=False)
    assert res.deferred == [("mom", "A")] and [(r[1], r[2], r[3]) for r in res.sent] == [("Z", "buy", 3.0)]


def test_an_unbooked_remainder_up_to_the_tolerance_is_none_and_half_a_share_is_one():
    om = OM(unbooked={("mom", "A"): 1e-9})
    assert [(r[1], r[2]) for r in loop(om, [t("A", 3)]).sent] == [("A", "buy")]
    om = OM(unbooked={("mom", "A"): 0.5})
    res = loop(om, [t("A", 3)])
    assert res.sent == [] and res.skipped == [(("mom", "A"), "a fill the venue reported is not booked yet: waiting")]


def test_an_old_unbooked_sale_sends_even_half_a_share_that_is_left():
    om = OM(unbooked={("mom", "B"): 3.0}, sold={("mom", "B"): 2.5})
    res = loop(om, [t("B", 0)], held={("mom", "B"): 3.0})
    assert [(r[1], r[2], r[3]) for r in res.sent] == [("B", "sell", 0.5)]
    assert res.aged == [(("mom", "B"), "a fill of an earlier day is still not booked: the sale of 0.5 shares goes "
                                       "out without it (2.5 shares of unbooked sales left out)")]


def test_an_orphan_is_resent_through_the_callers_quotes():
    o = OrderRecord(coid="kb7-mom-A-20260803-target-1", strategy="mom", symbol="A", side="buy", qty=5.0,
                    type="limit", limit=10.1, state=St.INTENT, session=S)

    class Limits(Policy):
        def request(self, symbol, side, qty, now, coid, *, bid=None, ask=None):
            self.calls.append((symbol, side, qty, coid, bid, ask))
            return OrderRequest(symbol, side, qty, "limit", "day", coid, ask)

    p = Limits()
    res = loop(OM(working=[o], orphans={o.coid}), [t("A", 5)], resend=True, policy=p, quotes={"A": (9.9, 10.1)})
    assert p.calls == [("A", "buy", 5.0, o.coid, 9.9, 10.1)] and res.sent == [("resent", o.coid)]


def test_an_orphan_of_one_share_is_resent_as_a_buy():
    o = rec("A", qty=1.0, state=St.INTENT)
    res = loop(OM(working=[o], orphans={o.coid}), [t("A", 1)], resend=True)
    assert res.sent == [("resent", o.coid)] and res.skipped == []


def test_targets_from_plan_puts_unchanged_positions_with_the_buys_after_the_sales():
    plan = SimpleNamespace(targets={("m", "A"): 4, ("m", "B"): 6, ("m", "C"): 0},
                           orders={("m", "B"): 2, ("m", "C"): -3})
    assert [x.symbol for x in targets_from_plan(plan)] == ["C", "A", "B"]
    plan = SimpleNamespace(targets={("m", "A"): 5, ("m", "B"): 0}, orders={("m", "A"): 5, ("m", "B"): -1})
    assert [x.symbol for x in targets_from_plan(plan)] == ["B", "A"]


def test_a_buy_waits_for_an_unbooked_fill_whatever_the_unbooked_sales_say():
    """A buy always waits; the bound on the wait is for sales only. Even an answer that would turn the difference
    into a sale (a sale booked beyond what its order reported) leaves a buy waiting, also for half a share."""
    for target, held in ((3, 0.0), (3, 2.5)):
        om = OM(unbooked={("mom", "A"): 2.0}, sold={("mom", "A"): -5.0})
        res = loop(om, [t("A", target)], held={("mom", "A"): held})
        assert res.sent == [] and res.aged == [] and om.submitted == []
        assert res.skipped == [(("mom", "A"), "a fill the venue reported is not booked yet: waiting")]
