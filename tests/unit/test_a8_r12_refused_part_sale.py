"""Audit 8, round 12: a part sale the venue never took (refused or rate limited through the whole window, or cut off
by a crash before its first order) goes out in the next session, once (addenda/price_exits.md, Amendment 4)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from test_live_daily import I0, I1, NY, Harness
from test_live_daily import data as _data
from test_price_exits import builder
from test_sell_parts_limits import EVERY, live

from kaibot.broker.protocol import BrokerError, NotSent
from kaibot.engine import live_daily as ld
from kaibot.engine.fence import Fenced
from kaibot.engine.lease import NOT_PROVED
from kaibot.engine.ledger import PART_SALES
from kaibot.engine.orders import LOST, LOST_UNANSWERED, TERMINAL, St

data = _data
S = replace(EVERY["parts"], take_profit=None, profit_part="all")
WITH = {"half": S, "third": replace(EVERY["parts"], stop_loss=None, trailing_stop=None, take_profit=0.03),
        "orders": replace(S, orders=1), "pause": replace(S, week_loss=0.004)}


class Refuses(Harness):
    """The venue takes no order in the sessions `bad`: 422, 429, or the process dies before the first one."""

    bad: frozenset = frozenset()
    how = "422"

    def build(self):
        super().build()
        if not hasattr(self, "real"):
            self.real, self.died = self.broker.submit, 0
            self.broker.submit = self.submit
        append = self.journal.append

        def cut(kind, body, *a, **kw):
            out = append(kind, body, *a, **kw)
            if kind == "md_send" and self.how == "crash" and self.today() in self.bad:
                raise SystemExit("killed between the plan and its first order")
            return out
        self.journal.append = cut

    def today(self):
        return self.d.index_of(self.clock().astimezone(NY).date())

    def submit(self, req):
        if self.today() in self.bad and self.how != "crash":
            self.tries = getattr(self, "tries", 0) + 1
            how = self.how.split(",")  # several answers: one per try, the last one from then on
            how = how[min(self.tries, len(how)) - 1]
            if how != "ok":
                raise {"422": BrokerError(422, "stock halted"), "429": BrokerError(429, "slow down"),
                       "401": BrokerError(401, "unauthorized"), "slot": NotSent(0, "no request slot"),
                       "fence": Fenced(NOT_PROVED), "none": BrokerError(0, "timed out")}[how]
        return self.real(req)

    def run(self):
        send = ld.LiveDaily.send

        def dying(live, day):
            if self.how == "crash" and self.today() in self.bad and self.died == self.today():
                return []  # the engine stays down for the rest of this window
            try:
                return send(live, day)
            except SystemExit:
                self.died = self.today()
                self.restart()
                return []
        with pytest.MonkeyPatch.context() as m:
            m.setattr(ld.LiveDaily, "send", dying)
            super().run()

    def of(self, kind, i=None):
        out = [b for *_, b in self.journal.entries(kinds=(kind,))]
        return out if i is None else [b for b in out if b.get("session") == str(self.d.day(i))]


@pytest.fixture(scope="module")
def days(data, tmp_path_factory):
    """Per setting: the sessions a part sale fills in, with its stock and purpose."""
    out = {}
    for name, s in WITH.items():
        _, h = live(data, s, tmp_path_factory.mktemp(name))
        out[name] = [(data.index_of(date.fromisoformat(b["session"])), b["symbol"], b["purpose"])
                     for *_, b in h.journal.entries(kinds=("fill",)) if b.get("purpose") in PART_SALES]
        out[name] = [x for x in out[name] if I0 < x[0] < I1 - 4]
        assert out[name]
    return out


def run(data, s, path, bad, how="422", **kw):
    path.mkdir()
    h = Refuses(data, s, builder(s), path, **kw)
    h.bad, h.how = frozenset(bad), how
    h.run()
    return h


def recovered(h, i, sym):
    """The evening after the refusal decided nothing for the stock: only the refused sale can sell it."""
    dec = next(b for b in h.of("md_decision") if b["session"] == str(h.d.day(i)))
    return sym not in {**(dec.get("exits") or {}), **(dec.get("part_exits") or {})} and not dec.get("target")


def once(h, i, sym, purpose, n=1):
    """Refused in `n` sessions from i on: the part goes out right after them, of what was held, and never again."""
    sold = [b for b in h.of("fill") if b["symbol"] == sym and b["side"] == "sell" and
            str(h.d.day(i)) <= b["session"] <= str(h.d.day(i + n + 1))]
    first = [b for b in sold if b["session"] == str(h.d.day(i + n))]
    assert first and {b.get("purpose") for b in first} == {purpose}, (sym, sold)
    assert not [b for b in sold if b["session"] != str(h.d.day(i + n)) and b.get("purpose") == purpose]
    (plan,) = h.of("md_send", i + n)
    (rest,) = [q for s, q, *_ in plan["targets"] if s == sym]
    qty = sum(b["qty"] for b in first)
    assert rest == int((rest + qty) * (1 - PART_SALES[purpose][1]) + 1e-9)


@pytest.mark.parametrize("which,how", [("half", "422"), ("half", "429"), ("half", "crash"), ("third", "422"),
                                       ("orders", "422"), ("pause", "422")])
def test_a_part_sale_the_venue_never_took_goes_out_the_next_session_once(data, tmp_path, days, which, how):
    seen = False
    for n, (i, sym, purpose) in enumerate(days[which]):
        h = run(data, WITH[which], tmp_path / str(n), {i}, how)
        if not recovered(h, i, sym):
            continue
        assert not h.of("fill", i)
        once(h, i, sym, purpose)
        seen = True
        break
    assert seen


def test_it_survives_several_refused_sessions_and_a_restart_in_each(data, tmp_path, days):
    i, sym, purpose = days["half"][0]
    h = run(data, S, tmp_path / "x", {i, i + 1, i + 2},
            crash={w: {i, i + 1, i + 2, i + 3} for w in ("after_decision", "after_send", "before_booking")})
    assert h.restarts >= 12
    sells = [(b["session"], b.get("purpose")) for b in h.of("fill") if b["symbol"] == sym and b["side"] == "sell"
             and str(data.day(i)) <= b["session"] <= str(data.day(i + 4))]
    assert sells and sells[0][0] == str(data.day(i + 3))
    assert len([x for x in sells if x[1] == purpose]) <= 1


# ------------------------------------------------------------------ the alarm


def alarms(h, i):
    day = str(h.d.day(i))
    unsent = [b for k, b in h.events if k == "multi_day_error" and b.get("step") == "sale_unsent"
              and b["session"] == day]
    return unsent, [b for k, b in h.events if k == "multi_day_sale_refused" and b["session"] == day]


def sales_on(data, s, path):
    """The first session with a whole sale of the rule's own and nothing sold in part."""
    _, h = live(data, s, path)
    by = {}
    for *_, b in h.journal.entries(kinds=("fill",)):
        if b["side"] == "sell":
            by.setdefault(data.index_of(date.fromisoformat(b["session"])), []).append(b)
    return next((i, sorted({b["symbol"] for b in bs})) for i, bs in sorted(by.items())
                if I0 < i < I1 - 4 and not any(b.get("purpose") in PART_SALES for b in bs))


@pytest.fixture(scope="module")
def whole(data, tmp_path_factory):
    return sales_on(data, S, tmp_path_factory.mktemp("whole"))


@pytest.mark.parametrize("kind,how", [("whole", "429"), ("part", "429"), ("part", "401"), ("part", "slot"),
                                      ("part", "fence"), ("whole", "422,429")])
def test_a_sale_turned_away_all_window_is_said_once(data, tmp_path, days, whole, kind, how):
    i, syms = whole if kind == "whole" else (days["half"][0][0], [days["half"][0][1]])
    h = run(data, S, tmp_path / "x", {i}, how)
    assert not h.of("fill", i)
    (said,), refused = alarms(h, i)
    assert refused == [] and set(syms) <= {x[1] for x in said["sales"]} and said["count"] == len(said["sales"])
    assert {x[1] for x in said["answers"]} == {x[1] for x in said["sales"]}
    assert all("not taken" in x[2] or "fenced" in x[2] for x in said["answers"])
    assert "turned away" in said["action"] and "engine was down" not in said["action"]
    assert alarms(h, i + 1) == ([], [])  # it went out then


@pytest.mark.parametrize("kind", ["part", "whole"])
def test_a_sale_the_broker_refused_keeps_its_own_alarm_alone(data, tmp_path, days, whole, kind):
    i = whole[0] if kind == "whole" else days["half"][0][0]
    unsent, refused = alarms(run(data, S, tmp_path / "x", {i}, "429,422"), i)
    assert unsent == [] and len(refused) == 1


@pytest.mark.parametrize("kind,how", [("part", "429,429,ok"), ("whole", "429,429,ok"), ("part", "none")])
def test_no_alarm_when_the_sale_went_out_or_its_answer_is_unknown(data, tmp_path, days, whole, kind, how):
    i = whole[0] if kind == "whole" else days["half"][0][0]
    h = run(data, S, tmp_path / "x", {i}, how)
    assert alarms(h, i) == ([], []) and bool(h.of("fill", i)) == (how != "none")


def said(tries, held=10.0, target=0, made=None):
    """`_unsent_sales` after the window for one due sale of A and its orders of the day."""
    x = object.__new__(ld.LiveDaily)
    x._unsent_said, x.now, x._window_left = None, lambda: datetime(2026, 8, 5, 16, 5, tzinfo=NY), lambda t: 0.0
    x.active = lambda: [SimpleNamespace(name="r")]
    plan = {"targets": [["A", target, "sell", "stop_loss"]]}
    x._send_entry = lambda rule, day, kind="md_send": plan if kind == "md_send" else None
    x.account = SimpleNamespace(held=lambda rule: {"A": (held, 1.0)})
    x.orders_of = lambda day: tries
    x._made_sales = lambda rule, day: made or {}
    out = []
    x.event = lambda kind, body: out.append((kind, body))
    x._unsent_sales(DAY.replace(day=5))
    x._unsent_sales(DAY.replace(day=5))
    return out


def test_only_what_did_not_go_out_is_said():
    late = "429: not taken (rate limit): x"

    def order(state=St.REJECTED, reason=late, **kw):
        return sale("A", state, reason, open=state not in TERMINAL, waived=0.0, **kw)

    assert len(said([])) == len(said([order(), order()])) == 1  # once, also when asked again
    assert "answers" not in said([])[0][1] and "engine was down" in said([])[0][1]["action"]
    assert said([order(reason="422: halted")]) == said([order(), order(reason="422: halted")]) == []
    assert said([order(reason=LOST)]) == said([order(reason=LOST_UNANSWERED)]) == []
    for state in St:
        if state is not St.REJECTED:
            assert said([order(), order(state, None)]) == []
    assert said([order(St.CANCELED, None, cum=10.0), order()]) == []  # filled, not booked yet
    assert said([order()], made={"A": 10.0}) == said([order()], held=5.0, target=5) == []
    assert len(said([order(St.CANCELED, None, cum=4.0, booked=4.0), order()], held=6.0)) == 1  # the rest


# ------------------------------------------------------------------ which part is due, and which is judged anew

DAY = date(2026, 8, 6)
HALF, THIRD = ["half_stop", "trailing_stop"], ["third_profit", "take_profit"]


def sale(sym, state=St.REJECTED, reason="422: halted", **kw):
    return SimpleNamespace(**{"symbol": sym, "strategy": "r", "side": "sell", "state": state, "reason": reason,
                              "cum": 0.0, "booked": 0.0, "last_miss": None, "session": "2026-08-05", **kw})


def due(entries, orders=(), held="ABC", targets=(["A", 5, *HALF], ["B", 5, *THIRD])):
    x = object.__new__(ld.LiveDaily)
    log = [("md_send", {"run_id": 1, "strategy": "r", "session": "2026-08-05", "targets": list(targets)}), *(
        (k, {"run_id": 1, "strategy": "r", **b}) for k, b in entries)]
    x._entries = lambda kind: [b for k, b in log if k == kind]
    x.journal = SimpleNamespace(entries=lambda kinds: [(n, "", k, b) for n, (k, b) in enumerate(log) if k in kinds])
    x.account = SimpleNamespace(run_id=lambda: 1)
    x.orders_of = lambda day: [o for o in orders if o.session == str(day)]
    x._said, x.event = {}, lambda *a: None
    return x._due_exits("r", DAY, 1, held)


def dec(**kw):
    return "md_decision", {"session": "2026-08-05", "fill_session": "2026-08-06", **kw}


def test_no_order_or_only_refused_ones_is_due_again():
    both = {"A": HALF, "B": THIRD}
    assert due([]) == ({}, both)
    assert due([], [sale("A"), sale("A", reason="429: not taken (rate limit): x"), sale("B", side="buy")])[1] == both
    assert due([], targets=[["A", 0, "sell", "stop_loss"], ["B", 3, "resize", None]]) == ({}, {})  # `_pending`'s own


@pytest.mark.parametrize("state", [s for s in St if s is not St.REJECTED])
def test_an_order_the_venue_took_or_may_have_is_never_sent_twice(state):
    assert due([], [sale("A"), sale("A", state)])[1] == {"B": THIRD}


def test_a_filled_share_or_a_lost_order_nobody_looked_for_after_the_close_is_not_sent_twice():
    assert due([], [sale("A", cum=1.0)])[1] == due([], [sale("A", booked=1.0)])[1] == {"B": THIRD}
    miss = {t: datetime(2026, 8, 5, *t, tzinfo=NY).isoformat() for t in ((15, 58), (16, 1))}
    for why in (LOST, LOST_UNANSWERED):
        assert "A" not in due([], [sale("A", reason=why)])[1]
        assert "A" not in due([], [sale("A", reason=why, last_miss=miss[15, 58])])[1]
        assert "A" in due([], [sale("A", reason=why, last_miss=miss[16, 1])])[1]


def test_one_already_made_and_one_split_since_are_left_to_the_evening():
    assert due([("md_sales_made", {"session": "2026-08-05", "made": {"A": 5.0}})])[1] == {"B": THIRD}
    split = {"symbol": "A", "ex_date": "2026-08-06", "ratio": 2.0}
    assert due([("split", split)])[1] == {"B": THIRD}
    assert due([("split", split), dec(part_exits={"A": HALF})])[1] == {"B": THIRD, "A": HALF}  # judged again: due
    new = ("symbol_change", {"symbol": "A", "new_symbol": "AA"})
    assert due([new, ("split", {**split, "symbol": "AA"})], held=["AA", "B"])[1] == {"B": THIRD}


def test_the_new_ticker_the_larger_part_and_the_whole_sale():
    moved = [("symbol_change", {"symbol": "A", "new_symbol": "AA"}),
             ("stock_merger", {"symbol": "B", "new_symbol": "BB"})]
    assert due(moved, held=["AA", "BB"])[1] == {"AA": HALF, "BB": THIRD}
    assert due([dec(part_exits={"A": THIRD, "B": HALF})])[1] == {"A": HALF, "B": HALF}
    whole, part = due([dec(exits={"A": "stop_loss"})])
    out = ld.with_parts("r", [ld.Target("r", s, 0, "sell", {"why": w}) for s, w in whole.items()], part,
                        {"A": 10.0, "B": 9.0})
    assert [(t.symbol, t.shares, t.purpose) for t in out] == [("A", 0, "sell"), ("B", 6, "third_profit")]


def test_another_runs_send_is_never_this_runs():
    x = {"run_id": 2, "session": "2026-08-05", "targets": [["C", 5, *HALF]]}
    assert "C" not in due([("md_send", x)])[1]
